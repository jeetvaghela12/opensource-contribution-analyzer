"""Turn a list of pull requests into the numbers shown on the dashboard.

Everything here is plain Python with no network calls, so it is easy to test.

A pull request is a dict like this (see collector.normalize_pr):

    {
        "number": 123,
        "title": "Fix the cart total",
        "url": "https://github.com/owner/repo/pull/123",
        "created_at": "2026-11-20T10:00:00Z",
        "merged_at": None,
        "closed_at": None,
        "state": "OPEN",            # OPEN, MERGED or CLOSED
        "is_draft": False,
        "author": "jeet",           # None if the account was deleted
        "author_is_bot": False,
        "association": "CONTRIBUTOR",
        "from_fork": True,          # False if the branch lives in the repository itself
        "responses": [              # comments and reviews, in any order
            {"login": "maintainer", "is_bot": False, "at": "2026-11-20T12:00:00Z"},
        ],
    }
"""

from datetime import datetime, timedelta, timezone

# Associations that GitHub gives to people with write access or org membership.
# GitHub hides private org membership from outside tokens, so most staff show up
# as CONTRIBUTOR. That is why is_team() also looks at where the branch lives.
TEAM_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}

# How many rows to show in the "waiting" and "reviewers" tables.
TOP_N = 10

# "Answered within a day" uses this limit.
DAY_HOURS = 24


def parse_time(value):
    """Parse a GitHub timestamp like "2026-11-20T10:00:00Z". Returns None for None."""
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def hours_between(start, end):
    """Hours from start to end, as a float."""
    return (end - start).total_seconds() / 3600


def median(values):
    """Median of a list of numbers, or None for an empty list."""
    ordered = sorted(values)
    count = len(ordered)
    if count == 0:
        return None
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def rounded(value, digits=1):
    """Round a number for the JSON output, keeping None as None."""
    return None if value is None else round(value, digits)


def is_team(pr):
    """True if the author has write access to the repository.

    A branch inside the repository (not a fork) can only be pushed by someone
    with write access, so it is a reliable sign even when GitHub hides the
    author's org membership.
    """
    return not pr.get("from_fork", True) or pr["association"] in TEAM_ASSOCIATIONS


def first_response_at(pr):
    """Time of the first comment or review by a human who is not the author.

    Bots (like CI or AI reviewers) and the author's own comments do not count,
    because they are not a real reply from the project.
    """
    times = [
        parse_time(response["at"])
        for response in pr["responses"]
        if not response["is_bot"] and response["login"] and response["login"] != pr["author"]
    ]
    return min(times) if times else None


def responders(pr):
    """Logins of humans (not the author, not bots) who commented on or reviewed the PR."""
    return {
        response["login"]
        for response in pr["responses"]
        if not response["is_bot"] and response["login"] and response["login"] != pr["author"]
    }


def replied_within_day_percent(prs, now):
    """Share of pull requests that got a first reply within 24 hours.

    Pull requests younger than 24 hours are left out: they have not had a fair
    chance yet, and counting them would make recent weeks look worse (or, if only
    the fast replies were counted, better) than they are.
    """
    old_enough = [pr for pr in prs if hours_between(parse_time(pr["created_at"]), now) >= DAY_HOURS]
    if not old_enough:
        return None
    answered = 0
    for pr in old_enough:
        first = first_response_at(pr)
        if first is not None and hours_between(parse_time(pr["created_at"]), first) <= DAY_HOURS:
            answered += 1
    return rounded(100 * answered / len(old_enough))


def group_stats(prs, now):
    """Counts and timings for a group of pull requests."""
    response_hours = []
    merge_hours = []
    merged = 0
    closed_unmerged = 0

    for pr in prs:
        created = parse_time(pr["created_at"])
        first = first_response_at(pr)
        if first is not None:
            response_hours.append(hours_between(created, first))
        if pr["state"] == "MERGED" and pr["merged_at"]:
            merged += 1
            merge_hours.append(hours_between(created, parse_time(pr["merged_at"])))
        elif pr["state"] == "CLOSED":
            closed_unmerged += 1

    total = len(prs)
    finished = merged + closed_unmerged
    return {
        "opened": total,
        "merged": merged,
        "closed_unmerged": closed_unmerged,
        "still_open": total - finished,
        "merge_rate_percent": rounded(100 * merged / finished) if finished else None,
        "with_response": len(response_hours),
        "median_hours_to_first_response": rounded(median(response_hours)),
        "replied_within_day_percent": replied_within_day_percent(prs, now),
        "median_hours_to_merge": rounded(median(merge_hours)),
    }


def weekly(prs, now, weeks):
    """Pull requests per 7-day period, oldest first. The last period ends now.

    Every period is a full 7 days, so no bar or point is based on a partial week.
    """
    periods = []
    for back in range(weeks - 1, -1, -1):
        end = now - timedelta(days=7 * back)
        start = end - timedelta(days=7)
        bucket = [pr for pr in prs if start <= parse_time(pr["created_at"]) < end]
        periods.append({
            "start": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "opened": len(bucket),
            "replied_within_day_percent": replied_within_day_percent(bucket, now),
        })
    return periods


def waiting_for_response(prs, now):
    """Open community pull requests that no human has answered yet, oldest first."""
    waiting = [
        pr
        for pr in prs
        if pr["state"] == "OPEN" and not pr["is_draft"] and not is_team(pr) and first_response_at(pr) is None
    ]
    waiting.sort(key=lambda pr: pr["created_at"])
    return [
        {
            "number": pr["number"],
            "title": pr["title"],
            "url": pr["url"],
            "author": pr["author"],
            "age_days": rounded(hours_between(parse_time(pr["created_at"]), now) / 24),
        }
        for pr in waiting
    ]


def top_reviewers(prs):
    """People who replied to the most pull requests opened by someone else."""
    counts = {}
    for pr in prs:
        for login in responders(pr):
            counts[login] = counts.get(login, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))
    return [{"login": login, "pull_requests": count} for login, count in ranked[:TOP_N]]


def summarize(repo, prs, now, window_days):
    """Build the full dashboard data for one repository."""
    humans = [pr for pr in prs if not pr["author_is_bot"]]
    team = [pr for pr in humans if is_team(pr)]
    community = [pr for pr in humans if not is_team(pr)]
    waiting = waiting_for_response(humans, now)

    return {
        "repo": repo,
        "generated_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_days": window_days,
        "bot_pull_requests": len(prs) - len(humans),
        "all": group_stats(humans, now),
        "team": group_stats(team, now),
        "community": group_stats(community, now),
        "weekly": weekly(humans, now, max(1, window_days // 7)),
        "waiting_for_response_count": len(waiting),
        "waiting_for_response": waiting[:TOP_N],
        "top_reviewers": top_reviewers(humans),
    }
