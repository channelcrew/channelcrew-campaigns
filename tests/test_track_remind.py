import pytest
from conftest import A, B, campaign_page, card

from channelcrew_campaigns import cli, store
from channelcrew_campaigns.reminder import countdown

T = 1_800_000_000
DAY = 86400
POST = "https://youtu.be/abcdefghijk"


def test_burn_needs_readings_far_enough_apart(db):
    store.save(db, A, {"used": 100, "total": 1000}, T)
    store.save(db, A, {"used": 110, "total": 1000}, T + 3600)
    assert store.burn_per_day(db, A, T + 3600) is None
    store.save(db, A, {"used": 300, "total": 1000}, T + 2 * DAY)
    assert store.burn_per_day(db, A, T + 2 * DAY) == pytest.approx(100)


@pytest.mark.parametrize("url", ["https://www.youtube.com/shorts/abcdefghijk?feature=share", "https://youtu.be/abcdefghijk/",
                                 "https://m.youtube.com/watch?v=abcdefghijk&t=3"])
def test_one_post_has_one_key(url):
    assert store.post_key(url) == POST


def test_post_links():
    assert store.post_key("https://www.instagram.com/reel/Ab_c/?igsh=1") == "https://instagram.com/reel/Ab_c"
    for bad in ("http://youtu.be/abcdefghijk", "https://eviltiktok.com/x", "https://tiktok.com/", "hello"):
        with pytest.raises(ValueError):
            store.post_key(bad)


def test_a_post_goes_to_one_campaign_only(db):
    store.add_submission(db, POST, A, T)
    assert store.add_submission(db, POST + "?si=1", A, T + 500)["posted_at"] == T      # the clock is not reset
    with pytest.raises(ValueError, match="one campaign only"):
        store.add_submission(db, POST, B, T)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def run(db, clock, sleep=None):
    alerts = []
    status = countdown(db, POST, "https://example.com", lambda text: None,
                       lambda title, body, urgent: alerts.append(title), clock, sleep or clock.sleep)
    return status, alerts


def test_countdown_to_missed(db):
    store.add_submission(db, POST, A, T)
    status, alerts = run(db, Clock(T))
    assert status == "missed"
    assert alerts == [f"{n} min left to submit" for n in (30, 10, 5, 2)] + ["Submit window closed"]


def test_late_start_and_result_from_another_window(db):
    store.add_submission(db, POST, A, T)
    clock = Clock(T + 24 * 60)

    def sleep(seconds):
        clock.sleep(seconds)
        if clock.now >= T + 26 * 60:
            store.set_result(db, POST, "submitted")
    status, alerts = run(db, clock, sleep)
    assert status == "submitted" and alerts == ["6 min left to submit", "5 min left to submit"]


def test_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHANNELCREW_HOME", str(tmp_path))
    monkeypatch.setattr(cli.Site, "campaign", lambda self, cid: campaign_page())
    assert cli.main(["show", A]) == 0
    assert "Hidden until you join: 2 rules and 3 files" in capsys.readouterr().out
    assert cli.main(["follow", A]) == 0 and cli.main(["track"]) == 0
    assert "$715 of $1,000 left" in capsys.readouterr().out
    assert cli.main(["result", POST, "submitted"]) == 1
    assert "not saved yet" in capsys.readouterr().err
    monkeypatch.setattr(cli, "countdown", lambda db, post, where: "waiting")
    assert cli.main(["remind", POST, "--campaign", A]) == 0
    assert cli.main(["result", POST, "approved"]) == 0 and cli.main(["posts"]) == 0
    assert "approved" in capsys.readouterr().out


def test_scan_shows_every_platform_the_user_has(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHANNELCREW_HOME", str(tmp_path))
    monkeypatch.setattr(cli.Site, "discover", lambda self: card(A, "Game", "$0 / $5K"))
    monkeypatch.setattr(cli.Site, "campaign", lambda self, cid: campaign_page())
    assert cli.main(["scan", "--platform", "youtube", "--platform", "instagram"]) == 0
    out = capsys.readouterr().out
    assert "youtube: $2.00 per 1K, pays from 500 views" in out and "instagram: not paid" in out
    assert "tiktok:" not in out
