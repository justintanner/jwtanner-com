"""Checks for night_shift.py. Run: python3 scripts/test_night_shift.py

The last check calls GitHub for one finished night and compares the count
with GitHub's own count for the link the page shows, so it needs `gh` signed in.
"""
import json
import subprocess
from datetime import date, datetime, timezone
from urllib.parse import unquote_plus

from night_shift import AUTHOR, Merge, build, fetch_merges, github_url, group_by_morning, morning_of, search_spans, stamp, window_for


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_morning_of_edges() -> None:
    assert morning_of(utc("2026-12-17T14:59:59")) is None  # 21:59 local, still the day
    assert morning_of(utc("2026-12-17T15:00:00")) == date(2026, 12, 18)  # 22:00 local
    assert morning_of(utc("2026-12-17T17:00:00")) == date(2026, 12, 18)  # midnight local
    assert morning_of(utc("2026-12-18T00:59:59")) == date(2026, 12, 18)  # 07:59 local
    assert morning_of(utc("2026-12-18T01:00:00")) is None  # 08:00 local, the day has begun


def test_window_matches_morning_of() -> None:
    window = window_for(date(2026, 12, 18))
    assert stamp(window.start) == "2026-12-17T15:00:00Z"
    assert stamp(window.end) == "2026-12-18T01:00:00Z"
    assert morning_of(window.start) == window.morning
    assert morning_of(window.end) is None


def test_build_counts_and_picks() -> None:
    merges = [
        Merge("o/a", 1, utc("2026-12-17T16:00:00")),
        Merge("o/a", 2, utc("2026-12-17T23:00:00")),
        Merge("o/b", 3, utc("2026-12-18T16:00:00")),
        Merge("o/a", 4, utc("2026-12-18T05:00:00")),  # midday local: not a night
    ]
    report = build(merges, {date(2026, 12, 20): 4}, date(2026, 12, 18), date(2026, 12, 21))
    assert [night["merged"] for night in report["nights"]] == [2, 1, 0, 0]
    assert report["merged"] == 3 and report["videos"] == 4 and report["video_nights"] == 1
    assert report["busiest"]["morning"] == "2026-12-18"
    assert report["latest"]["morning"] == "2026-12-20"  # a night with only videos still counts
    assert report["nights"][0]["repos"][0]["name"] == "a"


def test_search_spans_cover_the_range_once() -> None:
    start, end = window_for(date(2026, 12, 1)).start, window_for(date(2027, 2, 14)).end
    spans = search_spans(start, end)
    assert len(spans) == 3
    assert spans[0][0] == start and spans[-1][1] == end
    assert all(before[1] == after[0] for before, after in zip(spans, spans[1:]))


def test_live_night_matches_its_link() -> None:
    morning = date(2026, 12, 18)
    window = window_for(morning)
    night = group_by_morning(fetch_merges(morning, morning)).get(morning, [])
    assert night, "the night into 18 Dec 2026 had merges"
    repo = night[0].repo
    ours = sum(1 for merge in night if merge.repo == repo)
    # Ask GitHub with the query the page's own link carries.
    link_query = unquote_plus(github_url(repo, window).split("?q=")[1])
    assert AUTHOR in link_query
    result = subprocess.run(
        ["gh", "api", "-X", "GET", "search/issues", "-f", f"q=repo:{repo} {link_query}", "-f", "per_page=1"],
        check=True, capture_output=True, text=True,
    )
    theirs: int = json.loads(result.stdout)["total_count"]
    assert theirs == ours, (theirs, ours)


if __name__ == "__main__":
    for check in (test_morning_of_edges, test_window_matches_morning_of, test_build_counts_and_picks, test_search_spans_cover_the_range_once, test_live_night_matches_its_link):
        check()
        print("ok", check.__name__)
