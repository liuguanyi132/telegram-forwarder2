from unittest import TestCase, mock
from feishu_test import active_token, handle_feishu_test

K="1800000000:"+"a"*32
H="https://open.feishu.cn/open-apis/bot/v2/hook/12345678-1234-1234-1234-123456789abc"


class FeishuTest(TestCase):
    def test_only_fresh_token(self):
        self.assertEqual(active_token(K,1800000030),"a"*32)
        self.assertEqual(active_token(K,1800000400),"")
        self.assertEqual(active_token("x",1800000030),"")

    def test_missing_or_wrong_header(self):
        with mock.patch.dict("feishu_test.os.environ",{"FEISHU_TEST_TICKET":K,"FEISHU_TEST_WEBHOOK":H}), \
             mock.patch("feishu_test.time",return_value=1800000010), mock.patch("feishu_test.post_once") as post:
            self.assertEqual(handle_feishu_test("Bearer wrong")[0],404)
            post.assert_not_called()

    def test_one_fixed_send_allowed(self):
        with mock.patch.dict("feishu_test.os.environ",{"FEISHU_TEST_TICKET":K,"FEISHU_TEST_WEBHOOK":H}), \
             mock.patch("feishu_test.time",return_value=1800000010), mock.patch("feishu_test.USED",False), \
             mock.patch("feishu_test.post_once",return_value=0) as post:
            auth="Bearer "+"a"*32
            self.assertEqual(handle_feishu_test(auth)[0],200)
            self.assertEqual(handle_feishu_test(auth)[0],409)
            post.assert_called_once_with(H)

    def test_wrong_host_and_error_do_not_resend(self):
        bad=H.replace("open.feishu.cn","open.feishu.cn.example.org")
        with mock.patch.dict("feishu_test.os.environ",{"FEISHU_TEST_TICKET":K,"FEISHU_TEST_WEBHOOK":bad}), \
             mock.patch("feishu_test.time",return_value=1800000010), mock.patch("feishu_test.USED",False), \
             mock.patch("feishu_test.post_once",side_effect=OSError) as post:
            auth="Bearer "+"a"*32
            self.assertEqual(handle_feishu_test(auth)[0],503)
            post.assert_not_called()
            with mock.patch.dict("feishu_test.os.environ",{"FEISHU_TEST_WEBHOOK":H}):
                self.assertEqual(handle_feishu_test(auth)[0],502)
                self.assertEqual(handle_feishu_test(auth)[0],409)
                self.assertEqual(post.call_count,1)
