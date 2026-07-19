import os
import re
from datetime import UTC, datetime

import requests
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

TWITTERAPI_BASE_URL = "https://api.twitterapi.io"
XQUIK_BASE_URL = os.getenv("XQUIK_BASE_URL", "https://xquik.com").rstrip("/")
REQUEST_TIMEOUT_SECONDS = 30


def _parse_twitter_datetime(datetime_str: str | None) -> datetime:
    """Parses Twitter's datetime string into a timezone-aware datetime object."""
    try:
        if datetime_str and datetime_str.endswith("Z"):
            return datetime.fromisoformat(datetime_str)

        if datetime_str:
            return datetime.strptime(datetime_str, "%a %b %d %H:%M:%S %z %Y")
    except (TypeError, ValueError):
        console.print(f"Error parsing datetime string: {datetime_str}", style="red")

    return datetime.fromtimestamp(0, tz=UTC)


def _extract_tweet_id(url: str) -> str | None:
    match = re.search(r"/status(?:es)?/(\d+)", url)
    if not match:
        return None

    return match.group(1)


def _format_tweets(all_tweets: list[dict]) -> str:
    all_tweets.sort(
        key=lambda t: _parse_twitter_datetime(
            t.get("createdAt", "Thu Jan 01 00:00:00 +0000 1970")
        )
    )

    output_lines = []
    for i, tweet in enumerate(all_tweets):
        author_info = tweet.get("author", {})
        username = author_info.get("userName", "unknown_user")
        created_at_str = tweet.get("createdAt") or "Unknown time"
        text = tweet.get("text", "").strip()

        line = f"Tweet {i + 1}/{len(all_tweets)} by @{username} ({created_at_str}):\n{text}\n---"
        output_lines.append(line)

    return "\n".join(output_lines).strip()


def _normalize_xquik_tweet(tweet: dict, author: dict | None = None) -> dict:
    normalized = dict(tweet)
    tweet_author = normalized.get("author")
    if not isinstance(tweet_author, dict):
        tweet_author = author or {}

    normalized["author"] = {
        "userName": tweet_author.get("userName")
        or tweet_author.get("username")
        or tweet_author.get("screenName")
        or "unknown_user"
    }
    return normalized


def _fetch_twitterapi_thread(tweet_id: str) -> str:
    api_key = os.getenv("TWITTER_API_IO_KEY")
    if not api_key:
        return "Error: TWITTER_API_IO_KEY not found in environment variables."

    headers = {"X-API-Key": api_key}
    all_tweets = []
    conversation_id = None
    main_tweet_data = None

    try:
        console.print(f"Fetching main tweet ID: {tweet_id}", style="cyan")
        main_tweet_url = f"{TWITTERAPI_BASE_URL}/twitter/tweets"
        params = {"tweet_ids": [tweet_id]}
        response = requests.get(
            main_tweet_url,
            headers=headers,
            params=params,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()  # Raise HTTPError for bad responses (4xx or 5xx)

        data = response.json()

        if data.get("status") != "success" or not data.get("tweets"):
            error_msg = data.get("msg", "Unknown error")
            return f"Error: Failed to fetch main tweet {tweet_id}. API Status: {data.get('status')}, Msg: {error_msg}"

        main_tweet_data = data["tweets"][0]
        all_tweets.append(main_tweet_data)
        conversation_id = main_tweet_data.get("conversationId")
        console.print(
            f"Main tweet fetched. Conversation ID: {conversation_id}", style="green"
        )

    except requests.exceptions.RequestException as e:
        return f"Error: Network or API error fetching main tweet {tweet_id}: {e}"
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
        return f"Error: Unexpected error processing main tweet response: {e}"

    if conversation_id and conversation_id != tweet_id:
        try:
            console.print(
                f"Fetching conversation thread ID: {conversation_id}", style="cyan"
            )
            thread_url = f"{TWITTERAPI_BASE_URL}/twitter/tweet/advanced_search"
            params = {
                "query": f"conversation_id:{conversation_id}",
                # Optionally add 'sort_order': 'recency' if API supports it for chronological order
                # Add other filters if needed, like 'since_id' using the main tweet ID?
                # Check API docs for best way to get replies *after* the main tweet
            }
            response = requests.get(
                thread_url,
                headers=headers,
                params=params,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()

            data = response.json()

            if data.get("status") == "success" and data.get("tweets"):
                thread_tweets = data["tweets"]
                # Filter out the main tweet if it's included in the conversation results
                filtered_thread_tweets = [
                    t for t in thread_tweets if t.get("id") != tweet_id
                ]
                all_tweets.extend(filtered_thread_tweets)
                console.print(
                    f"Fetched {len(filtered_thread_tweets)} additional tweets in conversation.",
                    style="green",
                )
            elif data.get("status") != "success":
                console.print(
                    f"Warning: Failed to fetch conversation thread {conversation_id}. API Status: {data.get('status')}, Msg: {data.get('msg', 'Unknown error')}",
                    style="yellow",
                )
                # Proceed with only the main tweet

        except requests.exceptions.RequestException as e:
            console.print(
                f"Warning: Network or API error fetching conversation thread {conversation_id}: {e}",
                style="yellow",
            )
            # Proceed with only the main tweet
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
            console.print(
                f"Warning: Unexpected error processing conversation thread response: {e}",
                style="yellow",
            )
            # Proceed with only the main tweet

    if not all_tweets:
        return f"Error: No tweet data could be formatted for tweet ID {tweet_id}."

    return _format_tweets(all_tweets)


def _fetch_xquik_thread(tweet_id: str) -> str:
    api_key = os.getenv("XQUIK_API_KEY")
    if not api_key:
        return "Error: XQUIK_API_KEY not found in environment variables."

    headers = {"x-api-key": api_key}
    all_tweets = []

    try:
        console.print(f"Fetching Xquik main tweet ID: {tweet_id}", style="cyan")
        main_tweet_url = f"{XQUIK_BASE_URL}/api/v1/x/tweets/{tweet_id}"
        response = requests.get(
            main_tweet_url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()

        data = response.json()
        tweet = data.get("tweet")
        if not tweet:
            return f"Error: Failed to fetch main tweet {tweet_id}. No tweet returned."

        all_tweets.append(_normalize_xquik_tweet(tweet, data.get("author")))
    except requests.exceptions.RequestException as e:
        return f"Error: Network or API error fetching main tweet {tweet_id}: {e}"
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
        return f"Error: Unexpected error processing main tweet response: {e}"

    try:
        console.print(
            f"Fetching Xquik conversation thread for ID: {tweet_id}", style="cyan"
        )
        thread_url = f"{XQUIK_BASE_URL}/api/v1/x/tweets/{tweet_id}/thread"
        seen_ids = {tweet.get("id") for tweet in all_tweets}
        seen_cursors = set()
        cursor = None

        while True:
            params = {"cursor": cursor} if cursor else None
            response = requests.get(
                thread_url,
                headers=headers,
                params=params,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()

            data = response.json()
            thread_tweets = data.get("tweets", [])
            for tweet in thread_tweets:
                tweet_id_value = tweet.get("id")
                if tweet_id_value in seen_ids:
                    continue

                all_tweets.append(_normalize_xquik_tweet(tweet))
                seen_ids.add(tweet_id_value)

            if not data.get("has_next_page"):
                break

            next_cursor = data.get("next_cursor")
            if not next_cursor or next_cursor in seen_cursors:
                break

            seen_cursors.add(next_cursor)
            cursor = next_cursor
    except requests.exceptions.RequestException as e:
        console.print(
            f"Warning: Network or API error fetching Xquik thread {tweet_id}: {e}",
            style="yellow",
        )
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
        console.print(
            f"Warning: Unexpected error processing Xquik thread response: {e}",
            style="yellow",
        )

    return _format_tweets(all_tweets)


def fetch_tweet_thread(url: str) -> str:
    """
    Fetches the content of a tweet and its potential thread.

    Args:
        url: The URL of the tweet.

    Returns:
        A string containing the formatted tweet thread, or an error message starting with "Error:".
    """
    tweet_id = _extract_tweet_id(url)
    if not tweet_id:
        return f"Error: Could not extract Tweet ID from URL: {url}"

    console.print(f"Extracted Tweet ID: {tweet_id}", style="cyan")
    provider = os.getenv("TWITTER_PROVIDER", "twitterapi").strip().lower()

    if provider == "xquik":
        return _fetch_xquik_thread(tweet_id)

    if provider not in ("twitterapi", "twitterapi.io"):
        return f"Error: Unsupported TWITTER_PROVIDER: {provider}"

    return _fetch_twitterapi_thread(tweet_id)


# Example usage (for testing this script directly)
if __name__ == "__main__":
    # Test with a known tweet URL (replace with a real one, potentially a thread)
    # test_url_single = "https://x.com/levelsio/status/1798629243934064791" # Example single tweet
    test_url_thread_start = "https://x.com/omarsar0/status/1917939469103305013?s=52"  # Example thread start (replace if needed)

    print(f"--- Testing with URL: {test_url_thread_start} ---")
    result = fetch_tweet_thread(test_url_thread_start)
    print("\n--- RESULT ---")
    print(result)
    print("--- END TEST ---")
