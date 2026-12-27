"""Fill the Watched, Played and Written sections of a built index.html with recent activity.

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
LIMIT = 6
NO_COVER = "2a96cbd8b46e442fc41c2b86b821562f"  # Last.fm's grey star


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


def picture(markup):
    """First image address inside a feed entry's HTML."""
    found = re.search(r'<img[^>]+src="([^"]+)"', markup)
    return html.unescape(found.group(1)) if found else ""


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
        yield title, " · ".join(note), film.get("link", ""), picture(film.get("description", ""))


def written():
    for item in ET.fromstring(get(SUBSTACK)).iter("item"):
        post = fields(item)
        yield post["title"], day(parsedate_to_datetime(post["pubDate"])), post.get("link", ""), ""


def plain(text):
    """Lowercase letters and digits only, without "(feat. ...)" or "[Remastered]"."""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"[(\[].*?[)\]]", "", text.lower()))


def cover(track, artist, album):
    """Album cover from Apple's public search: sharper than Last.fm's, which is the fallback.

    Only the same song by the same artist counts, and the same album wins if it is listed.
    """
    query = urllib.parse.urlencode({"term": "%s %s" % (artist, track), "entity": "song", "limit": 25})
    try:
        songs = json.loads(get("https://itunes.apple.com/search?" + query))["results"]
    except Exception as error:
        print("cover lookup: %s" % type(error).__name__)
        return "", False
    matches = [song for song in songs
               if plain(song.get("trackName", "")) == plain(track)
               and plain(artist) in plain(song.get("artistName", ""))]
    same_album = [song for song in matches if album and plain(song.get("collectionName", "")) == plain(album)]
    best = (same_album or matches or [{}])[0]
    return best.get("artworkUrl100", "").replace("100x100", "600x600"), bool(same_album)


def played():
    seen = set()
    query = urllib.parse.urlencode({
        "method": "user.getrecenttracks",
        "user": LASTFM_USER,
        "api_key": os.environ["LASTFM_API_KEY"].strip(),
        "format": "json",
        "limit": LIMIT * 5,
    })
    for track in json.loads(get(LASTFM + "?" + query))["recenttracks"]["track"]:
        if "date" not in track:
            continue  # playing right now; it would be stale by the time anyone reads it
        if track["url"] in seen:
            continue  # on repeat; once is enough
        seen.add(track["url"])
        if len(seen) > LIMIT:
            return
        artist = track["artist"]["#text"]
        covers = [image["#text"] for image in track.get("image", [])
                  if image["size"] == "extralarge" and image["#text"] and NO_COVER not in image["#text"]]
        image, same_album = cover(track["name"], artist, track.get("album", {}).get("#text", ""))
        if covers and not same_album:
            image = covers[0]  # Last.fm knows which album was played
        print("  cover: %s: %s" % (track["name"], "album match" if same_album else
                                   "last.fm" if covers else "song match" if image else "none"))
        when = datetime.fromtimestamp(int(track["date"]["uts"]), timezone.utc)
        yield track["name"], "%s · %s" % (artist, day(when)), track["url"], image


TILE = """          <li>
            <a class="tile" href="{link}" target="_blank" rel="noopener">
              {art}
              <span class="tile-body">
                <span class="row-name">{title}</span>
                <span class="row-value">{note}</span>
              </span>
            </a>
          </li>"""

ROW = """            <li>
              <a class="row" href="{link}" target="_blank" rel="noopener">
                <span class="row-name">{title}</span>
                <span class="row-value">{note}</span>
              </a>
            </li>"""


def build(entries, template):
    out = []
    for title, note, link, image in entries:
        if not link.startswith("https://"):
            continue
        art = '<span class="tile-art"></span>'
        if image.startswith("https://"):
            art = '<img class="tile-art" src="%s" alt="" loading="lazy">' % html.escape(image)
        out.append(template.format(
            link=html.escape(link), title=html.escape(title), note=html.escape(note), art=art))
        if len(out) == LIMIT:
            break
    return "\n".join(out)


def block(name):
    return re.compile(r"(<!-- feed:%s -->\n)(.*?)(\n *<!-- /feed:%s -->)" % (name, name), re.S)


def main(path):
    with open(path, encoding="utf-8") as f:
        page = f.read()
    live = None

    for name, source, template in (
            ("watched", watched, TILE), ("played", played, TILE), ("written", written, ROW)):
        if name == "played" and not os.environ.get("LASTFM_API_KEY", "").strip():
            print("played: no LASTFM_API_KEY secret, panel stays hidden")
            continue
        try:
            body = build(source(), template)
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
            if template is TILE and "tile" not in body:
                body = ""
        if not body:
            continue
        page = block(name).sub(lambda m: m.group(1) + body + m.group(3), page)
        page = page.replace('data-feed="%s" hidden' % name, 'data-feed="%s"' % name)

    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


if __name__ == "__main__":
    main(sys.argv[1])
