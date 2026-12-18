"""Reads a link the owners pasted: title, picture, popularity, licence, print time, grams, colours.

One plain request per link, under our own name. A site that refuses is not worked around: the idea is
still saved, named from the link, with whatever was typed next to it ("Cable holder 2h 30m 45g").
"""
import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

import ideas
import scout

MAX_PAGE = 3 * 1024 * 1024
CHECK_PAGE = re.compile(r"just a moment|verify (you are|that you are) (a )?human|are you a robot|captcha|access denied", re.I)
TYPED_HOURS = re.compile(r"\b(\d+(?:\.\d+)?)\s*h(?:rs?|ours?)?(?:\s*(\d+)\s*m(?:ins?)?)?(?![a-z0-9])", re.I)
TYPED_GRAMS = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:g|gm|gms|grams?)(?![a-z0-9])", re.I)


# -- fetching ---------------------------------------------------------------
def check_public(url: str):
    """A pasted link must not reach our own containers or the home network."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not a web address")
    # shortcut: checked at lookup time only (DNS rebinding); pin the address if outsiders can ever paste links
    for info in socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("private address")


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, limit: int) -> bytes:
    check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": "print-shop-link-preview/1.0", "Accept-Language": "en"})
    with urllib.request.build_opener(Redirects).open(req, timeout=15) as r:
        return r.read(limit)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta, self.json, self.words, self.title, self.tag = {}, [], [], "", None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (key := a.get("property") or a.get("name")):
            self.meta.setdefault(key, a.get("content") or "")
        if tag == "script":
            self.tag = "json" if a.get("type") in ("application/ld+json", "application/json") else "skip"
        elif tag in ("title", "style"):
            self.tag = tag

    def handle_endtag(self, tag):
        if tag in ("script", "title", "style"):
            self.tag = None

    def handle_data(self, data):
        if self.tag == "json":
            try:
                self.json.append(json.loads(data))
            except ValueError:
                pass
        elif self.tag == "title":
            self.title += data
        elif self.tag is None and data.strip():
            self.words.append(data.strip())


# -- understanding a page ---------------------------------------------------
def walk(node):
    """Every dict inside parsed JSON."""
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from walk(item)


def first(node: dict, *keys):
    return next((node[k] for k in keys if node.get(k) not in (None, "", [])), None)


def number(value) -> float | None:
    """12, "1,234", "1.2k" -> float."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    m = re.fullmatch(r"\s*([\d,]*\.?\d+)\s*([kKmM]?)\s*", str(value or ""))
    return float(m[1].replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6}[m[2].lower()] if m else None


COUNTS = {
    "downloads": ("downloadCount", "download_count", "downloadsCount"),
    "likes": ("likeCount", "likesCount", "like_count"),
    "prints": ("printCount", "makesCount", "make_count"),
}


def profile(node: dict) -> dict | None:
    """A print profile ("variation") if this dict looks like one."""
    seconds = number(first(node, "prediction", "printTime", "print_time", "printTimeSeconds"))
    hours = seconds / 3600 if seconds else number(first(node, "printDuration", "print_duration"))
    grams = number(first(node, "weight", "filamentWeight", "filament_weight"))
    if not hours or not (grams or seconds):
        return None
    filaments = first(node, "instanceFilaments", "filaments", "materials")
    filaments = [f for f in filaments if isinstance(f, dict)] if isinstance(filaments, list) else []
    colours = ["#" + m[1].lower() for f in filaments
               if (m := re.fullmatch(r"#?([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?", str(first(f, "color", "colour") or "")))]
    material = next((str(m) for f in filaments if (m := first(f, "type", "material"))), "")
    return {"name": str(first(node, "title", "name") or "")[:80], "hours": round(hours, 1),
            "grams": round(grams, 1) if grams else None, "material": material[:20], "colours": colours[:16]}


def parse_page(data: dict) -> dict:
    """data = {meta: {og:..}, json: [JSON scripts], text: visible text, title: <title>}."""
    meta, dicts = data["meta"], list(walk(data["json"]))
    known = [k for keys in COUNTS.values() for k in keys] + ["instances", "license", "licence", "designCreator"]
    main = max(dicts, key=lambda d: sum(k in d for k in known), default={})
    if not any(k in main for k in known):
        main = {}
    designer = first(main, "designCreator", "user", "creator", "author")
    if isinstance(designer, dict):
        designer = first(designer, "name", "publicUsername", "handle", "username")
    licence = first(main, "license", "licence")
    if isinstance(licence, dict):
        licence = first(licence, "name", "abbreviation", "url")
    out = {"title": html.unescape(str(first(main, "title") or meta.get("og:title") or data["title"] or "")).strip()[:200],
           "image": meta.get("og:image") or meta.get("twitter:image"),
           "designer": str(designer or "")[:80], "licence": str(licence or "")[:80]}
    for field, keys in COUNTS.items():
        value = number(first(main, *keys))
        out[field] = int(value) if value is not None else None
    offer = next((d["offers"] for d in dicts if isinstance(d.get("offers"), dict)), {})
    price = number(offer.get("price"))
    out["price"] = "free" if price == 0 else f"{offer.get('priceCurrency', '')} {price:g}".strip() if price else ""
    variations = []
    for node in (walk(main["instances"]) if main.get("instances") else dicts):
        if (p := profile(node)) and p not in variations:
            variations.append(p)
    out["variations"] = variations[:8]
    return out


# -- putting it together ----------------------------------------------------
def typed(text: str) -> tuple[str, float | None, float | None]:
    """Takes "2h 30m" and "45g" out of what was typed: (the rest, hours, grams)."""
    hours = grams = None
    if m := TYPED_HOURS.search(text):
        hours, text = round(float(m[1]) + int(m[2] or 0) / 60, 2), text[:m.start()] + text[m.end():]
    if m := TYPED_GRAMS.search(text):
        grams, text = float(m[1]), text[:m.start()] + text[m.end():]
    return " ".join(text.split()).strip(" ,-"), hours, grams


def name_from_url(url: str) -> str:
    """".../models/12345-cable-holder" -> "cable holder"."""
    parts = urlsplit(url)
    last = unquote(parts.path.rstrip("/").split("/")[-1])
    words = re.sub(r"[-_+]+", " ", re.sub(r"^\d+-", "", last)).strip()
    site = parts.netloc.removeprefix("www.")
    # an id such as a reel's code says nothing; a real slug has a space in it
    return words[:100] if " " in words else f"{site} {last}".strip()[:100]


def youtube_id(url: str) -> str | None:
    p = urlsplit(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        found = p.path.strip("/")
    elif host == "youtube.com":
        found = p.path.split("/")[2] if p.path.startswith("/shorts/") else parse_qs(p.query).get("v", [""])[0]
    else:
        return None
    return found if re.fullmatch(r"[\w-]{6,20}", found) else None


def youtube(video: str) -> dict | None:
    key = scout.secret("youtube_key")
    if not key:
        return None
    query = urlencode({"part": "snippet,statistics", "id": video})
    items = json.loads(scout.get(f"https://www.googleapis.com/youtube/v3/videos?{query}", {"X-Goog-Api-Key": key})).get("items")
    if not items:
        return None
    snippet, views = items[0]["snippet"], int(items[0].get("statistics", {}).get("viewCount", 0))
    return {"title": html.unescape(snippet["title"]), "image": snippet.get("thumbnails", {}).get("high", {}).get("url"),
            "note": f"{views:,} views · {snippet.get('channelTitle', '')}".strip(" ·")}


def read_page(url: str) -> dict | None:
    """What the page says about itself. If it would not let us read it: None, or where we were refused."""
    try:
        page = Page()
        page.feed(fetch(url, MAX_PAGE).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:  # a short link has been followed by now, so the address may name the product
        return {"refused": e.url}
    except (OSError, ValueError):
        return None
    if CHECK_PAGE.search(page.title + " " + " ".join(page.words)[:600]):
        return None
    info = parse_page({"meta": page.meta, "json": page.json, "title": page.title, "text": " ".join(page.words)})
    if info["image"]:
        info["image"] = urljoin(url, info["image"])
    return info


def picture(url: str | None) -> bytes | None:
    if not url:
        return None
    try:
        data = fetch(url, ideas.MAX_IMAGE + 1)
        ideas.image_type(data)
        return data
    except (OSError, ValueError):
        return None


def lookup(url: str, name: str = "", notes: str = "", page: dict | None = None) -> dict:
    """Fill in an idea from its link. What the person typed wins over what the page says."""
    url = ideas.web_link(url)
    name, hours, grams = typed(name)
    notes, more_hours, more_grams = typed(notes) if not (hours or grams) else (notes, None, None)
    hours, grams = hours or more_hours, grams or more_grams
    video = youtube_id(url)
    try:
        info = youtube(video) if video else None
    except (OSError, ValueError, KeyError):
        info = None
    if page:  # already read in the owner's own browser: nothing to fetch but the picture
        info = parse_page({"meta": dict(page.get("meta") or {}), "json": page.get("json") or [],
                           "title": str(page.get("title") or ""), "text": ""})
        info["image"] = urljoin(url, info["image"]) if info["image"] else None
    info = info or read_page(url)
    found, details, landed = [], None, url
    if info is None or "refused" in info:
        found.append("page not readable")
        landed, info = (info or {}).get("refused") or url, {}
    elif info.get("note"):
        found.append(info["note"])
    variations = info.get("variations") or []
    if hours or grams:
        variations = [{"name": "as typed", "hours": hours, "grams": grams, "material": "", "colours": []}]
    if variations or any(info.get(k) for k in ("downloads", "likes", "prints", "licence", "designer", "price")):
        details = {"site": urlsplit(url).netloc.removeprefix("www."), "variations": variations,
                   **{k: info.get(k) for k in ("designer", "downloads", "likes", "prints", "licence", "price")}}
        found += [f"{details[k]:,} {k}" for k in ("downloads", "likes", "prints") if details.get(k)][:2]
    if variations:
        v = variations[0]
        found += [f"{v['hours']:g} h" if v["hours"] else "", f"{v['grams']:g} g" if v["grams"] else ""]
    return {"name": name or info.get("title") or name_from_url(landed),
            "notes": " · ".join(filter(None, [notes, *found])),
            "image": picture(info.get("image")), "details": details}
