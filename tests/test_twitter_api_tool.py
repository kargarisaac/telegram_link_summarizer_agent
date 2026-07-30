import os
import unittest
from unittest.mock import patch

from tools import twitter_api_tool


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class TwitterApiToolTests(unittest.TestCase):
    @patch.dict(os.environ, {"TWITTER_API_IO_KEY": "test-key"})
    @patch.object(twitter_api_tool.requests, "get")
    def test_twitterapi_requests_have_a_timeout(self, mock_get):
        mock_get.side_effect = [
            FakeResponse(
                {
                    "status": "success",
                    "tweets": [
                        {
                            "id": "123",
                            "conversationId": "conversation",
                            "createdAt": "2026-01-01T00:00:00Z",
                            "text": "hello",
                            "author": {"userName": "example"},
                        }
                    ],
                }
            ),
            FakeResponse(
                {
                    "status": "success",
                    "tweets": [
                        {
                            "id": "124",
                            "createdAt": "2026-01-01T00:01:00Z",
                            "text": "reply",
                            "author": {"userName": "example"},
                        }
                    ],
                }
            ),
        ]

        result = twitter_api_tool._fetch_twitterapi_thread("123")

        self.assertIn("hello", result)
        self.assertIn("reply", result)
        self.assertEqual(mock_get.call_count, 2)
        for request in mock_get.call_args_list:
            self.assertEqual(
                request.kwargs["timeout"],
                twitter_api_tool.REQUEST_TIMEOUT_SECONDS,
            )

    @patch.dict(os.environ, {"XQUIK_API_KEY": "test-key"})
    @patch.object(twitter_api_tool.requests, "get")
    def test_xquik_repeated_cursor_stops_pagination(self, mock_get):
        mock_get.side_effect = [
            FakeResponse(
                {
                    "tweet": {
                        "id": "123",
                        "createdAt": None,
                        "text": "first",
                    },
                    "author": {"username": "example"},
                }
            ),
            FakeResponse(
                {
                    "tweets": [
                        {
                            "id": "124",
                            "createdAt": "2026-01-01T00:01:00Z",
                            "text": "second",
                        }
                    ],
                    "has_next_page": True,
                    "next_cursor": "repeat",
                }
            ),
            FakeResponse(
                {
                    "tweets": [],
                    "has_next_page": True,
                    "next_cursor": "repeat",
                }
            ),
        ]

        result = twitter_api_tool._fetch_xquik_thread("123")

        self.assertEqual(mock_get.call_count, 3)
        self.assertIn("first", result)
        self.assertIn("second", result)
        self.assertIn("Unknown time", result)
        self.assertEqual(mock_get.call_args.kwargs["params"], {"cursor": "repeat"})
        for request in mock_get.call_args_list:
            self.assertEqual(
                request.kwargs["timeout"],
                twitter_api_tool.REQUEST_TIMEOUT_SECONDS,
            )


if __name__ == "__main__":
    unittest.main()
