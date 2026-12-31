import pytest

from channelcrew_campaigns import store
from channelcrew_core.config import load_config, resolve
from channelcrew_core.db import DB

A, B, C = (f"{n}0000000-0000-4000-8000-000000000000" for n in "abc")


def tags(*lines):
    return "".join(f"<div>{line}</div>" for line in lines)


def rate(platform, pay, low, high="$100.00"):
    return [platform, "Per 1K views", *pay.split("|"), "Min payout", low, "Max payout", high]


def campaign_page(title="Example Game Clipping", status="Accepting clips", rates=None, budget=("$", "285", "/", "$1,000"),
                  about="Clip the best moments.", extra=()):
    rates = rate("TikTok", "$3.00", "$3.00") + rate("YouTube", "$2.00", "$1.00") if rates is None else rates
    return ("<html><script>var x = '$9 / $9';</script><nav>All campaigns</nav>"
            f"<h1>{title}</h1>" + tags(about, "Show more", status, "Launched 3 weeks ago", "Gaming", "1.2K", "CPM", *rates,
                                       *(("Budget", *budget) if budget else ()), *extra, "Join to unlock 2 rules and 3 files",
                                       "Similar live campaigns", *rate("Instagram", "$99.00", "$1.00"), "Budget", "$1 / $9K")
            + "</html>")


def card(cid, title, *lines):
    return f'<a aria-label="Preview {title}" href="/c/campaigns/{cid}">{tags("Example Brand", *lines)}</a>'


@pytest.fixture
def db(tmp_path):
    cfg = load_config(tmp_path)
    with DB(resolve(cfg, cfg["paths"]["db"])) as database:
        store.setup(database)
        yield database
