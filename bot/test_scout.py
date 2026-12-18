"""Run: python3 bot/test_scout.py  (every source is faked; no network)."""
import json
import os
import tempfile
import urllib.request
from datetime import datetime

import bot
import ideas
import scout

ideas.STATE_DIR = bot.STATE_DIR = scout.STATE_DIR = tempfile.mkdtemp()
ideas.init()
noon = datetime(2026, 12, 18, 12, 0).astimezone()

LISTING = {"data": {"children": [{"data": d} for d in (
    {"title": "Desk &amp; cable clip", "permalink": "/r/x/comments/1/", "subreddit": "x", "ups": 9,
     "thumbnail": "https://b.thumbs.redditmedia.com/a.jpg"},
    {"title": "Second", "permalink": "/r/x/comments/2/", "subreddit": "x", "ups": 3, "thumbnail": "self"},
    {"title": "Rude", "permalink": "/r/x/comments/3/", "subreddit": "x", "ups": 99, "over_18": True})]}}
JPEG = b"\xff\xd8\xff000"
seen = []


def fake(url, headers=None, data=None):
    seen.append((url, headers or {}))
    if "youtube/v3/search" in url:
        return json.dumps({"items": [{"id": {"videoId": v}, "snippet": {"title": f"Toy &#39;{v}&#39;", "thumbnails": {
            "high": {"url": "https://i.ytimg.com/vi/a.jpg"}}}} for v in ("aaa", "bbb")]}).encode()
    if "youtube/v3/videos" in url:
        return json.dumps({"items": [{"id": "aaa", "statistics": {"viewCount": "10"}},
                                     {"id": "bbb", "statistics": {"viewCount": "5000"}}]}).encode()
    if "ig_hashtag_search" in url:
        return b'{"data":[{"id":"17"}]}'
    if "top_media" in url:
        return json.dumps({"data": [
            {"media_type": "IMAGE", "permalink": "https://www.instagram.com/p/x/", "like_count": 999},
            {"media_type": "VIDEO", "permalink": "https://www.instagram.com/reel/r1/", "like_count": 50,
             "caption": "Flexi dragon\nmore text"}]}).encode()
    if url.endswith("/access_token"):
        return b'{"access_token":"t"}'
    if "oauth.reddit.com" in url:
        return json.dumps(LISTING).encode()
    return JPEG


scout.get = fake

# Without keys nothing is fetched.
assert scout.youtube(noon, "") == scout.instagram(noon, "") == scout.reddit(noon, "") == [] and not seen
for name, value in (("youtube_key", "YTSECRET"), ("instagram_token", "IGSECRET"), ("reddit_keys", "id\nRDSECRET")):
    with open(os.path.join(scout.STATE_DIR, name), "w") as f:
        f.write(value + "\n")
scout.IG_USER_ID = "1"

# Turns between sources, most popular first, capped per day.
scout.PER_DAY = 3
assert scout.run(noon) == (3, [])
got = {i["added_by"]: i for i in ideas.all_ideas()}
assert got["Scout · YouTube"]["name"] == "Toy 'bbb'" and got["Scout · YouTube"]["has_image"]
assert got["Scout · Instagram"]["name"] == "Flexi dragon" and "/reel/" in got["Scout · Instagram"]["url"]
assert got["Scout · Reddit"]["name"] == "Desk & cable clip"
assert not any("SECRET" in url for url, _ in seen)  # keys travel in headers only

# A second run adds only what is new; a broken source does not stop the rest.
scout.PER_DAY = 10
scout.SOURCES["Instagram"] = lambda now, niche: 1 / 0
added, failed = scout.run(noon)
assert added == 2 and failed == ["Instagram (ZeroDivisionError)"], (added, failed)
assert scout.run(noon)[0] == 0

# A niche changes what is searched and is noted on the card.
seen.clear()
scout.youtube(noon, "desk toys")
scout.reddit(noon, "desk toys")
urls = " ".join(u for u, _ in seen)
assert "q=3d+printed+desk+toys" in urls and "order=relevance" in urls and "/search?q=desk+toys" in urls
real, cap = scout.SOURCES, scout.PER_DAY
other = tempfile.mkdtemp()  # a separate board, so the counts below are unchanged
ideas.STATE_DIR = other
ideas.init()
scout.SOURCES = {"Reddit": lambda now, niche: [{"url": "https://x.com/n", "title": "Niche thing", "score": 1, "note": "n", "image": None}]}
assert scout.run(noon, "  desk   toys ")[0] == 1 and ideas.all_ideas()[0]["notes"] == "n · desk toys"
ideas.STATE_DIR, scout.SOURCES = bot.STATE_DIR, real

# Pictures only from the sources' own hosts.
assert scout.picture("https://evil.example/x.jpg") is None and scout.picture("http://i.ytimg.com/a.jpg") is None

# Bot: the daily run happens once; scout ideas are announced; one tap shortlists.
sent = []
bot.CHAT_ID = "-100"
bot.send = lambda text, buttons=None: sent.append((text, buttons))
bot.telegram = lambda *a, **k: {}
runs = []
scout.run = lambda now, niche="": runs.append(niche) or (0, ["YouTube (HTTP 403)"])
state = {}
bot.check_scout(state, noon.replace(hour=7))
bot.check_scout(state, noon)
bot.check_scout(state, noon)
assert len(runs) == 1 and "HTTP 403" in sent[0][0]
sent.clear()
bot.check_ideas(state, noon)
assert len(sent) == 5 and "views" in "".join(t for t, _ in sent)
data = sent[0][1][0]["callback_data"]


def press(data):
    bot.handle({"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": -100}}}}, {}, noon)


press(data)
idea_id = int(data.split(":")[1])
assert ideas.get(idea_id)["status"] == "shortlist"
press(f"pass:{idea_id}")
assert ideas.get(idea_id)["status"] == "rejected"

# /scout <niche> answers even at night and leaves the daily run alone.
sent.clear()
runs.clear()
daily = state["scout"]
bot.handle({"message": {"chat": {"id": -100}, "text": "/scout desk toys"}}, state, noon.replace(hour=23))
assert runs == ["desk toys"] and state["scout"] == daily and "desk toys" in sent[-1][0]

# The dashboard's search box.
server = ideas.start(0)
ideas.find = lambda niche: (2, [])
req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/scout", b'{"query":"lamps"}', {"Content-Type": "application/json"})
assert json.load(urllib.request.urlopen(req)) == {"added": 2, "failed": []}
server.shutdown()

# A reel pasted into the group is saved without a command.
sent.clear()
bot.handle({"message": {"chat": {"id": -100}, "from": {"first_name": "Asha"},
                        "text": "look https://www.instagram.com/reel/zzz/?igsh=1"}}, {}, noon)
assert "Asha" in sent[0][0] and ideas.all_ideas()[0]["url"].startswith("https://www.instagram.com/reel/zzz")
sent.clear()
bot.handle({"message": {"chat": {"id": -100}, "text": "see https://example.com/x"}}, {}, noon)
assert not sent
print("ok")
