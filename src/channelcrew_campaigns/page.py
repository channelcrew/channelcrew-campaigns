"""Turn public Content Rewards pages into plain data. Page text is only ever read, never run."""

from __future__ import annotations

import math
import re
from html.parser import HTMLParser

PLATFORMS = ("tiktok", "instagram", "youtube", "x", "facebook")
_ID = re.compile(r"/c/campaigns/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", re.I)
_MONEY = r"\$\s*([\d,]+(?:\.\d+)?(?:\s?[KkMm](?![A-Za-z]))?)"     # "$3 Min payout" is not $3M
_SPENT = re.compile(_MONEY + r"\s*/\s*" + _MONEY)
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_COUNTRIES = re.compile(r"[A-Z]{2}(?:, [A-Z]{2})*")
_HIDDEN_TAGS = {"script", "style", "svg", "template", "noscript"}
_NOTES = (("may need a dedicated account", r"dedicated account|accounts? required"),
          ("mentions a link in bio", r"links? in (?:your |the )?bio"),
          ("mentions Discord or Whop", r"\bdiscord\b|\bwhop\b(?!\w*[=&])"),
          ("mentions AI: check whether AI content is allowed", r"\bAI\b"))


class PageChanged(RuntimeError):
    """The page no longer looks the way we expect."""


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.heading = ""
        self.links: list[dict] = []
        self._hidden = 0
        self._in_heading = False
        self._link: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN_TAGS:
            self._hidden += 1
        elif tag == "h1":
            self._in_heading = True
        elif tag == "a":
            found = dict(attrs)
            self._link = {"href": found.get("href") or "", "label": found.get("aria-label") or "", "lines": []}
            self.links.append(self._link)

    def handle_endtag(self, tag):
        if tag in _HIDDEN_TAGS:
            self._hidden = max(0, self._hidden - 1)
        elif tag == "h1":
            self._in_heading = False
        elif tag == "a":
            self._link = None

    def handle_data(self, data):
        text = " ".join(_INVISIBLE.sub("", data).split())
        if self._hidden or not text:
            return
        self.lines.append(text)
        if self._in_heading:
            self.heading = f"{self.heading} {text}".strip()
        if self._link is not None:
            self._link["lines"].append(text)


def _read(html: str) -> _Reader:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    return reader


def money(text: str) -> float:
    text = text.replace(",", "").replace("$", "").strip().lower()
    scale = {"k": 1_000, "m": 1_000_000}.get(text[-1:], 1)
    return float(text.rstrip("km").strip()) * scale


def campaign_id(text: str) -> str:
    """Accepts a campaign link or a bare id."""
    match = _ID.search(text) or _ID.fullmatch(f"/c/campaigns/{text.strip()}")
    if not match:
        raise ValueError("that is not a Content Rewards campaign link")
    return match.group(1).lower()


def parse_discover(html: str) -> list[dict]:
    """Campaign cards in page order: id, title, all card text, budget left (None if not shown)."""
    cards: dict[str, dict] = {}
    for link in _read(html).links:
        match = _ID.search(link["href"])
        if not match:
            continue
        card = cards.setdefault(match.group(1).lower(), {"title": "", "text": ""})
        card["title"] = card["title"] or re.sub(r"^(Preview|View)\s+", "", link["label"])
        card["text"] += " ".join([link["label"], *link["lines"]]) + " "
    if not cards:
        raise PageChanged("no campaigns found on the Discover page: its layout has probably changed")
    out = []
    for cid, card in cards.items():
        spent = _SPENT.search(card["text"])
        left = max(0.0, money(spent.group(2)) - money(spent.group(1))) if spent else None
        out.append({"id": cid, "title": card["title"] or card["text"].strip()[:80], "text": card["text"], "left": left})
    return out


def _rates(lines: list[str]) -> dict[str, dict]:
    rates = {}
    for n, line in enumerate(lines[:-1]):
        if line.lower() not in PLATFORMS or lines[n + 1] != "Per 1K views":
            continue
        block = " ".join(lines[n + 2:n + 9])
        match = re.match(rf"(Up to )?{_MONEY} Min payout {_MONEY}(?: Max payout {_MONEY})?", block)
        if match:
            rate, low = money(match.group(2)), money(match.group(3))
            rates[line.lower()] = {
                "rate": rate, "varies": bool(match.group(1)), "min_payout": low,
                "max_payout": money(match.group(4)) if match.group(4) else None,
                "min_views": math.ceil(round(low / rate * 1000, 6)) if rate else None}
    return rates


def parse_campaign(html: str) -> dict:
    page = _read(html)
    lines = page.lines
    if "Similar live campaigns" in lines:       # other campaigns' numbers start here
        lines = lines[:lines.index("Similar live campaigns")]
    launched = next((n for n, line in enumerate(lines) if line.startswith("Launched ")), None)
    if launched is None or launched == 0 or not page.heading:
        raise PageChanged("the campaign page layout has probably changed")
    after = lines[launched + 1:launched + 4]
    text = "\n".join(lines)
    summary = next((line for line in lines if "Status:" in line), "")
    rates = _rates(lines)
    named = re.search(r"Platforms: ([^.]+)\.", summary)
    platforms = [p.strip().lower() for p in named.group(1).split(",")] if named else list(rates)

    used = total = left = None
    if "Budget" in lines:
        start = lines.index("Budget")
        spent = _SPENT.search(" ".join(lines[start + 1:start + 8]))
        if spent:
            used, total = money(spent.group(1)), money(spent.group(2))
            left = max(0.0, total - used)
    top = next((n for n in range(launched - 1, -1, -1) if lines[n] == page.heading), None)
    description = "\n".join(line for line in lines[top + 1:launched - 1] if line != "Show more") \
        if top is not None else ""
    countries = sorted({code for n, line in enumerate(lines) if _COUNTRIES.fullmatch(line)
                        and "Pay by country" in lines[:n] for code in line.split(", ")})
    only = countries if re.search(r"Other countries\nNot paid", text) else []
    clippers = next((int(money(x)) for x in after if re.fullmatch(r"[\d,.]+[KkMm]?", x)), None)
    status = lines[launched - 1]
    return {
        "title": page.heading, "status": status, "open": status.lower() == "accepting clips",
        "category": after[0] if after and not re.match(r"[\d$]", after[0]) else "",
        "kind": "per view" if rates else "pool or prize", "platforms": platforms, "rates": rates,
        "used": used, "total": total, "left": left, "clippers": clippers, "only_countries": only,
        "locked": next((x.removeprefix("Join to unlock ") for x in lines if x.startswith("Join to unlock ")), ""),
        "description": description[:2000],
        "notes": [note for note, rx in _NOTES if re.search(rx, f"{page.heading}\n{description}",
                                                            0 if "AI" in rx else re.I)],
    }
