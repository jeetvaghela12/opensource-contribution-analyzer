"""Tests for analyzer.metrics. Run with: python -m unittest discover -s tests -t ."""

import unittest
from datetime import datetime, timezone

from analyzer import metrics

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def pr(number, author="alice", created="2026-11-20T10:00:00Z", state="OPEN", merged=None,
       association="CONTRIBUTOR", responses=(), bot=False, draft=False, from_fork=True):
    """Build a pull request dict with sensible defaults."""
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "created_at": created,
        "merged_at": merged,
        "closed_at": merged,
        "state": state,
        "is_draft": draft,
        "author": author,
        "author_is_bot": bot,
        "association": association,
        "from_fork": from_fork,
        "responses": list(responses),
    }


def reply(login, at, is_bot=False):
    """Build a comment or review."""
    return {"login": login, "is_bot": is_bot, "at": at}


class MedianTest(unittest.TestCase):
    def test_empty_list(self):
        self.assertIsNone(metrics.median([]))

    def test_odd_count(self):
        self.assertEqual(metrics.median([5, 1, 3]), 3)

    def test_even_count(self):
        self.assertEqual(metrics.median([4, 1, 3, 2]), 2.5)


class FirstResponseTest(unittest.TestCase):
    def test_no_responses(self):
        self.assertIsNone(metrics.first_response_at(pr(1)))

    def test_ignores_author_and_bots(self):
        item = pr(1, responses=[
            reply("alice", "2026-11-20T10:05:00Z"),
            reply("github-actions[bot]", "2026-11-20T10:01:00Z", is_bot=True),
        ])
        self.assertIsNone(metrics.first_response_at(item))

    def test_picks_earliest_human_reply(self):
        item = pr(1, responses=[
            reply("carol", "2026-11-21T09:00:00Z"),
            reply("bob", "2026-11-20T14:00:00Z"),
            reply("ci-bot", "2026-11-20T10:01:00Z", is_bot=True),
        ])
        self.assertEqual(metrics.first_response_at(item), metrics.parse_time("2026-11-20T14:00:00Z"))

    def test_ignores_deleted_accounts(self):
        item = pr(1, responses=[reply(None, "2026-11-20T11:00:00Z")])
        self.assertIsNone(metrics.first_response_at(item))


class GroupStatsTest(unittest.TestCase):
    def test_counts_and_medians(self):
        prs = [
            pr(1, state="MERGED", merged="2026-11-21T10:00:00Z",
               responses=[reply("bob", "2026-11-20T12:00:00Z")]),   # 24h to merge, 2h to reply
            pr(2, state="CLOSED", merged=None,
               responses=[reply("bob", "2026-11-20T14:00:00Z")]),   # 4h to reply
            pr(3),                                                   # open, no reply
        ]
        stats = metrics.group_stats(prs, NOW)
        self.assertEqual(stats["opened"], 3)
        self.assertEqual(stats["merged"], 1)
        self.assertEqual(stats["closed_unmerged"], 1)
        self.assertEqual(stats["still_open"], 1)
        self.assertEqual(stats["merge_rate_percent"], 50.0)
        self.assertEqual(stats["with_response"], 2)
        self.assertEqual(stats["median_hours_to_first_response"], 3.0)
        self.assertEqual(stats["median_hours_to_merge"], 24.0)
        self.assertEqual(stats["replied_within_day_percent"], 66.7)

    def test_empty_group(self):
        stats = metrics.group_stats([], NOW)
        self.assertEqual(stats["opened"], 0)
        self.assertIsNone(stats["merge_rate_percent"])
        self.assertIsNone(stats["median_hours_to_first_response"])
        self.assertIsNone(stats["median_hours_to_merge"])


class WaitingTest(unittest.TestCase):
    def test_only_open_community_prs_without_reply_oldest_first(self):
        prs = [
            pr(1, created="2026-11-25T12:00:00Z"),
            pr(2, created="2026-11-10T12:00:00Z"),
            pr(3, created="2026-11-01T12:00:00Z", association="MEMBER"),         # team
            pr(4, created="2026-11-02T12:00:00Z", draft=True),                   # draft
            pr(5, created="2026-11-03T12:00:00Z", responses=[reply("bob", "2026-11-03T13:00:00Z")]),
            pr(6, created="2026-11-04T12:00:00Z", state="CLOSED"),
        ]
        waiting = metrics.waiting_for_response(prs, NOW)
        self.assertEqual([item["number"] for item in waiting], [2, 1])
        self.assertEqual(waiting[0]["age_days"], 20.0)


class TopReviewersTest(unittest.TestCase):
    def test_counts_each_pr_once_and_skips_bots_and_authors(self):
        prs = [
            pr(1, author="alice", responses=[reply("bob", "2026-11-20T11:00:00Z"),
                                             reply("bob", "2026-11-20T12:00:00Z"),
                                             reply("alice", "2026-11-20T12:30:00Z")]),
            pr(2, author="carol", responses=[reply("bob", "2026-11-20T11:00:00Z"),
                                             reply("dave", "2026-11-20T11:30:00Z"),
                                             reply("ai-reviewer", "2026-11-20T10:01:00Z", is_bot=True)]),
        ]
        self.assertEqual(metrics.top_reviewers(prs), [
            {"login": "bob", "pull_requests": 2},
            {"login": "dave", "pull_requests": 1},
        ])


class ReplyWithinDayTest(unittest.TestCase):
    def test_counts_only_pull_requests_older_than_a_day(self):
        prs = [
            pr(1, created="2026-11-28T12:00:00Z", responses=[reply("bob", "2026-11-28T20:00:00Z")]),  # 8h: yes
            pr(2, created="2026-11-27T12:00:00Z", responses=[reply("bob", "2026-11-29T12:00:00Z")]),  # 48h: no
            pr(3, created="2026-11-27T12:00:00Z"),                                                     # none: no
            pr(4, created="2026-11-30T06:00:00Z"),                                                     # too new
        ]
        self.assertEqual(metrics.replied_within_day_percent(prs, NOW), 33.3)

    def test_nothing_old_enough(self):
        self.assertIsNone(metrics.replied_within_day_percent([pr(1, created="2026-11-30T11:00:00Z")], NOW))


class WeeklyTest(unittest.TestCase):
    def test_full_seven_day_periods_ending_now(self):
        prs = [
            pr(1, created="2026-11-16T13:00:00Z"),   # Nov 16 12:00 to Nov 23 12:00
            pr(2, created="2026-11-23T11:59:00Z"),   # same period
            pr(3, created="2026-11-23T12:00:00Z", responses=[reply("bob", "2026-11-23T14:00:00Z")]),  # last period
            pr(4, created="2026-11-09T11:00:00Z"),   # before the first period, left out
        ]
        periods = metrics.weekly(prs, NOW, 2)
        self.assertEqual([(p["start"], p["end"], p["opened"]) for p in periods], [
            ("2026-11-16T12:00:00Z", "2026-11-23T12:00:00Z", 2),
            ("2026-11-23T12:00:00Z", "2026-11-30T12:00:00Z", 1),
        ])
        self.assertEqual(periods[0]["replied_within_day_percent"], 0.0)
        self.assertEqual(periods[1]["replied_within_day_percent"], 100.0)


class TeamTest(unittest.TestCase):
    def test_branch_inside_the_repo_means_team_even_without_a_public_membership(self):
        self.assertTrue(metrics.is_team(pr(1, association="CONTRIBUTOR", from_fork=False)))
        self.assertTrue(metrics.is_team(pr(2, association="MEMBER", from_fork=True)))
        self.assertFalse(metrics.is_team(pr(3, association="CONTRIBUTOR", from_fork=True)))
        self.assertFalse(metrics.is_team(pr(4, association="NONE", from_fork=True)))


class SummarizeTest(unittest.TestCase):
    def test_splits_bots_team_and_community(self):
        prs = [
            pr(1, author="renovate[bot]", bot=True),
            pr(2, association="MEMBER"),
            pr(3, association="CONTRIBUTOR"),
            pr(4, association="FIRST_TIME_CONTRIBUTOR"),
        ]
        data = metrics.summarize("o/r", prs, NOW, 30)
        self.assertEqual(data["repo"], "o/r")
        self.assertEqual(data["generated_at"], "2026-11-30T12:00:00Z")
        self.assertEqual(data["bot_pull_requests"], 1)
        self.assertEqual(data["all"]["opened"], 3)
        self.assertEqual(data["team"]["opened"], 1)
        self.assertEqual(data["community"]["opened"], 2)
        self.assertNotIn("first_timers", data)

    def test_waiting_list_is_capped_but_the_count_is_not(self):
        prs = [pr(n, created=f"2026-11-{n:02d}T12:00:00Z") for n in range(1, 16)]
        data = metrics.summarize("o/r", prs, NOW, 30)
        self.assertEqual(data["waiting_for_response_count"], 15)
        self.assertEqual(len(data["waiting_for_response"]), metrics.TOP_N)
        self.assertEqual(data["waiting_for_response"][0]["number"], 1)


if __name__ == "__main__":
    unittest.main()
