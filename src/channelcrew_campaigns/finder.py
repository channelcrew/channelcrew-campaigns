"""Scan the public list and rank what is open."""

from __future__ import annotations

import re

from channelcrew_core.db import DB

from . import store
from .page import PageChanged, parse_campaign, parse_discover
from .site import Refused, Site, SiteError

DEFAULTS = {"campaigns": {"platforms": ["youtube", "instagram", "tiktok"], "pages_per_scan": 30, "min_budget_left": 300}}
FRESH = 3600        # a page read within the last hour is not read again


def refresh(db: DB, site: Site, cid: str, max_age: float | None = None) -> dict:
    saved = store.load(db, cid, max_age) if max_age is not None else None
    if saved:
        return saved
    store.save(db, cid, parse_campaign(site.campaign(cid)))
    return store.load(db, cid)


def scan(db: DB, site: Site, search: str = "", pages: int | None = 30, progress=lambda done, total: None) -> dict:
    """Read the Discover list, then the matching campaign pages (biggest budget left first)."""
    cards = parse_discover(site.discover())
    words = [re.compile(r"(?<!\w)" + re.escape(word), re.I) for word in search.split()]     # from the start of a word
    matching = [card for card in cards if all(word.search(card["text"]) for word in words)]
    matching.sort(key=lambda card: -(card["left"] if card["left"] is not None else -1))
    chosen = matching if pages is None else matching[:pages]
    found, unread, stopped, changed = [], 0, "", 0
    for n, card in enumerate(chosen, 1):
        progress(n, len(chosen))
        try:
            found.append(refresh(db, site, card["id"], FRESH))
        except Refused as exc:
            stopped = str(exc)
            unread += len(chosen) - n + 1
            break
        except PageChanged:
            changed += 1
            unread += 1
        except SiteError:
            unread += 1
    if changed and changed >= len(chosen) / 2:
        raise PageChanged(f"{changed} of {len(chosen)} campaign pages could not be read: the layout has probably changed")
    return {"listed": len(cards), "matching": len(matching), "read": len(found), "unread": unread,
            "stopped": stopped, "campaigns": found}


def usable(campaign: dict, platforms: list[str], min_left: float) -> bool:
    """Open, pays on a platform the user posts to, and has money left (or does not say)."""
    return (campaign["open"] and bool(set(campaign["platforms"]) & set(platforms))
            and (campaign["left"] is None or campaign["left"] >= min_left))


def best_rate(campaign: dict, platforms: list[str]) -> dict | None:
    """The platform that starts paying at the fewest views."""
    options = [{"platform": p, **r} for p, r in campaign["rates"].items() if p in platforms and r["min_views"] is not None]
    return min(options, key=lambda r: (r["min_views"], -r["rate"]), default=None)


def rank(campaigns: list[dict], platforms: list[str], min_left: float, sort: str = "views") -> list[dict]:
    """Easiest to earn from first. Pools and prizes have no fixed pay per view, so they come last."""
    def key(campaign: dict) -> tuple:
        best = best_rate(campaign, platforms)
        if not best:
            return (1, 0, 0, 0, campaign["title"])
        left = -(campaign["left"] or 0)
        orders = {"views": (best["min_views"], left, -best["rate"]), "rate": (-best["rate"], best["min_views"], left),
                  "budget": (left, best["min_views"], -best["rate"])}
        return (0, *orders[sort], campaign["title"])
    return sorted((c for c in campaigns if usable(c, platforms, min_left)), key=key)
