"""The `channelcrew-campaigns` command."""

from __future__ import annotations

import argparse
import sys
import time

from channelcrew_core.config import load_config, resolve
from channelcrew_core.db import DB
from channelcrew_core.locks import lock

from . import __version__, store
from .finder import DEFAULTS, rank, refresh, scan
from .page import PLATFORMS, campaign_id
from .reminder import WINDOW, countdown
from .site import SITE, Site, SiteError, link


def _usd(value: float | None) -> str:
    return "not shown" if value is None else f"${value:,.0f}"


def _pay(c: dict, platforms: list[str]) -> str:
    """One line for every platform the user posts to, including the ones that pay nothing."""
    if not c["rates"]:
        return f"   {c['kind']}, on {', '.join(p for p in platforms if p in c['platforms'])}"
    lines = []
    for platform in platforms:
        r = c["rates"].get(platform)
        if not r or r["min_views"] is None:
            lines.append(f"   {platform}: not paid")
        else:
            lines.append(f"   {platform}: {'up to ' if r['varies'] else ''}${r['rate']:.2f} per 1K, pays from "
                         f"{'at least ' if r['varies'] else ''}{r['min_views']:,} views")
    return "\n".join(lines)


def _scan(args, cfg, db) -> None:
    settings = cfg["campaigns"]
    platforms = args.platform or settings["platforms"]

    def progress(done, total):
        print(f"\rReading campaign {done} of {total}...", end="", file=sys.stderr, flush=True)
    result = scan(db, Site(), args.search, None if args.all else settings["pages_per_scan"], progress)
    print(file=sys.stderr)
    found = result["campaigns"]
    if args.category:
        found = [c for c in found if args.category.lower() in c["category"].lower()]
    ranked = rank(found, platforms, settings["min_budget_left"], args.sort)
    print(f"{result['listed']} campaigns on the Discover page, {result['matching']} match, {result['read']} read, "
          f"{len(ranked)} open for {', '.join(platforms)}.")
    if result["unread"]:
        print(f"{result['unread']} could not be read. {result['stopped']}")
    if not ranked:
        print("No paying campaign fits right now. Try other words, --all, or another day.")
    for n, c in enumerate(ranked[:args.limit], 1):
        print(f"\n{n}. {c['title']}  [{c['category']}]\n{_pay(c, platforms)}\n   Budget left: {_usd(c['left'])}"
              f"  |  Clippers: {'not shown' if c['clippers'] is None else c['clippers']}")
        if c["only_countries"]:
            print(f"   Only pays for: {', '.join(c['only_countries'])}")
        print(f"   {link(c['id'])}")
    if len(ranked) > args.limit:
        print(f"\n{len(ranked) - args.limit} more: use --limit {len(ranked)}")


def _show(args, cfg, db) -> None:
    c = refresh(db, Site(), campaign_id(args.campaign))
    print(f"{c['title']}\n{link(c['id'])}\n\nStatus: {c['status']}  |  {c['category']}  |  {c['kind']}\n"
          f"Budget left: {_usd(c['left'])} of {_usd(c['total'])}\nPlatforms: {', '.join(c['platforms'])}")
    for platform, r in c["rates"].items():
        if r["min_views"] is None:
            print(f"  {platform}: not paid")
            continue
        cap = f", at most ${r['max_payout']:,.0f} per clip" if r["max_payout"] else ""
        print(f"  {platform}: {'up to ' if r['varies'] else ''}${r['rate']:.2f} per 1K views, pays from "
              f"{'at least ' if r['varies'] else ''}{r['min_views']:,} views{cap}")
    if c["only_countries"]:
        print(f"Only pays for: {', '.join(c['only_countries'])}")
    print(f"\n{c['description']}")
    for note in c["notes"]:
        print(f"! {note}")
    if c["locked"]:
        print(f"! Hidden until you join: {c['locked']}. Read them on the site before you make a clip.")


def _follow(args, cfg, db) -> None:
    c = refresh(db, Site(), campaign_id(args.campaign))
    store.follow(db, c["id"])
    print(f"Following {c['title']}. Run `channelcrew-campaigns track` to see its budget.")


def _unfollow(args, cfg, db) -> None:
    store.follow(db, campaign_id(args.campaign), False)
    print("Not following it any more.")


def _track(args, cfg, db) -> None:
    ids = store.followed(db)
    if not ids:
        print("You are not following any campaign: channelcrew-campaigns follow LINK")
        return
    site, any_open = Site(), False
    for cid in ids:
        try:
            c, old = refresh(db, site, cid), ""
        except SiteError as exc:
            c, old = store.load(db, cid), f"  (old numbers: {exc})"
        any_open = any_open or c["open"]
        burn = store.burn_per_day(db, cid)
        if c["left"] is None:
            speed = "budget not shown"
        elif burn is None:
            speed = "speed: not enough readings yet, run again in 6 hours or more"
        elif burn == 0:
            speed = "not spending right now"
        else:
            speed = f"${burn:,.0f} a day, about {c['left'] / burn:.0f} days left"
        print(f"{c['title']}{old}\n  {c['status']}  |  {_usd(c['left'])} of {_usd(c['total'])} left  |  {speed}")
    if not any_open:
        print("\nNone of these campaigns is open: new clips for them will not earn right now.")


def _remind(args, cfg, db) -> None:
    if args.posted_ago < 0:
        raise ValueError("--posted-ago is the number of minutes since you posted")
    cid = campaign_id(args.campaign) if args.campaign else ""
    row = store.add_submission(db, args.post, cid, time.time() - args.posted_ago * 60)
    if row["status"] != "waiting":
        print(f"This post is already marked '{row['status']}'.")
        return
    cid = row["campaign_id"]
    if cid:
        try:
            c = refresh(db, Site(), cid)
            if not c["open"]:
                print(f"Warning: {c['title']} says '{c['status']}', so it may not take your post.")
        except (SiteError, RuntimeError) as exc:
            print(f"Could not check the campaign ({exc}). The timer works anyway.")
    print(f"After you submit, run in another window: channelcrew-campaigns result {row['post']} submitted\n"
          f"Ctrl+C stops the reminder; the {WINDOW // 60}-minute limit keeps running.")
    print(f"Result: {countdown(db, row['post'], link(cid) if cid else SITE)}")


def _result(args, cfg, db) -> None:
    store.set_result(db, args.post, args.status)
    print(f"Saved: {args.status}.")


def _posts(args, cfg, db) -> None:
    rows = db.q("SELECT * FROM submissions ORDER BY posted_at DESC LIMIT 50")
    if not rows:
        print("No posts saved yet.")
    for row in rows:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row["posted_at"]))
        c = store.load(db, row["campaign_id"]) if row["campaign_id"] else None
        print(f"{when}  {row['status']:<9}  {row['post']}  {c['title'] if c else ''}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="channelcrew-campaigns", description=(
        "Find and track Content Rewards campaigns. Reads public pages only: it never signs in, joins or submits."))
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(required=True, metavar="command")

    def command(name, func, text, *names):
        item = sub.add_parser(name, help=text, description=text)
        item.set_defaults(func=func)
        for arg in names:
            item.add_argument(arg)
        return item

    item = command("scan", _scan, "find and rank open campaigns")
    item.add_argument("--search", default="", help="words that must be on the campaign card")
    item.add_argument("--category", default="", help="for example Gaming, Podcasts, Entertainment")
    item.add_argument("--platform", action="append", choices=PLATFORMS, help="can be used more than once")
    item.add_argument("--sort", choices=("views", "rate", "budget"), default="views",
                      help="views = pays from the fewest views (default)")
    item.add_argument("--limit", type=int, default=10, help="how many to show")
    item.add_argument("--all", action="store_true", help="read every matching campaign (takes a few minutes)")
    command("show", _show, "show one campaign's pay and public rules", "campaign")
    command("follow", _follow, "watch a campaign's budget", "campaign")
    command("unfollow", _unfollow, "stop watching a campaign", "campaign")
    command("track", _track, "check the campaigns you follow")
    item = command("remind", _remind, "count down the 30 minutes to submit a post", "post")
    item.add_argument("--campaign", default="", help="campaign link")
    item.add_argument("--posted-ago", type=float, default=0, metavar="MINUTES", help="if you did not post just now")
    item = command("result", _result, "save what happened to a post", "post")
    item.add_argument("status", choices=store.RESULTS)
    command("posts", _posts, "list your saved posts")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    try:
        cfg = load_config(defaults=DEFAULTS)
        with DB(resolve(cfg, cfg["paths"]["db"])) as db:
            store.setup(db)
            if args.func in (_scan, _track):
                with lock(cfg, "campaigns"):
                    args.func(args, cfg, db)
            else:
                args.func(args, cfg, db)
        return 0
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
