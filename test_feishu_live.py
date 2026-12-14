from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from feishu_live import Relay, ScopeError, make_payload

HOOK="https://open.feishu.cn/open-apis/bot/v2/hook/12345678-1234-1234-1234-123456789abc"
SETTING={"FEISHU_FORWARD_ENABLED":"1","FEISHU_FORWARD_SCOPE":"-10055:7","FEISHU_FORWARD_WEBHOOK":HOOK}


def event(**update):
    message=NS(**({"id":42,"chat_id":-10055,"sender_id":55,"raw_text":"hello <at>"} | update))
    return NS(chat_id=-10055,sender_id=55,is_group=True,message=message)


class LiveScope(TestCase):
    def test_off_by_default_and_scope(self):
        self.assertIsNone(Relay.from_settings({},-10055,(7,),{55}))
        for chat, refs, users in [(-100999,(7,),{55}),(-10055,(8,),{55}),(-10055,(7,),{55,56})]:
            with self.assertRaises(ScopeError):
                Relay.from_settings(SETTING,chat,refs,users)

    def test_text_no_active_markup_media_or_protection(self):
        self.assertIn("‹at›".encode(),make_payload(event().message))
        for extra in [{"media":1},{"noforwards":True},{"ttl_period":1},{"fwd_from":1},
                      {"raw_text":"https://t.me/+invite"},{"raw_text":" "},{"raw_text":"a"*19000}]:
            self.assertIsNone(make_payload(event(**extra).message))


class LiveSend(IsolatedAsyncioTestCase):
    async def test_send_then_dedup_and_block_other_user(self):
        x=event()
        client=NS(get_entity=AsyncMock(return_value=NS()),get_messages=AsyncMock(return_value=x.message))
        relay=Relay.from_settings(SETTING,-10055,(7,),{55})
        with patch("feishu_live.post_feishu",return_value=0) as send:
            await relay.deliver(client,NS(input_entity="mock"),x,lambda _:True)
            await relay.deliver(client,NS(input_entity="mock"),x,lambda _:True)
            x.sender_id=99
            await relay.deliver(client,NS(input_entity="mock"),x,lambda _:True)
            send.assert_called_once_with(HOOK,make_payload(x.message))

    async def test_rechecks_group_and_message_flags(self):
        x=event()
        for group_ok,fresh in [(False,x.message),(True,event(noforwards=True).message),
                               (True,event(raw_text="edited").message),(True,None)]:
            client=NS(get_entity=AsyncMock(return_value=NS()),get_messages=AsyncMock(return_value=fresh))
            relay=Relay.from_settings(SETTING,-10055,(7,),{55})
            with patch("feishu_live.post_feishu",return_value=0) as send:
                await relay.deliver(client,NS(input_entity="mock"),x,lambda _:group_ok)
                send.assert_not_called()
