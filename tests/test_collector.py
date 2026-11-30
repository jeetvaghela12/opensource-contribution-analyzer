"""Tests for analyzer.collector, with a fake GitHub API (no network)."""

import unittest
from datetime import datetime, timezone

from analyzer import collector


def node(number, created, author="alice", typename="User", comments=(), reviews=(),
         state="OPEN", association="CONTRIBUTOR", cross_repository=True):
    """A pull request node shaped like the GraphQL response."""
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "createdAt": created,
        "mergedAt": None,
        "closedAt": None,
        "state": state,
        "isDraft": False,
        "authorAssociation": association,
        "isCrossRepository": cross_repository,
        "author": {"__typename": typename, "login": author} if author else None,
        "comments": {"nodes": list(comments)},
        "reviews": {"nodes": list(reviews)},
    }


def page(nodes, has_next, cursor="next"):
    return {
        "repository": {"pullRequests": {"pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                                        "nodes": nodes}},
        "rateLimit": {"cost": 1, "remaining": 999, "resetAt": "2026-11-30T13:00:00Z"},
    }


class FakeApi:
    """Returns prepared pages in order and remembers the variables it was called with."""

    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def __call__(self, token, query, variables):
        self.calls.append(variables)
        return self.pages.pop(0)


SINCE = datetime(2026, 11, 1, tzinfo=timezone.utc)


class IsBotTest(unittest.TestCase):
    def test_detects_apps_bot_suffix_and_listed_accounts(self):
        self.assertTrue(collector.is_bot({"__typename": "Bot", "login": "renovate"}, set()))
        self.assertTrue(collector.is_bot({"__typename": "User", "login": "github-actions[bot]"}, set()))
        self.assertTrue(collector.is_bot({"__typename": "User", "login": "MatticBot"}, {"matticbot"}))
        self.assertFalse(collector.is_bot({"__typename": "User", "login": "jeet"}, {"matticbot"}))
        self.assertFalse(collector.is_bot(None, set()))


class NormalizeTest(unittest.TestCase):
    def test_merges_comments_and_reviews_and_skips_pending_reviews(self):
        item = node(
            7, "2026-11-20T10:00:00Z",
            comments=[{"createdAt": "2026-11-20T11:00:00Z", "author": {"__typename": "User", "login": "bob"}}],
            reviews=[
                {"submittedAt": "2026-11-20T12:00:00Z", "author": {"__typename": "User", "login": "carol"}},
                {"submittedAt": None, "author": {"__typename": "User", "login": "dave"}},
            ],
        )
        pr = collector.normalize_pr(item, set())
        self.assertTrue(pr["from_fork"])
        self.assertEqual(pr["author"], "alice")
        self.assertFalse(pr["author_is_bot"])
        self.assertEqual([r["login"] for r in pr["responses"]], ["bob", "carol"])

    def test_branch_inside_the_repo(self):
        pr = collector.normalize_pr(node(9, "2026-11-20T10:00:00Z", cross_repository=False), set())
        self.assertFalse(pr["from_fork"])

    def test_deleted_author(self):
        pr = collector.normalize_pr(node(8, "2026-11-20T10:00:00Z", author=None), set())
        self.assertIsNone(pr["author"])
        self.assertFalse(pr["author_is_bot"])


class FetchTest(unittest.TestCase):
    def test_follows_pages_and_stops_at_the_start_of_the_window(self):
        api = FakeApi([
            page([node(3, "2026-11-25T10:00:00Z"), node(2, "2026-11-10T10:00:00Z")], has_next=True, cursor="c1"),
            page([node(1, "2026-11-02T10:00:00Z"), node(0, "2026-10-30T10:00:00Z")], has_next=True, cursor="c2"),
        ])
        prs = collector.fetch_pull_requests("o/r", SINCE, "token", request=api, log=lambda message: None)
        self.assertEqual([pr["number"] for pr in prs], [3, 2, 1])
        self.assertEqual(len(api.calls), 2)
        self.assertIsNone(api.calls[0]["cursor"])
        self.assertEqual(api.calls[1]["cursor"], "c1")
        self.assertEqual((api.calls[0]["owner"], api.calls[0]["name"]), ("o", "r"))

    def test_stops_when_there_are_no_more_pages(self):
        api = FakeApi([page([node(1, "2026-11-20T10:00:00Z")], has_next=False)])
        prs = collector.fetch_pull_requests("o/r", SINCE, "token", request=api, log=lambda message: None)
        self.assertEqual(len(prs), 1)

    def test_missing_repository(self):
        api = FakeApi([{"repository": None}])
        with self.assertRaises(collector.GitHubError):
            collector.fetch_pull_requests("o/missing", SINCE, "token", request=api, log=lambda message: None)


if __name__ == "__main__":
    unittest.main()
