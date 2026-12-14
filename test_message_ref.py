from types import SimpleNamespace as NS
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from render_trial import SetupError, reference_ids, resolve_senders, settings


BASE = {"TG_API_ID": "42", "TG_API_HASH": "a"*32, "TG_SESSION": "dummy",
        "SOURCE_CHAT_ID": "-100444", "SOURCE_MESSAGE_IDS": "721"}


class Validation(TestCase):
    def test_one_source_strategy(self):
        self.assertEqual(settings(BASE)[-1], set())
        self.assertEqual(reference_ids(BASE), (721,))
        for x in (BASE | {"SOURCE_USER_IDS": "55"}, BASE | {"SOURCE_MESSAGE_IDS": ""},
                  BASE | {"SOURCE_MESSAGE_IDS": "-1"}, BASE | {"SOURCE_MESSAGE_IDS":"9999999999"}):
            with self.assertRaises(SetupError):
                settings(x)


class Resolve(IsolatedAsyncioTestCase):
    async def test_no_scan_no_content(self):
        source = NS(input_entity="selected")
        msg = NS(id=721, chat_id=-100444, sender_id=55, get_sender=AsyncMock(return_value=NS(id=55)))
        cli = NS(get_messages=AsyncMock(return_value=msg))
        self.assertEqual(await resolve_senders(cli, source, -100444, [721]), {55})
        cli.get_messages.assert_awaited_once_with("selected", ids=721)

    async def test_protection_wrong_chat_missing_and_bot(self):
        source = NS(input_entity="selected")
        ok = dict(id=721, chat_id=-100444, sender_id=55, get_sender=AsyncMock(return_value=NS(id=55)))
        for msg in (None, NS(**(ok | {"chat_id": -100445})), NS(**ok, noforwards=True),
                    NS(**(ok | {"get_sender": AsyncMock(return_value=NS(id=55, bot=True))}))):
            with self.assertRaises(SetupError):
                await resolve_senders(NS(get_messages=AsyncMock(return_value=msg)),source,-100444,[721])
