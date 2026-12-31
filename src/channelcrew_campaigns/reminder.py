"""Counts down the 30 minutes Content Rewards gives you to submit a post."""

from __future__ import annotations

import time

from channelcrew_core.db import DB
from channelcrew_core.notify import notify

from . import store

WINDOW = 30 * 60
ALERTS = (10 * 60, 5 * 60, 2 * 60)


def countdown(db: DB, post: str, where: str, say=print, alert=notify, clock=time.time, sleep=time.sleep) -> str:
    """Remind until the user records a result or time runs out. Returns the final status."""
    todo: list[float] | None = None
    while True:
        row = db.one("SELECT posted_at, status FROM submissions WHERE post=?", (post,))
        if row["status"] != "waiting":
            return row["status"]
        left = row["posted_at"] + WINDOW - clock()
        if left <= 0:
            store.set_result(db, post, "missed")
            say("The 30 minutes are over. If you did submit it, run: channelcrew-campaigns result LINK submitted")
            alert("Submit window closed", post, True)
            return "missed"
        if todo is None or (todo and left <= todo[0]):
            todo = [mark for mark in ALERTS if mark < left]
            text = f"{int((left + 59) // 60)} min left to submit"
            say(f"{text}: {post}\n  Submit here: {where}")
            alert(text, f"{post}\n{where}", left <= ALERTS[0])
        sleep(min(5, left))
