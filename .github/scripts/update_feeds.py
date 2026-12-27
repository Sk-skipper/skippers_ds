"""Fill the "Recently" section of a built index.html with recent activity.

Runs in the Pages workflow on the copy being deployed, never on the source file.
Usage: python update_feeds.py _site/index.html
Each feed replaces what sits between its <!-- feed:NAME --> markers. If a feed
can't be read, the block already on the live site is kept.
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

LIVE = "https://sk-skipper.github.io/skippers_ds/"
LETTERBOXD = "https://letterboxd.com/SK_skipper/rss/"
SUBSTACK = "https://skskipper.substack.com/feed"
LASTFM = "https://ws.audioscrobbler.com/2.0/"
LASTFM_USER = "SK_skipper"
LIMIT = 5


def get(url):
    agent = "Mozilla/5.0 (compatible; skippers_ds-site/1.0; +%s)" % LIVE
    request = urllib.request.Request(url, headers={"User-Agent": agent})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def day(moment):
    return "%s %d" % (moment.strftime("%b"), moment.day)


def fields(item):
    """Child elements by tag name, without the XML namespace."""
    return {child.tag.split("}")[-1]: (child.text or "").strip() for child in item}


def watched():
    for item in ET.fromstring(get(LETTERBOXD)).iter("item"):
        film = fields(item)
        if not film.get("filmTitle"):
            continue  # a list, not a diary entry
        title = film["filmTitle"]
        if film.get("filmYear"):
            title += " (%s)" % film["filmYear"]
        note = []
        if film.get("memberRating"):
            note.append("%g/5" % float(film["memberRating"]))
        if film.get("watchedDate"):
            note.append(day(datetime.strptime(film["watchedDate"], "%Y-%m-%d")))
        yield title, " · ".join(note), film.get("link", "")


def written():
    for item in ET.fromstring(get(SUBSTACK)).iter("item"):
        post = fields(item)
        yield post["title"], day(parsedate_to_datetime(post["pubDate"])), post.get("link", "")


def played():
    query = urllib.parse.urlencode({
        "method": "user.getrecenttracks",
        "user": LASTFM_USER,
        "api_key": os.environ["LASTFM_API_KEY"].strip(),
        "format": "json",
        "limit": LIMIT + 1,
    })
    for track in json.loads(get(LASTFM + "?" + query))["recenttracks"]["track"]:
        if "date" not in track:
            continue  # playing right now; it would be stale by the time anyone reads it
        when = datetime.fromtimestamp(int(track["date"]["uts"]), timezone.utc)
        yield "%s — %s" % (track["name"], track["artist"]["#text"]), day(when), track["url"]


def rows(entries):
    out = []
    for title, note, link in entries:
        if not link.startswith("https://"):
            continue
        out.append(
            '              <li>\n'
            '                <a class="row" href="%s" target="_blank" rel="noopener">\n'
            '                  <span class="row-name">%s</span>\n'
            '                  <span class="row-value">%s</span>\n'
            '                </a>\n'
            '              </li>' % (html.escape(link), html.escape(title), html.escape(note)))
        if len(out) == LIMIT:
            break
    return "\n".join(out)


def block(name):
    return re.compile(r"(<!-- feed:%s -->\n)(.*?)(\n *<!-- /feed:%s -->)" % (name, name), re.S)


def main(path):
    with open(path, encoding="utf-8") as f:
        page = f.read()
    live = None

    for name, source in (("watched", watched), ("written", written), ("played", played)):
        if name == "played" and not os.environ.get("LASTFM_API_KEY", "").strip():
            print("played: no LASTFM_API_KEY secret, panel stays hidden")
            continue
        try:
            body = rows(source())
            print("%s: %d entries" % (name, body.count("<li>")))
        except Exception as error:  # one broken feed must not stop the deploy
            print("::warning::%s: %s: %s" % (name, type(error).__name__, error))
            if live is None:
                try:
                    live = get(LIVE).decode("utf-8")
                except Exception:
                    live = ""
            old = block(name).search(live)
            body = old.group(2) if old else ""
        if not body:
            continue
        page = block(name).sub(lambda m: m.group(1) + body + m.group(3), page)
        page = page.replace('data-feed="%s" hidden' % name, 'data-feed="%s"' % name)

    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main(sys.argv[1])
