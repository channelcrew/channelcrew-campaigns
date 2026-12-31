import pytest
from conftest import A, B, campaign_page, card, rate

from channelcrew_campaigns.page import PageChanged, campaign_id, money, parse_campaign, parse_discover


def test_normal_campaign():
    c = parse_campaign(campaign_page())
    assert (c["title"], c["status"], c["open"], c["category"], c["clippers"]) == (
        "Example Game Clipping", "Accepting clips", True, "Gaming", 1200)
    assert (c["used"], c["total"], c["left"]) == (285, 1000, 715)
    assert set(c["rates"]) == {"tiktok", "youtube"}          # not the one under "Similar live campaigns"
    assert c["rates"]["youtube"] == {"rate": 2.0, "varies": False, "min_payout": 1.0, "max_payout": 100.0, "min_views": 500}
    assert c["rates"]["tiktok"]["min_views"] == 1000
    assert c["description"] == "Clip the best moments."
    assert c["locked"] == "2 rules and 3 files"


def test_country_rates():
    extra = ("Pay by country", "TikTok", "US, CA", "United States, Canada", "$2.40/1K", "Other countries", "Not paid")
    c = parse_campaign(campaign_page(rates=rate("TikTok", "Up to|$2.40", "$2.40", "$1,800.00"), extra=extra))
    assert c["rates"]["tiktok"]["varies"] and c["rates"]["tiktok"]["max_payout"] == 1800
    assert c["only_countries"] == ["CA", "US"]


def test_pool_paused_and_notes():
    page = campaign_page(status="Paused", rates=["Only the top 3 get paid"], budget=None,
                         about="Dedicated account required. No AI voices. Join our Discord.",
                         extra=("Brand pays creators. Platforms: TikTok, X. Status: Paused.",))
    c = parse_campaign(page)
    assert not c["open"] and c["kind"] == "pool or prize" and c["left"] is None
    assert c["platforms"] == ["tiktok", "x"]
    assert len(c["notes"]) == 3


def test_discover():
    cards = parse_discover(card(A, "One", "$12.4K", "/", "$46.2K") + card(B, "Pool", "\u2066$8K\u2069 pool")
                           + card(A, "One", "again") + '<a href="/about">About</a>')
    assert [(c["id"], c["title"]) for c in cards] == [(A, "One"), (B, "Pool")]
    assert cards[0]["left"] == pytest.approx(33800) and cards[1]["left"] is None


def test_changed_pages_are_noticed():
    with pytest.raises(PageChanged):
        parse_discover("<html>Hello</html>")
    with pytest.raises(PageChanged):
        parse_campaign("<html><h1>Hi</h1></html>")


def test_small_helpers():
    assert [money(x) for x in ("$1,234.50", "4.7K", "$ 2M")] == [1234.5, 4700, 2_000_000]
    assert campaign_id(f"https://contentrewards.com/c/campaigns/{A}?x=1") == A == campaign_id(A)
    with pytest.raises(ValueError):
        campaign_id("https://contentrewards.com/c/discover")
