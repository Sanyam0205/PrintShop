"""Run: python3 bot/test_link.py  (made-up pages; no network)."""
import json
import os
import socket
import tempfile
import urllib.error
import urllib.request

import bot
import ideas
import linkinfo
import scout

ideas.STATE_DIR = bot.STATE_DIR = scout.STATE_DIR = tempfile.mkdtemp()
server = ideas.start(0)
ideas.lookup = linkinfo.lookup

assert linkinfo.typed("Cable holder 2h 30m, 45g") == ("Cable holder", 2.5, 45.0)
assert linkinfo.typed("3.5 hours 120 grams lamp") == ("lamp", 3.5, 120.0)
assert linkinfo.typed("5G router shelf 4 hooks") == ("router shelf 4 hooks", None, 5.0)  # "5G" reads as grams
assert linkinfo.name_from_url("https://makerworld.com/en/models/12345-cable-holder") == "cable holder"
assert linkinfo.name_from_url("https://www.instagram.com/reel/Ab1Cd/") == "instagram.com Ab1Cd"
assert linkinfo.youtube_id("https://youtu.be/abcdef123") == linkinfo.youtube_id("https://www.youtube.com/shorts/abcdef123")

# our own network is never fetched, also not through a redirect
for bad in ("http://printsbee:8000/x", "http://127.0.0.1/", "http://192.168.1.10/", "file:///etc/passwd"):
    real = socket.getaddrinfo
    socket.getaddrinfo = lambda host, *a, **k: real("172.18.0.2" if host == "printsbee" else host, *a, **k)
    try:
        linkinfo.check_public(bad)
        raise AssertionError(bad)
    except ValueError:
        pass
    finally:
        socket.getaddrinfo = real
try:
    linkinfo.Redirects().redirect_request(None, None, 302, "", {}, "http://127.0.0.1/")
    raise AssertionError("redirect")
except ValueError:
    pass

design = {"design": {"title": "Clip", "downloadCount": 1500, "license": "BY", "designCreator": {"name": "M"},
                     "instances": [{"prediction": 9000, "weight": 42,
                                    "instanceFilaments": [{"type": "PLA", "color": "#000000FF"}]}]}}
PAGE = (f'<html><head><title>x</title><meta property="og:image" content="/i.jpg">'
        f'<script type="application/json">{json.dumps(design)}</script></head><body>hi</body></html>').encode()
JPEG = b"\xff\xd8\xff000"


def fake(url, limit):
    if "blocked" in url:
        raise urllib.error.HTTPError(url, 403, "no", {}, None)
    if "challenge" in url:
        return b"<title>Just a moment...</title>"
    return JPEG if url.endswith(".jpg") else PAGE


linkinfo.fetch = fake
got = linkinfo.lookup("https://example.com/models/1-clip")
assert got["name"] == "Clip" and got["image"] == JPEG and got["details"]["licence"] == "BY"
assert got["details"]["variations"][0] == {"name": "", "hours": 2.5, "grams": 42.0, "material": "PLA", "colours": ["#000000"]}
assert "1,500 downloads" in got["notes"] and "42 g" in got["notes"]

for url in ("https://blocked.example/en/models/9-desk-tray", "https://challenge.example/en/models/9-desk-tray"):
    got = linkinfo.lookup(url)
    assert got["name"] == "desk tray" and got["details"] is None and "not readable" in got["notes"]
got = linkinfo.lookup("https://blocked.example/m/9-desk-tray", "My tray 1h 20g")
assert got["name"] == "My tray" and got["details"]["variations"][0]["grams"] == 20

# YouTube goes through the API
with open(os.path.join(scout.STATE_DIR, "youtube_key"), "w") as f:
    f.write("SECRET")
asked = []
scout.get = lambda url, headers=None, data=None: asked.append(url) or json.dumps({"items": [{
    "snippet": {"title": "Dragon &amp; egg", "channelTitle": "C", "thumbnails": {"high": {"url": "https://i.ytimg.com/a.jpg"}}},
    "statistics": {"viewCount": "5000"}}]}).encode()
got = linkinfo.lookup("https://youtube.com/shorts/abcdef123")
assert got["name"] == "Dragon & egg" and "5,000 views" in got["notes"] and "SECRET" not in asked[0]


# the dashboard's add box
def post(body):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/ideas", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


code, idea = post({"url": "https://example.com/models/1-clip"})
assert code == 200 and idea["name"] == "Clip" and idea["grams"] == 42 and idea["hours"] == 2.5 and idea["has_image"]
assert post({"url": "https://example.com/models/1-clip"})[0] == 409
assert post({"url": "javascript:x"})[0] == 400

# a link pasted in the group, no command
sent = []
bot.CHAT_ID = "-100"
bot.send = lambda text, buttons=None: sent.append((text, buttons))
noon = bot.datetime(2026, 12, 18, 12, 0).astimezone()


def group(text):
    bot.handle({"message": {"chat": {"id": -100}, "from": {"first_name": "Asha"}, "text": text}}, {}, noon)


group("https://blocked.example/en/models/7-phone-stand 3h 60g")
new = ideas.all_ideas()[0]
assert new["name"] == "phone stand" and new["grams"] == 60 and new["hours"] == 3 and new["added_by"] == "Asha"
assert "phone stand" in sent[0][0]
assert [b["callback_data"] for b in sent[0][1]] == [f"short:{new['id']}", f"pass:{new['id']}"]
sent.clear()
group("no link here")
assert not sent
server.shutdown()
print("ok")

# a short link that lands on a refusing site is named from where it landed
def short_link(url, limit):
    raise urllib.error.HTTPError("https://blocked.example/en/models/5-monitor-phone-mount", 403, "no", {}, None)


real, linkinfo.fetch = linkinfo.fetch, short_link
assert linkinfo.lookup("https://share.example/abc")["name"] == "monitor phone mount"
linkinfo.fetch = real

# mentioning the bot: with a link it saves (mention left out of the name), with words it scouts that niche
asked = []
bot.run_scout = lambda state, now, niche="": asked.append(niche) or 0
group("@Some_bot https://blocked.example/en/models/8-pen-cup")
assert any(i["name"] == "pen cup" for i in ideas.all_ideas())
group("@Some_bot desk organisers")
group("/scout@Some_bot cable clips")
group("just chatting")
assert asked == ["desk organisers", "cable clips"], asked
print("mention ok")

# a screenshot: offer, name, then the file link
bot.photo = lambda message: JPEG if message.get("photo") else None
bot.telegram = lambda method, body, timeout=20: {}
numbers = iter(range(100, 200))
bot.send = lambda text, buttons=None, ask=False: sent.append((text, buttons)) or {"message_id": next(numbers)}
state = {}


def say(**message):
    bot.handle({"message": {"chat": {"id": -100}, "from": {"first_name": "Asha"}, **message}}, state, noon)


def press(data, message_id):
    bot.handle({"callback_query": {"id": "1", "data": data, "from": {"first_name": "Asha"},
                                   "message": {"chat": {"id": -100}, "message_id": message_id}}}, state, noon)


before = len(ideas.all_ideas())
say(photo=[{"file_id": "a"}])  # 100: save it?
assert "recommendation" in sent[-1][0] and len(ideas.all_ideas()) == before
press("save:0", 100)  # 101: name?
say(text="Moon lamp 3h 80g", reply_to_message={"message_id": 101})  # 102: file link?
lamp = ideas.all_ideas()[0]
assert (lamp["name"], lamp["url"], lamp["grams"], lamp["hours"], lamp["has_image"], lamp["status"]) == ("Moon lamp", "", 80, 3, True, "new")
say(text="https://example.com/moon.3mf", reply_to_message={"message_id": 102})
assert ideas.get(lamp["id"])["file_url"] == "https://example.com/moon.3mf" and len(ideas.all_ideas()) == before + 1
say(photo=[{"file_id": "b"}], caption="Desk tray")  # 104 after the "saved" message: save it?
offer = max(int(k) for k in state["drafts"])
press("save:0", offer)  # the caption is the name, so it saves straight away
assert ideas.all_ideas()[0]["name"] == "Desk tray"
press("nofile:0", max(int(k) for k in state["drafts"]))
say(photo=[{"file_id": "c"}])
press("drop:0", max(int(k) for k in state["drafts"]))
assert len(ideas.all_ideas()) == before + 2 and not state["drafts"]
# dashboard: screenshot without a link, and a page sent by Save to shop (no fetch of the page)
shot = "data:image/jpeg;base64," + __import__("base64").b64encode(JPEG).decode()
server = ideas.start(0)
assert post({"url": "", "name": "Reel thing", "image": shot})[0] == 200
assert post({"url": "", "name": "nothing"})[0] == 400
code, saved = post({"url": "https://blocked.example/en/models/3-rack", "name": "",
                    "page": {"meta": {"og:title": "Spool rack"}, "json": [{"design": {**design["design"], "title": "Spool rack"}}], "title": "x"}})
assert code == 200 and saved["grams"] == 42 and saved["details"]["designer"] == "M" and "not readable" not in saved["notes"], saved
server.shutdown()
print("screenshot ok")
