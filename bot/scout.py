"""Finds popular 3D-print ideas and adds them to the board. Official APIs and feeds only, no scraping.

Sources: YouTube Shorts (key in data/bot/youtube_key), Instagram reels by hashtag (token in
data/bot/instagram_token + IG_USER_ID), Reddit (app id and secret in data/bot/reddit_keys).
A source without its key is skipped. Each takes an optional niche to search for.
"""
import base64
import html
import json
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urlsplit

import ideas

STATE_DIR = os.environ.get("STATE_DIR", "/data")
PER_DAY = int(os.environ.get("SCOUT_PER_DAY") or 5)
IG_USER_ID = os.environ.get("IG_USER_ID", "").strip()
PICTURE_HOSTS = ("ytimg.com", "redd.it", "redditmedia.com")
LOCK = threading.Lock()  # the dashboard and Telegram can both start a run


def words(name: str, default: str) -> list:
    return [w.strip() for w in os.environ.get(name, default).split(",") if w.strip()]


QUERIES = words("SCOUT_YOUTUBE_QUERIES", "3d printed,3d printing ideas")
HASHTAGS = words("SCOUT_HASHTAGS", "3dprinting,3dprinted")
SUBREDDITS = words("SCOUT_SUBREDDITS", "functionalprint,3Dprinting")


def get(url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
    req = urllib.request.Request(url, data, {"User-Agent": "print-shop-scout/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(ideas.MAX_IMAGE + 1)


def secret(name: str) -> str | None:
    try:
        with open(os.path.join(STATE_DIR, name)) as f:
            return f.read().strip() or None
    except FileNotFoundError:
        return None


# -- sources: each returns [{url, title, score, note, image}] ---------------
def youtube(now: datetime, niche: str) -> list:
    key = secret("youtube_key")
    if not key:
        return []
    auth = {"X-Goog-Api-Key": key}  # a header, so the key never appears in a URL
    found = {}
    # a niche search goes further back and by relevance, or unrelated viral videos win
    order, days = ("relevance", 365) if niche else ("viewCount", 30)
    for q in [f"3d printed {niche}"] if niche else QUERIES:
        query = urlencode({
            "part": "snippet", "q": q, "type": "video", "videoDuration": "short", "order": order, "maxResults": 25,
            "publishedAfter": (now - timedelta(days=days)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        for item in json.loads(get(f"https://www.googleapis.com/youtube/v3/search?{query}", auth)).get("items", []):
            found[item["id"]["videoId"]] = item["snippet"]
    if not found:
        return []
    query = urlencode({"part": "statistics", "id": ",".join(list(found)[:50])})
    stats = json.loads(get(f"https://www.googleapis.com/youtube/v3/videos?{query}", auth)).get("items", [])
    out = []
    for item in stats:
        views = int(item.get("statistics", {}).get("viewCount", 0))
        snippet = found[item["id"]]
        out.append({"url": f"https://www.youtube.com/shorts/{item['id']}", "title": html.unescape(snippet["title"]),
                    "score": views, "note": f"{views:,} views",
                    "image": snippet.get("thumbnails", {}).get("high", {}).get("url")})
    return out


def instagram(now: datetime, niche: str) -> list:
    token = secret("instagram_token")
    if not token or not IG_USER_ID:
        return []
    auth = {"Authorization": f"Bearer {token}"}
    out = []
    for tag in [re.sub(r"\W", "", niche)] if niche else HASHTAGS:
        query = urlencode({"user_id": IG_USER_ID, "q": tag})
        found = json.loads(get(f"https://graph.facebook.com/ig_hashtag_search?{query}", auth))["data"]
        if not found:
            continue
        query = urlencode({"user_id": IG_USER_ID, "fields": "caption,permalink,media_type,like_count,comments_count"})
        media = json.loads(get(f"https://graph.facebook.com/{int(found[0]['id'])}/top_media?{query}", auth))["data"]
        for m in media:
            if m.get("media_type") != "VIDEO" or not m.get("permalink"):
                continue  # reels only
            likes, comments = m.get("like_count", 0), m.get("comments_count", 0)
            caption = (m.get("caption") or "").strip().split("\n")[0][:80]
            out.append({"url": m["permalink"], "title": caption, "score": likes + comments,
                        "note": f"{likes:,} likes, {comments:,} comments (#{tag})", "image": None})
    return out


def reddit(now: datetime, niche: str) -> list:
    keys = (secret("reddit_keys") or "").split()  # app id, then secret
    if len(keys) != 2 or not SUBREDDITS:
        return []
    basic = base64.b64encode(f"{keys[0]}:{keys[1]}".encode()).decode()
    token = json.loads(get("https://www.reddit.com/api/v1/access_token", {"Authorization": f"Basic {basic}"},
                           b"grant_type=client_credentials"))["access_token"]
    subs = "+".join(quote(s, safe="") for s in SUBREDDITS)
    if niche:
        path = f"search?{urlencode({'q': niche, 'restrict_sr': 1, 'sort': 'top', 't': 'year', 'limit': 25})}"
    else:
        path = "top?t=week&limit=25"
    listing = json.loads(get(f"https://oauth.reddit.com/r/{subs}/{path}", {"Authorization": f"Bearer {token}"}))
    out = []
    for child in listing["data"]["children"]:
        post = child["data"]
        if post.get("over_18") or post.get("stickied"):
            continue
        out.append({"url": "https://www.reddit.com" + post["permalink"], "title": html.unescape(post["title"])[:200],
                    "score": post.get("ups", 0), "note": f"{post.get('ups', 0):,} upvotes in r/{post['subreddit']}",
                    "image": post.get("thumbnail")})  # words like "self" are refused by picture()
    return out


SOURCES = {"YouTube": youtube, "Instagram": instagram, "Reddit": reddit}


def picture(url: str | None) -> bytes | None:
    """Thumbnail bytes, only from the sources' own picture hosts. A missing picture is fine."""
    host = urlsplit(url or "").hostname or ""
    if not url or not url.startswith("https://") or not any(host == h or host.endswith("." + h) for h in PICTURE_HOSTS):
        return None
    try:
        data = get(url)
        ideas.image_type(data)
        return data
    except (OSError, ValueError):
        return None


def run(now: datetime, niche: str = "") -> tuple[int, list]:
    """Add up to PER_DAY new ideas, taking turns between sources. Returns (added, failed sources)."""
    with LOCK:
        return _run(now, " ".join(niche.split())[:80])


def _run(now: datetime, niche: str) -> tuple[int, list]:
    lists, failed = {}, []
    for name, source in SOURCES.items():
        try:
            lists[name] = sorted(source(now, niche), key=lambda i: -i["score"])
        except urllib.error.HTTPError as e:
            failed.append(f"{name} (HTTP {e.code})")
        except Exception as e:  # one bad source must not stop the others; type only, never the key
            failed.append(f"{name} ({type(e).__name__})")
    added = 0
    while added < PER_DAY and any(lists.values()):
        for name, items in lists.items():
            while items and added < PER_DAY:
                item = items.pop(0)
                try:
                    note = f"{item['note']} · {niche}" if niche else item["note"]
                    ideas.add(item["url"], item["title"], note, f"Scout · {name}", picture(item["image"]))
                except (ideas.Duplicate, ValueError):
                    continue  # already on the board (including passed ones), or unusable
                added += 1
                break
    return added, failed
