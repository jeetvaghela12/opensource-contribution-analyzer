"""End-to-end test of the command line, with the GitHub fetch replaced by fake data."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from analyzer import __main__ as cli
from analyzer.collector import GitHubError


def fake_fetch(repo, since, token, extra_bots):
    if repo == "o/broken":
        raise GitHubError("Repository not found: o/broken")
    return [{
        "number": 1,
        "title": "Fix",
        "url": "https://github.com/o/r/pull/1",
        "created_at": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "merged_at": None,
        "closed_at": None,
        "state": "OPEN",
        "is_draft": False,
        "author": "alice",
        "author_is_bot": False,
        "association": "CONTRIBUTOR",
        "from_fork": True,
        "responses": [],
    }]


def run_quietly(argv):
    """Run the command line without printing its progress into the test output."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return cli.main(argv)


class MainTest(unittest.TestCase):
    def test_writes_one_file_per_repo_and_fails_if_any_repo_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            config.write_text(json.dumps({"window_days": 7, "repos": ["o/r", "o/broken"]}))
            out = Path(folder) / "data"

            with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "test"}), \
                    mock.patch.object(cli, "fetch_pull_requests", fake_fetch):
                code = run_quietly(["--config", str(config), "--out", str(out)])

            self.assertEqual(code, 1)
            index = json.loads((out / "index.json").read_text())
            self.assertEqual(index["window_days"], 7)
            self.assertEqual(index["repos"], [{"repo": "o/r", "file": "o__r.json", "opened": 1}])
            data = json.loads((out / "o__r.json").read_text())
            self.assertEqual(data["community"]["opened"], 1)
            self.assertEqual(data["waiting_for_response"][0]["number"], 1)

    def test_needs_a_token(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": ""}):
            self.assertEqual(run_quietly(["--config", "config.json"]), 2)

    def test_success(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            config.write_text(json.dumps({"repos": ["o/r"]}))
            with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "test"}), \
                    mock.patch.object(cli, "fetch_pull_requests", fake_fetch):
                code = run_quietly(["--config", str(config), "--out", str(Path(folder) / "data")])
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
