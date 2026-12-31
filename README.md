# channelcrew-campaigns

Finds open Content Rewards clipping campaigns, ranks them by how soon they start paying, watches their
budgets, and reminds you to submit a post before the 30 minutes are over.

**Read [WARNINGS.md](WARNINGS.md) first.** Status: early version. It works, but expect rough edges.

Start here: [set it up](docs/setup.md).

It reads the public campaign pages only. It never signs in, joins a campaign or submits a post: you do
that on the site yourself.

| Command | What it does |
|---|---|
| `channelcrew-campaigns scan` | Lists open campaigns, lowest minimum views first |
| `channelcrew-campaigns scan --category gaming --platform youtube --sort rate` | Filters and sorts them |
| `channelcrew-campaigns show LINK` | One campaign's pay, budget and public rules |
| `channelcrew-campaigns follow LINK` | Watches a campaign (`unfollow` stops) |
| `channelcrew-campaigns track` | Budget left, spending per day and days left for campaigns you follow |
| `channelcrew-campaigns remind POST_LINK --campaign LINK` | Counts down the 30 minutes, with desktop alerts |
| `channelcrew-campaigns result POST_LINK submitted` | Saves the result: submitted, missed, approved or rejected |
| `channelcrew-campaigns posts` | Lists your saved posts |

Optional settings in `~/channelcrew/config.yaml`:

```yaml
campaigns:
  platforms: [youtube, instagram, tiktok]   # where you post
  pages_per_scan: 30                        # campaigns read per scan, biggest budget first
  min_budget_left: 300                      # skip campaigns with less than this (USD)
```

Planned, and off by default when built: joining and submitting for you. See also
[LIMITATIONS.md](LIMITATIONS.md).

[Troubleshooting](docs/troubleshooting.md) | [Questions](FAQ.md) | [Security](SECURITY.md) |
[Contributing](CONTRIBUTING.md)

**Keys:** none needed. [Which keys the other projects use](https://github.com/channelcrew/channelcrew-core/blob/main/docs/keys/README.md).

Built on the [shared core](https://github.com/channelcrew/channelcrew-core); add the other projects any time, such as
[channelcrew-clips](https://github.com/channelcrew/channelcrew-clips), which makes the clips. This project is not affiliated with
Content Rewards.

Licence: MIT.
