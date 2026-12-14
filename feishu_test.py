"""One explicit, authenticated fixed-text Feishu connectivity test. No forwarding."""
import hmac
import json
import logging
import os
import re
from threading import Lock
from time import time
from urllib.request import Request, build_opener, HTTPRedirectHandler

FEISHU_TEST_PATH = "/_private/feishu-connectivity-test"
TEST_TEXT = "连接测试，不包含任何 Telegram 群消息"
LOG = logging.getLogger("feishu-test")
LOCK = Lock()
USED = False
HOOK = re.compile(r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def active_token(raw, now):
    if not re.fullmatch(r"[0-9]{10}:[0-9a-f]{32}", raw) or not 0 <= now - int(raw[:10]) <= 360:
        return ""
    return raw[11:]


def post_once(hook):
    payload = json.dumps({"msg_type": "text", "content": {"text": TEST_TEXT}},
                         ensure_ascii=False).encode("utf-8")
    req = Request(hook, data=payload, method="POST",
                  headers={"Content-Type": "application/json; charset=utf-8"})
    with build_opener(NoRedirect()).open(req, timeout=10) as response:
        result = json.loads(response.read(8192))
    code = result.get("code", result.get("StatusCode")) if isinstance(result, dict) else None
    return code if type(code) is int else None


def handle_feishu_test(authorization):
    global USED
    token = active_token(os.environ.get("FEISHU_TEST_TICKET", ""), time())
    if not token or not isinstance(authorization, str) or not authorization.isascii() or not hmac.compare_digest(
        authorization, "Bearer " + token
    ):
        return 404, b"not found\n"
    hook = os.environ.get("FEISHU_TEST_WEBHOOK", "").strip()
    if not HOOK.fullmatch(hook):
        return 503, b"test configuration missing or invalid\n"
    with LOCK:
        if USED:
            return 409, b"test already attempted\n"
        USED = True
    try:
        code = post_once(hook)
    except Exception as error:
        LOG.warning("飞书单条测试结果未确认：%s；未重试。", type(error).__name__)
        return 502, b"delivery unconfirmed; not retried\n"
    if code == 0:
        LOG.info("飞书机器人已确认接收一条固定测试；未发送 Telegram 群内容。")
        return 200, b"feishu accepted one test\n"
    if code is not None:
        LOG.warning("飞书拒绝单条测试，业务代码：%d；未重试。", code)
        return 502, f"feishu rejected test ({code}); not retried\n".encode("ascii")
    return 502, b"unexpected response; not retried\n"
