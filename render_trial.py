"""Render free Web Service. Telegram monitoring with an explicit scoped Feishu text delivery option."""
import asyncio
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
from hashlib import sha256
import os
import re
from threading import Event, Thread
from urllib.parse import urlsplit
from feishu_test import FEISHU_TEST_PATH, handle_feishu_test
from feishu_live import Relay, ScopeError

LOG = logging.getLogger("telegram-trial")
READY = Event()


TEST_NOTE = "这是一条 Render 试跑测试消息，只发到了你的 Telegram 收藏夹。群消息仍然不会自动转发。"


class SetupError(Exception):
    pass


def reference_ids(values):
    raw = values.get("SOURCE_MESSAGE_IDS", "").strip()
    if not raw:
        return ()
    try:
        refs = tuple(dict.fromkeys(int(item) for item in raw.split(",")))
        if not refs or len(refs) > 8 or any(not 0 < i <= 2147483647 for i in refs):
            raise ValueError
    except ValueError:
        raise SetupError("所选消息编号格式无效。") from None
    return refs


def settings(values):
    try:
        api_id = int(values["TG_API_ID"])
        api_hash = values["TG_API_HASH"].strip()
        session = values["TG_SESSION"].strip()
        chat_id = int(values["SOURCE_CHAT_ID"])
        users_raw = values.get("SOURCE_USER_IDS", "").strip()
        user_ids = {int(value) for value in users_raw.split(",")} if users_raw else set()
        refs = reference_ids(values)
        if api_id <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash):
            raise ValueError
        if (not session or chat_id >= 0 or (bool(user_ids) == bool(refs))
                or any(i <= 0 for i in user_ids)):
            raise ValueError
    except (KeyError, ValueError):
        raise SetupError("请检查 TG_API_ID、TG_API_HASH、TG_SESSION、SOURCE_CHAT_ID 以及 SOURCE_USER_IDS 或 SOURCE_MESSAGE_IDS（只填一项）。") from None
    return api_id, api_hash, session, chat_id, user_ids


def allowed_chat(chat):
    return bool(
        chat and not any(getattr(chat, key, None) for key in
                         ("username", "left", "kicked", "deactivated", "noforwards", "ttl_period"))
        and not any(getattr(item, "active", False)
                    for item in (getattr(chat, "usernames", None) or []))
    )


def match(event, chat_id, user_ids, started):
    message = event.message
    media = getattr(message, "media", None)
    return bool(event.is_group and event.chat_id == chat_id
                and event.sender_id in user_ids and message.date
                and message.date.timestamp() >= started
                and not any(getattr(message, key, None)
                            for key in ("noforwards", "ttl_period", "action"))
                and not any(getattr(media, key, None) for key in ("ttl_seconds", "view_once")))


async def resolve_senders(client, source, chat_id, refs):
    """Use only user-selected messages, only for their sender metadata."""
    found = set()
    for ref in refs:
        msg = await client.get_messages(source.input_entity, ids=ref)
        if (not msg or msg.id != ref or msg.chat_id != chat_id
                or not getattr(msg, "sender_id", None) or msg.sender_id <= 0
                or getattr(msg, "noforwards", False) or getattr(msg, "ttl_period", None)
                or getattr(msg, "action", None)):
            raise SetupError("找不到可用的指定消息；它可能被删除、受保护，或由匿名身份发出。")
        sender = await msg.get_sender()
        if not sender or sender.id != msg.sender_id or getattr(sender, "bot", False):
            raise SetupError("指定消息没有可识别的个人发言者。")
        found.add(sender.id)
    return found


def test_ticket(raw, now):
    if not re.fullmatch(r"[0-9]{10}:[0-9a-f]{24}", raw):
        return None
    if not 0 <= now - int(raw.split(":", 1)[0]) <= 360:
        return None
    return raw


async def send_one_saved_test(client, ticket):
    from telethon import functions, types
    digest = sha256(ticket.encode("ascii")).digest()
    marker = "RTEST" + digest.hex()[:12]
    note = f"{TEST_NOTE}\n测试编号：{marker}"
    random_id = int.from_bytes(digest[8:16], "big", signed=True) or 1
    try:
        prior = await client.get_messages("me", search=marker, limit=8)
        if any(getattr(m, "raw_text", None) == note for m in prior):
            LOG.info("收藏夹单条测试已确认存在：%s；未重复发送。", marker)
            return
        await client(functions.messages.SendMessageRequest(
            peer=types.InputPeerSelf(), message=note, random_id=random_id))
        LOG.info("Telegram 已确认发送一条收藏夹测试：%s。", marker)
    except Exception as error:
        # Do not retry a send with a new random_id after an uncertain result.
        LOG.warning("收藏夹单条测试未确认（%s）。", type(error).__name__)


async def watch(client, events, chat_id, user_ids, refs=()):
    READY.clear()
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise SetupError("Telegram 登录无效。请在自己的终端重新生成专用会话。")
        me = await client.get_me()
        if not me or me.bot:
            raise SetupError("需要个人 Telegram 账号。")
        source = None
        async for dialog in client.iter_dialogs(ignore_migrated=True):
            if dialog.id == chat_id:
                source = dialog
                break
        if not source or not source.is_group or not allowed_chat(source.entity):
            raise SetupError("找不到指定私人群，或群禁止转发、启用了内容保护。")
        if refs:
            user_ids = await resolve_senders(client, source, chat_id, refs)
            LOG.info("已从指定消息确认 %d 位个人发言者。", len(user_ids))
        try:
            relay = Relay.from_settings(os.environ, chat_id, refs, user_ids)
        except ScopeError as error:
            raise SetupError(str(error)) from None
        started = int(datetime.now(timezone.utc).timestamp()) + 1

        async def handle(event):
            if not match(event, chat_id, user_ids, started):
                return
            try:
                if not allowed_chat(await event.get_chat()):
                    return
                sender = await event.get_sender()
                if sender and sender.id == event.sender_id and not getattr(sender, "bot", False):
                    if relay:
                        await relay.deliver(client, source, event, allowed_chat)
                    else:
                        LOG.info("指定群友的新消息命中。仅试跑，没有发送。")
            except Exception as error:
                LOG.warning("检查单条消息失败（%s）。", type(error).__name__)

        client.add_event_handler(handle, events.NewMessage(chats=source.input_entity))
        READY.set()
        if relay:
            LOG.info("已连接 Telegram，飞书正式文字转发已启用：一群一人，仅新消息。")
        else:
            LOG.info("已连接 Telegram 并开始试跑；未启用群消息转发。")
        ticket = test_ticket(os.environ.pop("SAVED_TEST_ONCE", ""), datetime.now(timezone.utc).timestamp())
        if ticket:
            await send_one_saved_test(client, ticket)
        await client.run_until_disconnected()
    finally:
        READY.clear()
        if client.is_connected():
            await client.disconnect()


async def telegram_worker():
    try:
        api_id, api_hash, raw, chat_id, user_ids = settings(os.environ)
        refs = reference_ids(os.environ)
        from telethon import TelegramClient, events
        from telethon.sessions import StringSession
        # Validate once. Never log raw credentials or full Telegram exceptions.
        StringSession(raw)
    except SetupError as error:
        LOG.info("Telegram 尚未就绪：%s", error)
        return
    except Exception as error:
        LOG.error("载入会话失败（%s）。", type(error).__name__)
        return
    delay = 10
    while True:
        client = TelegramClient(StringSession(raw), api_id, api_hash, catch_up=False,
                                sequential_updates=True, flood_sleep_threshold=0,
                                connection_retries=2)
        try:
            await watch(client, events, chat_id, user_ids, refs)
        except SetupError as error:
            LOG.error("%s", error)
            return
        except Exception as error:
            name = type(error).__name__
            LOG.warning("Telegram 连接中断（%s）。", name)
            if name in {"AuthKeyDuplicatedError", "AuthKeyUnregisteredError", "SessionRevokedError"}:
                LOG.warning("请重新生成一份专用会话；不要在两台机器同时使用同一份会话。")
                return
            delay = max(delay, getattr(error, "seconds", 0))
        await asyncio.sleep(delay)
        delay = min(delay * 2, 120)


class HealthHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def status_payload(self):
        path = urlsplit(self.path).path
        if path in ("/", "/healthz"):
            return 200, b"web ok\n"
        if path == "/readyz":
            return (200, b"trial ready\n") if READY.is_set() else (503, b"trial not ready\n")
        return 404, b"not found\n"

    def send_status(self, include_body):
        code, body = self.status_payload()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def do_GET(self):
        self.send_status(True)

    def do_HEAD(self):
        self.send_status(False)

    def do_POST(self):
        if self.path != FEISHU_TEST_PATH or self.headers.get("Content-Length", "0") != "0":
            self.send_error(404)
            return
        status, body = handle_feishu_test(self.headers.get("Authorization", ""))
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("telethon").setLevel(logging.CRITICAL)
    port = int(os.environ.get("PORT", "10000"))
    with ThreadingHTTPServer(("0.0.0.0", port), HealthHandler) as server:
        Thread(target=lambda: asyncio.run(telegram_worker()), daemon=True).start()
        LOG.info("HTTP 已启动；使用 /readyz 检查试跑是否连接 Telegram。")
        server.serve_forever()


if __name__ == "__main__":
    main()
