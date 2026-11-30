# Open Source Contribution Analyzer

How long does an outside contributor wait for a first reply on a big WordPress project?

This dashboard answers that for **WooCommerce**, **Jetpack** and **Gutenberg**. It updates itself every day.

**Live dashboard: https://jeetvaghela12.github.io/opensource-contribution-analyzer/**

[![Tests](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/tests.yml/badge.svg)](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/tests.yml)
[![Update dashboard](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/update.yml/badge.svg)](https://github.com/jeetvaghela12/opensource-contribution-analyzer/actions/workflows/update.yml)

![The dashboard](docs/dashboard.png)

## Why I made this

I started sending pull requests to Jetpack and WooCommerce, and I kept wondering what is normal. Is a week without a reply normal? Does the core team get answers faster than people from outside? I could not find these numbers anywhere, so I built a small tool that counts them.

## What it shows

Everything is for pull requests opened in the last 30 days.

- How long the **team** and the **community** wait for a first reply
- How many pull requests get a reply **within a day**, for each group and for each of the last 4 weeks
- Merge rate and time to merge for each group
- Community pull requests that **nobody has answered yet**, oldest first, with links
- Pull requests opened per week
- The people who reply to the most pull requests

The "no reply yet" list is my favorite part. A maintainer can open it and see exactly who is still waiting.

## How the numbers are counted

The full rules are at the bottom of the dashboard. Short version:

- **Bots are left out.** That means GitHub Apps, names ending in `[bot]`, and a few automation accounts listed in `config.json`. A bot comment never counts as a reply.
- **Team** means the pull request came from a branch inside the repository, or GitHub lists the author as an owner, member or collaborator. Only people with write access can push a branch to the repository. **Community** is everyone else.
- **First reply** is the first comment or review from someone who is not the author.
- **Within a day** counts every pull request that is at least 24 hours old, including the ones nobody answered. Newer ones wait until they have had a fair chance.
- **Weeks** are full 7-day periods that end today, so no point on a chart is based on half a week.
- **Merge rate** only counts finished pull requests (merged or closed).
- **Times are medians**, not averages. One pull request that waits three months should not hide what a typical contributor sees.

## What went wrong on the way

The first real run gave numbers that were clearly wrong, and fixing them taught me the most.

**Staff showed up as community.** I first used GitHub's `authorAssociation` field to find team members. But GitHub hides private organization membership from outside readers, so most WooCommerce developers looked like ordinary contributors. They showed up in the "no reply yet" list, and the team looked slower than the community. Now I check where the branch lives. A branch inside the repository needs write access, and outside contributors can only work from a fork.

**First-time contributors were always zero.** Every project showed zero first-timers, which cannot be true at this size. I could not trust that number, so I removed the group instead of showing it.

**The weekly chart lied a little.** It first showed the median reply time per calendar week. The first week had only a day or two of data and looked like an 8 day wait. The newest week always looked fast, because the slow replies had not happened yet. Now every point is a full 7 days, and the chart shows the share answered within a day, which only counts pull requests that have had a full day.

**Browsers mixed old and new files.** After one update the page came up empty. The browser had kept an old `app.js` from its cache, and it did not understand the new data. Now every deploy gives `app.js` and `style.css` a new address, and the page shows a clear message if drawing ever fails.

## How it works

```
GitHub Actions, once a day
  -> python -m analyzer     reads pull requests from the GitHub GraphQL API
  -> site/data/*.json       one small file per repository
  -> GitHub Pages           serves the site/ folder
```

- There is no server. The page is plain HTML, CSS and JavaScript with no libraries, so it never goes to sleep and hosting is free.
- No personal token is stored anywhere. The workflow uses the built-in `GITHUB_TOKEN`, and the page never calls the GitHub API.
- One GraphQL request brings 50 pull requests with their comments and reviews, so a full update takes about 70 requests.
- If a daily run fails, the last good version stays online. The page shows a warning when its data is more than 2 days old.

## Run it on your computer

You need Python 3.10 or newer. Nothing else to install.

1. Create a fine-grained GitHub token. Under repository access pick **Public repositories (read-only)**. It needs no other permissions.
2. Run the analyzer and start a small local server.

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

To follow other repositories, edit the list in `config.json`.

## Tests

```
python -m unittest discover -s tests -t .
```

The tests use fake GitHub responses, so they run without internet. GitHub Actions runs them on Python 3.10 and 3.13 for every push.

## Project layout

```
analyzer/collector.py   GraphQL query, paging, bot detection
analyzer/metrics.py     all the numbers, as plain functions with no network calls
analyzer/__main__.py    command line, writes the JSON files
site/                   the dashboard (index.html, style.css, app.js)
tests/                  unit tests
.github/workflows/      daily update and tests
```

## Limits

- A team member who works from a fork and keeps their membership private is counted as community.
- Only the first 20 comments and reviews of each pull request are read. That is enough to find the first reply.
- Labels, reactions and talk outside GitHub (Slack, WordPress.org) are not counted, and a reply is not always a full review.
- GitHub pauses scheduled workflows in a public repository after 60 days without commits. The site stays online, but the numbers stop updating until the workflow is turned back on from the Actions tab.

## History

Version 1 was a Streamlit app that looked at the last 50 pull requests of one repository. It went to sleep when nobody opened it, and it needed a token inside the app. Version 2 is this static dashboard, rebuilt every day by GitHub Actions.

## License

MIT. See [LICENSE](LICENSE).

Not affiliated with Automattic, WooCommerce or WordPress.
