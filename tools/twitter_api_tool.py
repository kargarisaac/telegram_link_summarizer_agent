import os
import re
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()


def _parse_twitter_datetime(datetime_str: str) -> datetime:
    """Parses Twitter's datetime string into a timezone-aware datetime object."""
    # Format: 'Thu May 01 12:03:30 +0000 2025'
    # Need to handle the +0000 timezone correctly
    try:
        # Standard format doesn't handle '+0000' directly as %z prior to Python 3.7/3.11 depending on platform?
        # Let's parse manually or use a robust library if needed.
        # For simplicity, assuming UTC (+0000)
        dt_naive = datetime.strptime(datetime_str, "%a %b %d %H:%M:%S +0000 %Y")
        return dt_naive.replace(tzinfo=timezone.utc)
    except ValueError:
        console.print(f"Error parsing datetime string: {datetime_str}", style="red")
        # Return epoch as a fallback to allow sorting even if parsing fails
        return datetime.fromtimestamp(0, tz=timezone.utc)


def fetch_tweet_thread(url: str) -> str:
    """
    Fetches the content of a tweet and its potential thread using the configured X reader.

    Args:
        url: The URL of the tweet.

    Returns:
        A string containing the formatted tweet thread, or an error message starting with "Error:".
    """
    blipbird_key = os.getenv("BLIPBIRD_API_KEY", "").strip()
    api_base = "https://api.blipbird.com" if blipbird_key else "https://api.twitterapi.io"
    api_key = blipbird_key or os.getenv("TWITTER_API_IO_KEY", "").strip()
    if not api_key:
        return "Error: Set BLIPBIRD_API_KEY to fetch X links."

    def read_tweets(path, params):
        response = requests.get(
            api_base + path, headers={"X-API-Key": api_key}, params=params,
            timeout=30, allow_redirects=False,
        )
        if response.status_code == 410 and not blipbird_key:
            raise ValueError("TwitterAPI.io discontinued service (410). Set BLIPBIRD_API_KEY.")
        if response.status_code != 200:
            raise ValueError(f"X request returned HTTP {response.status_code}")
        data = response.json()
        if data.get("status") in ("error", "failed") or data.get("error"):
            raise ValueError("X provider rejected the request")
        tweets = data.get("tweets")
        if tweets is None and isinstance(data.get("data"), dict):
            tweets = data["data"].get("tweets")
        if not isinstance(tweets, list):
            raise ValueError("Invalid tweet response")
        return tweets

    # 1. Extract Tweet ID
    match = re.search(r"/status(?:es)?/(\d+)", url)
    if not match:
        return f"Error: Could not extract Tweet ID from URL: {url}"
    tweet_id = match.group(1)
    console.print(f"Extracted Tweet ID: {tweet_id}", style="cyan")

    all_tweets = []
    conversation_id = None
    main_tweet_data = None

    # 2. Fetch the main tweet
    try:
        console.print(f"Fetching main tweet ID: {tweet_id}", style="cyan")
        tweets = read_tweets("/twitter/tweets", {"tweet_ids": tweet_id})
        main_tweet_data = next((t for t in tweets if str(t.get("id")) == tweet_id), None)
        if main_tweet_data is None:
            return f"Error: Requested tweet {tweet_id} was not returned."

        all_tweets.append(main_tweet_data)
        conversation_id = main_tweet_data.get("conversationId")
        console.print(
            f"Main tweet fetched. Conversation ID: {conversation_id}", style="green"
        )

    except requests.exceptions.RequestException as e:
        return f"Error: Network or API error fetching main tweet {tweet_id}: {e}"
    except Exception as e:
        return f"Error: Unexpected error processing main tweet response: {e}"

    # 3. Fetch the conversation/thread if conversationId is valid and different from tweet_id
    #    (A single tweet's conversationId is often its own tweet_id)
    if conversation_id and conversation_id != tweet_id:
        try:
            console.print(
                f"Fetching conversation thread ID: {conversation_id}", style="cyan"
            )
            thread_tweets = read_tweets(
                "/twitter/tweet/advanced_search",
                {"query": f"conversation_id:{conversation_id}", "queryType": "Latest"},
            )
            all_tweets.extend(t for t in thread_tweets if str(t.get("id")) != tweet_id)

        except requests.exceptions.RequestException as e:
            console.print(
                f"Warning: Network or API error fetching conversation thread {conversation_id}: {e}",
                style="yellow",
            )
            # Proceed with only the main tweet
        except Exception as e:
            console.print(
                f"Warning: Unexpected error processing conversation thread response: {e}",
                style="yellow",
            )
            # Proceed with only the main tweet

    # 4. Sort tweets by creation date
    all_tweets.sort(
        key=lambda t: _parse_twitter_datetime(
            t.get("createdAt", "Thu Jan 01 00:00:00 +0000 1970")
        )
    )

    # 5. Format the output
    output_lines = []
    for i, tweet in enumerate(all_tweets):
        author_info = tweet.get("author", {})
        username = author_info.get("userName", "unknown_user")
        created_at_str = tweet.get("createdAt", "Unknown time")
        text = tweet.get("text", "").strip()

        # Basic formatting
        line = f"Tweet {i + 1}/{len(all_tweets)} by @{username} ({created_at_str}):\n{text}\n---"
        output_lines.append(line)

    if not output_lines:
        return f"Error: No tweet data could be formatted for tweet ID {tweet_id}."  # Should not happen if main tweet fetch succeeded

    return "\n".join(output_lines).strip()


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
