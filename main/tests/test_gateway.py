from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from main.gateway import GatewayClient, GatewayError


class Resp:
    def __init__(self, status, data=None):
        self.status_code = status
        self._data = data or {}
        self.text = str(self._data)

    def json(self):
        return self._data


@override_settings(GATEWAY_BASE_URL="http://gw.test", GATEWAY_USERNAME="u", GATEWAY_PASSWORD="p")
class CurrentCitizenPayloadTests(SimpleTestCase):
    def setUp(self):
        cache.set(GatewayClient.TOKEN_CACHE_KEY, "tok", 60)

    def test_sends_pin_key_first(self):
        with mock.patch("main.gateway.requests.post", return_value=Resp(200, {"result": {"positions": []}})) as post:
            data = GatewayClient.current_citizen("12345678901234")
        self.assertEqual(data, {"result": {"positions": []}})
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["json"], {"pin": "12345678901234"})

    def test_falls_back_to_old_pinfl_key(self):
        answers = [Resp(422), Resp(200, {"result": {"positions": []}})]
        with mock.patch("main.gateway.requests.post", side_effect=answers) as post:
            GatewayClient.current_citizen("12345678901234")
        self.assertEqual([c.kwargs["json"] for c in post.call_args_list],
                         [{"pin": "12345678901234"}, {"pinfl": "12345678901234"}])

    def test_other_errors_raise(self):
        with mock.patch("main.gateway.requests.post", return_value=Resp(500)):
            with self.assertRaises(GatewayError):
                GatewayClient.current_citizen("12345678901234")
