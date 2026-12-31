"""Reads public contentrewards.com pages: no sign-in, one page at a time, with a pause in between."""

from __future__ import annotations

import time

import requests

from .page import campaign_id

SITE = "https://contentrewards.com"
PAUSE = 2.0


class SiteError(RuntimeError):
    pass


class Refused(SiteError):
    """The site asked us to stop or slow down."""


def link(cid: str) -> str:
    return f"{SITE}/c/campaigns/{cid}"


class Site:
    def __init__(self):
        self._last = 0.0

    def _get(self, url: str) -> str:
        wait = self._last + PAUSE - time.monotonic()
        if self._last and wait > 0:
            time.sleep(wait)
        try:
            # no redirects: only the two public addresses below are ever opened
            reply = requests.get(url, timeout=30, allow_redirects=False,
                                 headers={"User-Agent": "campaign-reader/0.1", "Accept-Language": "en-US,en"})
        except requests.RequestException as exc:
            raise SiteError(f"could not reach Content Rewards ({type(exc).__name__})") from exc
        finally:
            self._last = time.monotonic()
        if reply.status_code in (403, 429):
            raise Refused("Content Rewards asked us to slow down. Try again in a few hours")
        if reply.status_code == 404:
            raise SiteError("that campaign does not exist any more")
        if reply.status_code != 200:
            raise SiteError(f"Content Rewards answered with HTTP {reply.status_code}")
        reply.encoding = "utf-8"
        return reply.text

    def discover(self) -> str:
        return self._get(f"{SITE}/c/discover")

    def campaign(self, cid: str) -> str:
        return self._get(link(campaign_id(cid)))
