import sys
from types import SimpleNamespace as NS
from unittest import TestCase, IsolatedAsyncioTestCase, mock
from render_trial import TEST_NOTE, send_one_saved_test, test_ticket

TICKET = "1800000000:" + "ab"*12
PEER = object()
RTYPES = NS(InputPeerSelf=lambda: PEER)
FUNCS = NS(messages=NS(SendMessageRequest=lambda **kw: NS(**kw)))


class Ticket(TestCase):
    def test_short_lived_only(self):
        self.assertIsNone(test_ticket("", 1800000001))
        self.assertIsNone(test_ticket(TICKET, 1800000400))
        self.assertIsNone(test_ticket(TICKET, 1799999999))
        self.assertEqual(test_ticket(TICKET, 1800000001), TICKET)


class SavedOnly(IsolatedAsyncioTestCase):
    async def test_self_exact_count_and_dedup(self):
        client = mock.AsyncMock()
        client.get_messages = mock.AsyncMock(return_value=[])
        with mock.patch.dict(sys.modules, {"telethon": NS(types=RTYPES, functions=FUNCS)}):
            await send_one_saved_test(client, TICKET)
            client.assert_awaited_once()
            request = client.call_args.args[0]
            self.assertIs(request.peer, PEER)
            self.assertTrue(request.message.startswith(TEST_NOTE))
            self.assertIsInstance(request.random_id, int)
            self.assertNotIn(TICKET, request.message)
            client.get_messages.assert_awaited_once_with("me",search=request.message.split("：")[-1],limit=8)
            client.get_messages.return_value = [NS(raw_text=request.message)]
            await send_one_saved_test(client, TICKET)
            self.assertEqual(client.await_count, 1)
