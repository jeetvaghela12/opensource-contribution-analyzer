"""Fetch recent pull requests from the GitHub GraphQL API.

Only reads public data. The token comes from the GITHUB_TOKEN environment
variable (in GitHub Actions this is the built-in token, so no personal token is
ever needed or stored).
"""

import json
import time
import urllib.error
import urllib.request

from .metrics import parse_time

API_URL = "https://api.github.com/graphql"

# Pull requests per page. With 20 comments and 20 reviews each, one page costs
# about 1 point of the GraphQL rate limit.
PAGE_SIZE = 50
REPLIES_PER_PR = 20

# Newest first, so we can stop as soon as we pass the start of the window.
QUERY = """
query RecentPullRequests($owner: String!, $name: String!, $first: Int!, $replies: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: $first, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        title
        url
        createdAt
        mergedAt
        closedAt
        state
        isDraft
        isCrossRepository
        authorAssociation
        author {
          __typename
          login
        }
        comments(first: $replies) {
          nodes {
            createdAt
            author {
              __typename
              login
            }
          }
        }
        reviews(first: $replies) {
          nodes {
            submittedAt
            author {
              __typename
              login
            }
          }
        }
      }
    }
  }
  rateLimit {
    cost
    remaining
    resetAt
  }
}
"""


class GitHubError(Exception):
    """The GitHub API returned an error we cannot recover from."""


def is_bot(author, extra_bots):
    """True for GitHub Apps (type Bot), logins ending in [bot], and listed automation accounts."""
    if not author:
        return False
    login = author.get("login") or ""
    return (
        author.get("__typename") == "Bot"
        or login.endswith("[bot]")
        or login.lower() in extra_bots
    )


def normalize_pr(node, extra_bots):
    """Turn one GraphQL pull request node into the dict that metrics.py expects."""
    author = node.get("author")
    responses = []
    for comment in node["comments"]["nodes"]:
        responses.append(_response(comment.get("author"), comment.get("createdAt"), extra_bots))
    for review in node["reviews"]["nodes"]:
        # Pending reviews have no submittedAt yet; they are not a reply.
        if review.get("submittedAt"):
            responses.append(_response(review.get("author"), review["submittedAt"], extra_bots))

    return {
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "created_at": node["createdAt"],
        "merged_at": node.get("mergedAt"),
        "closed_at": node.get("closedAt"),
        "state": node["state"],
        "is_draft": bool(node.get("isDraft")),
        "author": author.get("login") if author else None,
        "author_is_bot": is_bot(author, extra_bots),
        "association": node.get("authorAssociation") or "NONE",
        "from_fork": bool(node.get("isCrossRepository")),
        "responses": responses,
    }


def _response(author, at, extra_bots):
    return {
        "login": author.get("login") if author else None,
        "is_bot": is_bot(author, extra_bots),
        "at": at,
    }


def graphql_request(token, query, variables, retries=3, wait_seconds=5):
    """POST one GraphQL query. Retries on server errors and rate limits."""
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    headers = {
        "Authorization": "bearer " + token,
        "Content-Type": "application/json",
        "User-Agent": "opensource-contribution-analyzer",
    }

    for attempt in range(retries + 1):
        request = urllib.request.Request(API_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            retryable = error.code in (403, 429, 502, 503, 504)
            if not retryable or attempt == retries:
                detail = error.read().decode("utf-8", "replace")[:300]
                raise GitHubError(f"HTTP {error.code} from GitHub: {detail}") from error
            time.sleep(int(error.headers.get("Retry-After") or wait_seconds * (attempt + 1)))
            continue

        if payload.get("errors"):
            messages = "; ".join(item.get("message", "") for item in payload["errors"])
            raise GitHubError("GraphQL error: " + messages)
        return payload["data"]

    raise GitHubError("GitHub request failed")  # pragma: no cover


def fetch_pull_requests(repo, since, token, extra_bots=(), request=graphql_request, log=print):
    """All pull requests in `repo` ("owner/name") created at or after `since` (a datetime)."""
    owner, name = repo.split("/", 1)
    extra_bots = {login.lower() for login in extra_bots}
    cursor = None
    prs = []

    while True:
        data = request(token, QUERY, {
            "owner": owner,
            "name": name,
            "first": PAGE_SIZE,
            "replies": REPLIES_PER_PR,
            "cursor": cursor,
        })
        if not data.get("repository"):
            raise GitHubError(f"Repository not found: {repo}")

        connection = data["repository"]["pullRequests"]
        reached_start = False
        for node in connection["nodes"]:
            if parse_time(node["createdAt"]) < since:
                reached_start = True
                break
            prs.append(normalize_pr(node, extra_bots))

        rate = data.get("rateLimit") or {}
        log(f"  {repo}: {len(prs)} pull requests so far (rate limit left: {rate.get('remaining')})")

        if reached_start or not connection["pageInfo"]["hasNextPage"]:
            return prs
        cursor = connection["pageInfo"]["endCursor"]
