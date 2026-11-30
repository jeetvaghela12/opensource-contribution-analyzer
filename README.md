# Open Source Contribution Analyzer

How fast do big WordPress projects reply to pull requests from people outside the core team?

This project answers that every day for **WooCommerce**, **Jetpack** and **Gutenberg**, and shows the numbers on a small public dashboard.

**Live dashboard: https://jeetvaghela12.github.io/opensource-contribution-analyzer/**

[![Tests](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/tests.yml/badge.svg)](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/tests.yml)
[![Update dashboard](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/update.yml/badge.svg)](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/update.yml)

![The dashboard](docs/dashboard.png)

## What it shows

For pull requests opened in the last 30 days:

- How long the **team** and the **community** wait for a first reply (median)
- Merge rate and time to merge for each group
- A list of community pull requests that **nobody has answered yet**, oldest first, with links
- The share of pull requests **answered within a day**, for each group and for each of the last 4 weeks
- Pull requests opened per week
- The people who reply to the most pull requests

The "no reply yet" list is the part I like most. A maintainer can open it and see exactly who is still waiting.

## How it works

```
GitHub Actions (every day)
  -> python -m analyzer      fetches pull requests from the GitHub GraphQL API
  -> site/data/*.json        one small file per repository
  -> GitHub Pages            serves site/ as a static page
```

- There is no server. The page is plain HTML, CSS and JavaScript with no libraries, so it never goes to sleep and costs nothing to host.
- No personal token is stored anywhere. The workflow uses the built-in `GITHUB_TOKEN`, and the page itself never talks to the GitHub API.
- Every deploy gives `app.js` and `style.css` a new address (the commit id), so a browser never mixes an old cached script with new data.
- If a daily run fails, the last good version of the site stays online. The page shows a warning when its data is more than 2 days old.
- One GraphQL request returns 50 pull requests with their comments and reviews, so a full update for all three projects takes about 70 requests.

## How the numbers are counted

The full rules are at the bottom of the dashboard. The short version:

- **Bots are left out.** GitHub Apps, names ending in `[bot]`, and a few known automation accounts listed in `config.json`. A bot comment never counts as a reply.
- **Team** means the pull request came from a branch inside the repository (only people with write access can do that), or GitHub lists the author as an owner, member or collaborator. **Community** is everyone else.
- **First reply** is the first comment or submitted review from a person who is not the author.
- **Answered within a day** counts every pull request that is at least 24 hours old, including the ones nobody answered. Newer ones are left out until they have had a fair chance.
- **Weeks** are full 7-day periods ending today, so no point on a chart is based on a half week.
- **Merge rate** only counts pull requests that are finished (merged or closed).
- **Medians, not averages**, so one pull request that waits three months does not hide what a typical contributor sees.

## Things I found while building it

My first version used GitHub's `authorAssociation` field to decide who is on the team. With real data the result was clearly wrong: WooCommerce developers were showing up in the "community has no reply" list, and the team looked slower than the community.

The reason is that GitHub hides private organization membership from outside readers, so most staff look like normal contributors. I switched to a signal that cannot be hidden: a pull request from a branch inside the repository means the author has write access. Outside contributors can only open pull requests from a fork.

The same run showed zero "first-time contributors" in every project, which cannot be true for projects this size. Instead of showing a number I could not trust, I removed that group.

The weekly chart first showed the median reply time per calendar week. The first week only had a day or two of data and looked like an 8 day wait, and the newest week always looked fast because slow replies had not happened yet. Now each point is a full 7 days, and the chart shows the share answered within a day, which only counts pull requests old enough to have had a fair chance.

## Run it yourself

You need Python 3.10 or newer. There are no packages to install.

1. Make a GitHub token. A fine-grained token with no extra permissions is enough, because only public data is read.
2. Set it and run the analyzer:

   Windows (cmd):
   ```
   set GITHUB_TOKEN=your_token_here
   py -m analyzer --config config.json --out site/data
   py -m http.server 8000 --directory site
   ```

   macOS or Linux:
   ```
   export GITHUB_TOKEN=your_token_here
   python3 -m analyzer --config config.json --out site/data
   python3 -m http.server 8000 --directory site
   ```

3. Open http://localhost:8000

To follow other repositories, change the list in `config.json`.

## Tests

```
python -m unittest discover -s tests -t .
```

The tests use fake GitHub responses, so they run offline. The GraphQL query was also checked against GitHub's published schema. Every push runs the tests on Python 3.10 and 3.13.

## Project layout

```
analyzer/collector.py   GitHub GraphQL query, paging, bot detection
analyzer/metrics.py     all the numbers, as plain functions with no network calls
analyzer/__main__.py    command line, writes the JSON files
site/                   the dashboard (index.html, style.css, app.js)
tests/                  unit tests
.github/workflows/      daily update and tests
```

## Limits

- A team member who works from a fork and keeps their membership private is counted as community.
- Only the first 20 comments and reviews of each pull request are read. That is enough to find the first reply.
- Labels, reactions and talk outside GitHub (Slack, WordPress.org) are not seen, and a reply is not always a full review.
- GitHub pauses scheduled workflows in a public repository after 60 days with no commits. The site stays online, but the data stops updating until the workflow is turned on again from the Actions tab.

## History

Version 1 was a Streamlit app that looked at the last 50 pull requests of one repository. It went to sleep when nobody opened it, and it needed a token in the app. Version 2 is this static dashboard, rebuilt every day by GitHub Actions.

## License

MIT. See [LICENSE](LICENSE).

Not affiliated with Automattic, WooCommerce or WordPress.
