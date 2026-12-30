import hmac
import os
import unittest
from unittest.mock import Mock, patch

import subscribers


@patch.dict(os.environ, DOTHOME_URL="https://example.org/ai_news",
            DOTHOME_API_KEY="x" * 64, TELEGRAM_CHAT_ID="123")
class DothomeTest(unittest.TestCase):
    def probe(self, url, **kwargs):
        challenge = kwargs["json"]["check"].encode()
        signature = hmac.digest(b"x" * 64, challenge, "sha256").hex().encode()
        return Mock(status_code=200, content=signature)

    def test_migrate_before_webhook_and_preserve_pending_messages(self):
        state = {"subscribers": {"456": True}, "offset": 98}
        with patch.object(subscribers.requests, "post", side_effect=self.probe), \
                patch.object(subscribers, "load", return_value=state), \
                patch.object(subscribers, "remote", return_value=state) as remote, \
                patch.object(subscribers, "tg") as tg:
            tg.side_effect = [
                {"ok": True, "result": {"url": ""}},
                {"ok": True}, {"ok": True},
                {"ok": True, "result": {"url": "https://example.org/ai_news/webhook.php"}},
            ]
            subscribers.activate("99:test")
            self.assertEqual([c.args[0] for c in remote.call_args_list], ["migrate", "list"])
            self.assertEqual(tg.call_args_list[1].kwargs["offset"], 98)
            self.assertFalse(tg.call_args_list[2].kwargs["drop_pending_updates"])

    def test_mismatch_prevents_activation(self):
        with patch.object(subscribers.requests, "post", side_effect=self.probe), \
                patch.object(subscribers, "load", return_value={"subscribers": {"456": True}}), \
                patch.object(subscribers, "remote", return_value={"subscribers": {}}), \
                patch.object(subscribers, "tg", return_value={"ok": True, "result": {"url": ""}}) as tg:
            with self.assertRaises(RuntimeError):
                subscribers.activate("99:test")
            tg.assert_called_once_with("99:test", "getWebhookInfo")

    def test_webhook_does_not_poll_or_read_old_file(self):
        info = {"ok": True, "result": {"url": "https://example.org/ai_news/webhook.php"}}
        with patch.object(subscribers, "tg", return_value=info) as tg, \
                patch.object(subscribers.requests, "post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"ids": ["456", "123"]}
            state = subscribers.sync("99:test")
            self.assertEqual(subscribers.recipients(state), ["456", "123"])
            tg.assert_called_once_with("99:test", "getWebhookInfo")
            subscribers.remove("456", use_remote=state["remote"])
            self.assertEqual(post.call_args.kwargs["json"], {"action": "remove", "id": "456"})
