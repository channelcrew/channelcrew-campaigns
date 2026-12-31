"""What we saved about campaigns and submitted posts, in the shared ChannelCrew database."""

from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qs, urlparse

from channelcrew_core.db import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
  id TEXT PRIMARY KEY, data TEXT NOT NULL, checked REAL NOT NULL, followed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS campaign_budget (campaign_id TEXT, ts REAL, used REAL, total REAL);
CREATE INDEX IF NOT EXISTS campaign_budget_id ON campaign_budget(campaign_id, ts);
CREATE TABLE IF NOT EXISTS submissions (
  post TEXT PRIMARY KEY, campaign_id TEXT NOT NULL DEFAULT '', posted_at REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'waiting', updated REAL NOT NULL
);
"""
RESULTS = ("submitted", "missed", "approved", "rejected")
DAY = 86400
_POST_SITES = ("youtube.com", "youtu.be", "instagram.com", "tiktok.com", "x.com", "twitter.com", "facebook.com")


def setup(db: DB) -> None:
    db.add_schema(SCHEMA)


def save(db: DB, cid: str, data: dict, now: float | None = None) -> None:
    now = time.time() if now is None else now
    db.x("INSERT INTO campaigns (id,data,checked) VALUES (?,?,?) "
         "ON CONFLICT(id) DO UPDATE SET data=excluded.data, checked=excluded.checked", (cid, json.dumps(data), now))
    if data.get("used") is not None:
        db.x("INSERT INTO campaign_budget VALUES (?,?,?,?)", (cid, now, data["used"], data["total"]))


def load(db: DB, cid: str, max_age: float | None = None) -> dict | None:
    row = db.one("SELECT data, checked FROM campaigns WHERE id=?", (cid,))
    if not row or (max_age is not None and time.time() - row["checked"] > max_age):
        return None
    return {**json.loads(row["data"]), "id": cid, "checked": row["checked"]}


def follow(db: DB, cid: str, on: bool = True) -> None:
    db.x("UPDATE campaigns SET followed=? WHERE id=?", (int(on), cid))


def followed(db: DB) -> list[str]:
    return [row["id"] for row in db.q("SELECT id FROM campaigns WHERE followed=1 ORDER BY id")]


def burn_per_day(db: DB, cid: str, now: float | None = None) -> float | None:
    """Money spent per day over the last week. None until we have readings at least 6 hours apart."""
    now = time.time() if now is None else now
    rows = db.q("SELECT ts, used FROM campaign_budget WHERE campaign_id=? AND ts>=? ORDER BY ts", (cid, now - 7 * DAY))
    if len(rows) < 2 or rows[-1]["ts"] - rows[0]["ts"] < DAY / 4:
        return None
    return max(0.0, (rows[-1]["used"] - rows[0]["used"]) / ((rows[-1]["ts"] - rows[0]["ts"]) / DAY))


def post_key(url: str) -> str:
    """One spelling per post, so the same post cannot be saved twice through different links."""
    parsed = urlparse(url.strip())
    host = re.sub(r"^(www|m)\.", "", (parsed.hostname or "").lower())
    if parsed.scheme != "https" or not any(host == site or host.endswith("." + site) for site in _POST_SITES):
        raise ValueError("paste the full https link of a TikTok, Instagram, YouTube, X or Facebook post")
    parts = [part for part in parsed.path.split("/") if part]
    query = parse_qs(parsed.query)
    if host == "youtu.be" and parts:
        return f"https://youtu.be/{parts[0]}"
    if host == "youtube.com" and (parts[:1] == ["shorts"] and len(parts) > 1 or query.get("v")):
        return f"https://youtu.be/{query['v'][0] if query.get('v') else parts[1]}"
    if host == "facebook.com" and query.get("v"):
        return f"https://facebook.com/watch?v={query['v'][0]}"
    if not parts:
        raise ValueError("that link opens the site, not a post")
    return f"https://{host}/{'/'.join(parts)}"


def add_submission(db: DB, url: str, cid: str, posted_at: float) -> dict:
    """Save a post to submit. Asking again for the same post continues it; another campaign is refused."""
    key = post_key(url)
    row = db.one("SELECT * FROM submissions WHERE post=?", (key,))
    if row and cid and row["campaign_id"] and row["campaign_id"] != cid:
        raise ValueError("this post is already saved for another campaign, and a post can go to one campaign only")
    if not row:
        db.x("INSERT INTO submissions (post,campaign_id,posted_at,updated) VALUES (?,?,?,?)",
             (key, cid, posted_at, time.time()))
    elif cid and not row["campaign_id"]:
        db.x("UPDATE submissions SET campaign_id=? WHERE post=?", (cid, key))
    return dict(db.one("SELECT * FROM submissions WHERE post=?", (key,)))


def set_result(db: DB, url: str, status: str) -> None:
    key = post_key(url)
    if not db.one("SELECT 1 FROM submissions WHERE post=?", (key,)):
        raise ValueError("that post is not saved yet: run `remind` for it first")
    db.x("UPDATE submissions SET status=?, updated=? WHERE post=?", (status, time.time(), key))
