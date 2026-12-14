from contextlib import contextmanager
from datetime import datetime, timezone
import http.client
from threading import Thread
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
from http.server import ThreadingHTTPServer

from render_trial import HealthHandler, READY, SetupError, allowed_chat, match, settings, watch

CHAT, USER = -100123, 846
P = {"TG_API_ID": "42", "TG_API_HASH": "a"*32, "TG_SESSION": "dummy",
     "SOURCE_CHAT_ID": str(CHAT), "SOURCE_USER_IDS": str(USER)}


def event(**opts):
    attrs = dict(date=datetime.fromtimestamp(4000000000, timezone.utc))
    attrs.update(opts)
    return NS(is_group=True, chat_id=CHAT, sender_id=USER, message=NS(**attrs),
              get_chat=AsyncMock(return_value=NS()), get_sender=AsyncMock(return_value=NS(id=USER)))


@contextmanager
def http_server():
    with ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()


class Tests(unittest.TestCase):
    def test_config_validation(self):
        self.assertEqual(settings(P)[3:], (CHAT, {USER}))
        for change in ({"TG_SESSION": ""}, {"SOURCE_CHAT_ID": "2"}, {"SOURCE_USER_IDS": "-1"},
                       {"TG_API_HASH": "invalid"}):
            with self.assertRaises(SetupError):
                settings(P | change)

    def test_filters(self):
        self.assertTrue(match(event(), CHAT, {USER}, 5))
        self.assertFalse(match(event(), CHAT, {USER+1}, 5))
        self.assertFalse(match(event(), CHAT-1, {USER}, 5))
        self.assertFalse(match(event(), CHAT, {USER}, 4000000001))
        for e in (event(noforwards=True), event(ttl_period=1), event(media=NS(ttl_seconds=1))):
            self.assertFalse(match(e, CHAT, {USER}, 5))
        for chat in (NS(noforwards=True), NS(left=True), None, NS(username="public")):
            self.assertFalse(allowed_chat(chat))

    def test_http_liveness_and_readiness_distinct(self):
        READY.clear()
        try:
            with http_server() as port:
                for path, code, body in (("/healthz", 200, b"web ok\n"),
                                         ("/readyz", 503, b"trial not ready\n"),
                                         ("/nonexistent", 404, b"not found\n")):
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                    conn.request("GET", path)
                    resp = conn.getresponse()
                    self.assertEqual((resp.status, resp.read()), (code, body))
                    conn.close()
                READY.set()
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request("GET", "/readyz")
                resp = conn.getresponse()
                self.assertEqual((resp.status, resp.read()), (200, b"trial ready\n"))
                conn.close()
        finally:
            READY.clear()


class TelegramSimulation(unittest.IsolatedAsyncioTestCase):
    async def test_dry_run_has_no_send(self):
        async def dialogs(**kwargs):
            yield NS(id=CHAT, is_group=True, entity=NS(), input_entity="fake")
        api = NS(connect=AsyncMock(), is_user_authorized=AsyncMock(return_value=True),
                 get_me=AsyncMock(return_value=NS(bot=False)), iter_dialogs=dialogs,
                 add_event_handler=Mock(), run_until_disconnected=AsyncMock(),
                 is_connected=Mock(return_value=True), disconnect=AsyncMock(),
                 send_message=AsyncMock(), forward_messages=AsyncMock())
        hit = event()
        async def connected_test():
            self.assertTrue(READY.is_set())
            callback = api.add_event_handler.call_args.args[0]
            await callback(hit)
        api.run_until_disconnected.side_effect = connected_test
        events = NS(NewMessage=Mock())
        with self.assertLogs("telegram-trial", level="INFO") as log:
            await watch(api, events, CHAT, {USER})
        self.assertTrue(any("命中" in line for line in log.output))
        events.NewMessage.assert_called_once_with(chats="fake")
        api.send_message.assert_not_called()
        api.forward_messages.assert_not_called()
        api.disconnect.assert_awaited_once()
        self.assertFalse(READY.is_set())

    async def test_invalid_session_never_ready(self):
        api = NS(connect=AsyncMock(), is_user_authorized=AsyncMock(return_value=False),
                 is_connected=Mock(return_value=True), disconnect=AsyncMock(), add_event_handler=Mock())
        with self.assertRaises(SetupError):
            await watch(api, NS(), CHAT, {USER})
        self.assertFalse(READY.is_set())
        api.add_event_handler.assert_not_called()
