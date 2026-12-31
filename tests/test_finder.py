import pytest
import requests
from conftest import A, B, C, campaign_page, card, rate

from channelcrew_campaigns import site as site_module
from channelcrew_campaigns.finder import rank, scan
from channelcrew_campaigns.page import PageChanged, parse_campaign
from channelcrew_campaigns.site import Refused, Site, SiteError


class FakeSite:
    def __init__(self, pages):
        self.pages, self.read = pages, []

    def discover(self):
        return "".join(card(cid, f"Game {cid[0]}", "$0", "/", f"${n}K") for n, cid in enumerate(self.pages, 1))

    def campaign(self, cid):
        self.read.append(cid)
        if isinstance(self.pages[cid], Exception):
            raise self.pages[cid]
        return self.pages[cid]


def test_scan_reads_biggest_budgets_first_and_reuses_fresh_pages(db):
    site = FakeSite({A: campaign_page(), B: campaign_page(), C: campaign_page()})
    result = scan(db, site, pages=2)
    assert site.read == [C, B] and (result["listed"], result["read"]) == (3, 2)
    scan(db, site, pages=None)
    assert site.read == [C, B, A]
    assert scan(db, site, search="game a")["matching"] == 1


def test_scan_problems_are_reported(db):
    result = scan(db, FakeSite({A: campaign_page(), B: SiteError("gone"), C: campaign_page()}))
    assert (result["read"], result["unread"]) == (2, 1)


def test_scan_stops_when_the_site_refuses(db):
    site = FakeSite({A: campaign_page(), B: campaign_page(), C: Refused("slow down")})
    result = scan(db, site)
    assert site.read == [C] and result["unread"] == 3 and "slow down" in result["stopped"]


def test_new_layout_is_an_error_not_an_empty_list(db):
    with pytest.raises(PageChanged):
        scan(db, FakeSite({A: "<html>new</html>", B: "<html>new</html>"}))


def test_ranking():
    def make(title, **kw):
        return parse_campaign(campaign_page(title, **kw))
    easy = make("easy", rates=rate("YouTube", "$1.00", "$0.50"))
    rich = make("rich", rates=rate("YouTube", "$5.00", "$10.00"), budget=("$0 / $90K",))
    pool = make("pool", rates=[], budget=None, extra=("Platforms: YouTube. Status: Accepting clips.",))
    skipped = [make("paused", status="Paused"), make("poor", budget=("$900 / $1K",)),
               make("elsewhere", rates=rate("X", "$9.00", "$1.00"))]

    def order(sort):
        return [c["title"] for c in rank([pool, rich, easy, *skipped], ["youtube"], 300, sort)]
    assert order("views") == ["easy", "rich", "pool"]
    assert order("rate") == order("budget") == ["rich", "easy", "pool"]


@pytest.mark.parametrize("status, error", [(429, Refused), (403, Refused), (404, SiteError), (302, SiteError), (500, SiteError)])
def test_site_answers(monkeypatch, status, error):
    seen = []

    class Reply:
        status_code, text = status, ""

    def get(url, **kwargs):
        seen.append((url, kwargs["allow_redirects"]))
        return Reply()
    monkeypatch.setattr(site_module.requests, "get", get)
    with pytest.raises(error):
        Site().campaign(A)
    assert seen == [(f"https://contentrewards.com/c/campaigns/{A}", False)]


def test_site_pauses_and_hides_connection_details(monkeypatch):
    naps = []

    def down(url, **kwargs):
        raise requests.ConnectionError("long technical text")
    monkeypatch.setattr(site_module.requests, "get", down)
    monkeypatch.setattr(site_module.time, "sleep", naps.append)
    site = Site()
    for _ in range(2):
        with pytest.raises(SiteError, match=r"\(ConnectionError\)$"):
            site.discover()
    assert len(naps) == 1 and 1.5 < naps[0] <= site_module.PAUSE
