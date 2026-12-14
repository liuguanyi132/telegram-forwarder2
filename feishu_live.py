"""Opt-in, scoped, plain-text Feishu relay. It stores no message contents."""
import asyncio
from collections import deque
import json
import logging
import re
from urllib.request import Request, build_opener

from feishu_test import HOOK, NoRedirect

LOG = logging.getLogger("feishu-live")
INVITE = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)|tg://join[?]", re.I)


class ScopeError(Exception):
    pass


def make_payload(message):
    # Only authored plain-text messages, and no protected or disappearing content.
    if any(getattr(message, x, None) for x in ("media", "fwd_from", "noforwards", "ttl_period", "action")):
        return None
    body = getattr(message, "raw_text", None)
    if not isinstance(body, str) or not body.strip() or INVITE.search(body):
        return None
    # Escape markup delimiters so literal Telegram text cannot trigger Feishu bot mentions.
    body = body.replace("<", "‹").replace(">", "›")
    data = json.dumps({"msg_type":"text","content":{"text":"[Telegram]\n" + body}},
                      ensure_ascii=False).encode("utf-8")
    return data if len(data) <= 18000 else None


def post_feishu(hook, payload):
    if not HOOK.fullmatch(hook):
        raise ScopeError("飞书接收地址不符合预期，未转发。")
    req = Request(hook, data=payload, method="POST",
                  headers={"Content-Type": "application/json; charset=utf-8"})
    with build_opener(NoRedirect()).open(req, timeout=10) as response:
        result = json.loads(response.read(8192))
    code = result.get("code", result.get("StatusCode")) if isinstance(result, dict) else None
    return code if type(code) is int else None


class Relay:
    @classmethod
    def from_settings(cls, env, chat_id, refs, users):
        if env.get("FEISHU_FORWARD_ENABLED") != "1":
            return None
        hook = env.get("FEISHU_FORWARD_WEBHOOK", "").strip()
        if (len(refs) != 1 or len(users) != 1
            or env.get("FEISHU_FORWARD_SCOPE") != f"{chat_id}:{refs[0]}"
            or not HOOK.fullmatch(hook)):
            raise ScopeError("正式转发的群、发言者范围或飞书地址与授权配置不符，未启动。")
        return cls(hook, chat_id, next(iter(users)))

    def __init__(self, hook, chat_id, sender_id):
        self.hook, self.chat_id, self.sender_id = hook, chat_id, sender_id
        self.seen = deque(maxlen=1024)
        self.lock = asyncio.Lock()
        self.next_send_at = 0.0

    async def deliver(self, client, source, event, allowed_chat):
        if event.chat_id != self.chat_id or event.sender_id != self.sender_id or not event.is_group:
            return
        mid = getattr(event.message, "id", None)
        if type(mid) is not int or mid <= 0:
            return
        data = make_payload(event.message)
        if not data:
            LOG.info("匹配到非可转发的纯文字，已跳过。")
            return
        async with self.lock:
            if mid in self.seen:
                return
            self.seen.append(mid)
            loop = asyncio.get_running_loop()
            await asyncio.sleep(max(0.0, self.next_send_at - loop.time()))
            try:
                # Re-check group membership and message flags at send time; don't rely on cached settings.
                current = await asyncio.wait_for(client.get_entity(source.input_entity), timeout=12)
                if not allowed_chat(current):
                    LOG.warning("群已不允许转发，已跳过。")
                    return
                fresh = await asyncio.wait_for(client.get_messages(source.input_entity, ids=mid), timeout=12)
                if (not fresh or getattr(fresh, "id", None) != mid
                    or getattr(fresh, "chat_id", None) != self.chat_id
                    or getattr(fresh, "sender_id", None) != self.sender_id
                    or make_payload(fresh) != data):
                    LOG.info("源消息已不可用或改动，已跳过。")
                    return
                self.next_send_at = loop.time() + 0.75
                code = await asyncio.to_thread(post_feishu, self.hook, data)
                if code == 0:
                    LOG.info("飞书已确认接收一条授权文字转发。")
                elif code is not None:
                    LOG.warning("飞书拒绝一条转发（业务码 %d），未重试。", code)
                else:
                    LOG.warning("飞书未确认一条转发，未重试。")
            except Exception as error:
                LOG.warning("一条转发未确认（%s），未重试。", type(error).__name__)
