"""Write data/night_shift.json: what the city's agents shipped overnight.

Usage: python3 scripts/night_shift.py [--since YYYY-MM-DD] [--today YYYY-MM-DD]

Behind the hero card and the "Night shift" section of the home page
(layouts/index.html).

A night runs from 22:00 to 08:00 in Justin's time zone (UTC+7) and is named
by the morning it ends on. Two things are counted for each night:

  merged  pull requests by the agents' GitHub user (superlzyguy) that were
          merged in that window, in public repositories only. Read live from
          GitHub's search API through the `gh` CLI. Every count comes with a
          link to the same pull requests on github.com.
  videos  video drafts the video lanes left that night, from
          data/night_videos.json. The city writes that file from the
          entry files the lanes push.

The city's night-shift order runs this every morning after 08:00 and pushes
both data files to master, which publishes the site.

Only the Python standard library and `gh` are needed.
"""
import argparse
import json
import subprocess
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "night_shift.json"
VIDEOS = ROOT / "data" / "night_videos.json"

AUTHOR = "superlzyguy"
LOCAL = timezone(timedelta(hours=7))
NIGHT_START = time(22, 0)
NIGHT_END = time(8, 0)
DEFAULT_SINCE = date(2026, 12, 1)
SEARCH_SPAN = timedelta(days=30)  # one GitHub search returns 1000 results at most


class Merge(NamedTuple):
    repo: str  # owner/name
    number: int
    merged_at: datetime  # UTC


class Window(NamedTuple):
    morning: date
    start: datetime  # UTC, inclusive
    end: datetime  # UTC, exclusive


def window_for(morning: date) -> Window:
    """The night that ends on `morning`: 22:00 the evening before to 08:00."""
    start = datetime.combine(morning - timedelta(days=1), NIGHT_START, LOCAL)
    end = datetime.combine(morning, NIGHT_END, LOCAL)
    return Window(morning, start.astimezone(timezone.utc), end.astimezone(timezone.utc))


def morning_of(moment: datetime) -> date | None:
    """The morning a moment's night ends on, or None for a moment in the day."""
    local = moment.astimezone(LOCAL)
    if local.time() >= NIGHT_START:
        return local.date() + timedelta(days=1)
    if local.time() < NIGHT_END:
        return local.date()
    return None


def parse_merge(line: str) -> Merge:
    repo, number, merged_at = line.split("\t")
    return Merge(repo, int(number), datetime.fromisoformat(merged_at.replace("Z", "+00:00")))


def search_spans(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """`start` to `end` in pieces of at most SEARCH_SPAN, each start inclusive and end exclusive."""
    spans = []
    while start < end:
        stop = min(start + SEARCH_SPAN, end)
        spans.append((start, stop))
        start = stop
    return spans


def search_merges(start: datetime, end: datetime) -> list[Merge]:
    query = f"author:{AUTHOR} type:pr is:merged is:public merged:{github_range(start, end)}"
    jq = '.items[] | [(.repository_url | sub("https://api.github.com/repos/"; "")), .number, .pull_request.merged_at] | @tsv'
    command = ["gh", "api", "-X", "GET", "search/issues", "--paginate", "-f", f"q={query}", "-f", "per_page=100", "--jq", jq]
    lines = subprocess.run(command, check=True, capture_output=True, text=True).stdout.splitlines()
    return [parse_merge(line) for line in lines if line]


def fetch_merges(since: date, today: date) -> list[Merge]:
    """Every public pull request by the agents merged from the night into `since` to the night into `today`."""
    spans = search_spans(window_for(since).start, window_for(today).end)
    return [merge for start, end in spans for merge in search_merges(start, end)]


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def github_range(start: datetime, end: datetime) -> str:
    """`start` up to but not including `end`: GitHub's own range is inclusive at both ends."""
    return f"{stamp(start)}..{stamp(end - timedelta(seconds=1))}"


def github_url(repo: str, window: Window) -> str:
    """The same pull requests on github.com."""
    query = f"is:pr author:{AUTHOR} is:merged merged:{github_range(window.start, window.end)}"
    return f"https://github.com/{repo}/pulls?q={quote_plus(query)}"


def repo_rows(merges: list[Merge], window: Window) -> list[dict[str, object]]:
    counts = Counter(merge.repo for merge in merges)
    return [
        {"name": repo.split("/")[1], "full_name": repo, "merged": count, "url": github_url(repo, window)}
        for repo, count in counts.most_common()
    ]


def night_row(morning: date, merges: list[Merge], videos: int) -> dict[str, object]:
    window = window_for(morning)
    return {
        "morning": morning.isoformat(),
        "merged": len(merges),
        "videos": videos,
        "repos": repo_rows(merges, window),
    }


def mornings(since: date, today: date) -> list[date]:
    return [since + timedelta(days=offset) for offset in range((today - since).days + 1)]


def group_by_morning(merges: list[Merge]) -> dict[date, list[Merge]]:
    grouped: dict[date, list[Merge]] = {}
    for merge in merges:
        morning = morning_of(merge.merged_at)
        if morning is not None:
            grouped.setdefault(morning, []).append(merge)
    return grouped


def read_videos(path: Path) -> dict[date, int]:
    if not path.exists():
        return {}
    nights: dict[str, int] = json.loads(path.read_text())["nights"]
    return {date.fromisoformat(morning): count for morning, count in nights.items()}


def pick(rows: list[dict[str, object]], key: str) -> dict[str, object] | None:
    """The row with the most of `key`; the later night wins a tie."""
    worked = [row for row in rows if row[key]]
    return max(worked, key=lambda row: (row[key], row["morning"])) if worked else None


def latest(rows: list[dict[str, object]]) -> dict[str, object] | None:
    worked = [row for row in rows if row["merged"] or row["videos"]]
    return worked[-1] if worked else None


def build(merges: list[Merge], videos: dict[date, int], since: date, today: date) -> dict[str, object]:
    grouped = group_by_morning(merges)
    rows = [night_row(morning, grouped.get(morning, []), videos.get(morning, 0)) for morning in mornings(since, today)]
    return {
        "as_of": today.isoformat(),
        "since": since.isoformat(),
        "author": AUTHOR,
        "window": {"start": NIGHT_START.strftime("%H:%M"), "end": NIGHT_END.strftime("%H:%M")},
        "merged": sum(int(row["merged"]) for row in rows),
        "videos": sum(int(row["videos"]) for row in rows),
        "video_nights": sum(1 for row in rows if row["videos"]),
        "max_merged": max((int(row["merged"]) for row in rows), default=0),
        "latest": latest(rows),
        "busiest": pick(rows, "merged"),
        "nights": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=date.fromisoformat, default=DEFAULT_SINCE, help="first morning to list")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(LOCAL).date(), help="last morning to list")
    args = parser.parse_args()
    report = build(fetch_merges(args.since, args.today), read_videos(VIDEOS), args.since, args.today)
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{OUT.relative_to(ROOT)}: {report['merged']} merged and {report['videos']} videos over {len(report['nights'])} nights")


if __name__ == "__main__":
    main()
