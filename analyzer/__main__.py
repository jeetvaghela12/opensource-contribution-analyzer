"""Command line entry point.

    python -m analyzer --config config.json --out site/data

Needs a GitHub token in the GITHUB_TOKEN environment variable. Any token works,
because only public data is read. In GitHub Actions, the built-in token is used.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .collector import GitHubError, fetch_pull_requests
from .metrics import summarize


def data_file_name(repo):
    """"owner/name" becomes "owner__name.json"."""
    return repo.replace("/", "__") + ".json"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build pull request health data for the dashboard.")
    parser.add_argument("--config", default="config.json", help="Config file (default: %(default)s)")
    parser.add_argument("--out", default="site/data", help="Folder for the JSON files (default: %(default)s)")
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Set the GITHUB_TOKEN environment variable first.", file=sys.stderr)
        return 2

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    window_days = int(config.get("window_days", 30))
    extra_bots = config.get("extra_bots", [])
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=window_days)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    index = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "window_days": window_days, "repos": []}
    failed = []

    for repo in config["repos"]:
        print(f"Fetching {repo} ...")
        try:
            prs = fetch_pull_requests(repo, since, token, extra_bots)
        except GitHubError as error:
            print(f"  Skipped {repo}: {error}", file=sys.stderr)
            failed.append(repo)
            continue

        data = summarize(repo, prs, now, window_days)
        file_name = data_file_name(repo)
        (out / file_name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        index["repos"].append({"repo": repo, "file": file_name, "opened": data["all"]["opened"]})
        people, bots = data["all"]["opened"], data["bot_pull_requests"]
        print(f"  Wrote {file_name} ({people} pull requests by people, {bots} by bots)")

    (out / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

    if failed:
        print(f"Failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
