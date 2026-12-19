import os
import unittest
from unittest.mock import Mock, patch

from tools.twitter_api_tool import fetch_tweet_thread


def reply(body, code=200):
    return Mock(status_code=code, json=Mock(return_value=body))


@patch.dict(os.environ, {"TWITTER_API_IO_KEY": "old"}, clear=True)
@patch("tools.twitter_api_tool.requests.get")
class ThreadTest(unittest.TestCase):
    def test_legacy_discontinued(self, get):
        get.return_value = reply({}, 410)
        self.assertIn("410", fetch_tweet_thread("https://x.com/u/status/2"))
        self.assertEqual(get.call_args.args[0], "https://api.twitterapi.io/twitter/tweets")

    def test_context_and_deduplication(self, get):
        os.environ["BLIPBIRD_API_KEY"] = "new"
        main = {"id": "2", "conversationId": "1", "text": "reply"}
        get.side_effect = [
            reply({"tweets": [{"id": "4"}, main]}),
            reply({"data": {"tweets": [main, {"id": "1", "text": "root"}]}}),
        ]
        text = fetch_tweet_thread("https://x.com/u/status/2")
        self.assertEqual(text.count("reply"), 1)
        self.assertIn("root", text)
        self.assertEqual(get.call_args.kwargs["params"]["queryType"], "Latest")
        for call in get.call_args_list:
            self.assertTrue(call.args[0].startswith("https://api.blipbird.com/twitter/"))
            self.assertEqual(call.kwargs["headers"], {"X-API-Key": "new"})
            self.assertFalse(call.kwargs["allow_redirects"])

    def test_keep_main_if_context_fails(self, get):
        os.environ["BLIPBIRD_API_KEY"] = "new"
        get.side_effect = [
            reply({"tweets": [{"id": "2", "conversationId": "1", "text": "keep"}]}),
            reply({}, 429),
        ]
        self.assertIn("keep", fetch_tweet_thread("https://x.com/u/status/2"))
