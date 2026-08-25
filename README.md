# Reddit Mention Radar

Reddit Mention Radar collects posts from a chosen set of subreddits that mention a list of product phrases, and turns them into a trend report. It was built to follow how cyclists talk about bike luggage (panniers, frame bags, handlebar bags and so on) across the cycling subreddits, but the subreddits and phrases are plain configuration, so it tracks any product category in any community.

Collection goes through the official Reddit API using [PRAW](https://praw.readthedocs.io/), read-only, within Reddit's rate limits. No HTML scraping is involved.

## What it does

1. Runs a quoted search for every phrase in every subreddit (`"frame bag"` in r/bikepacking), newest first.
2. Scans the configured listings (`new`, `top`, `hot`, `rising`) of each subreddit in full and filters them locally. Reddit's search index misses a share of posts, and the listing scan recovers most of them.
3. Confirms every candidate with a local whole-word match against the phrase list, so fuzzy search hits that merely resemble a phrase are dropped. Matching is case-insensitive, accepts `frame bag`, `frame-bag` and `framebag`, and accepts a plural `s`/`es` on the last word.
4. De-duplicates by post id, drops NSFW posts unless allowed, drops posts older than the optional `since` date, and applies a global cap keeping the newest or highest scoring posts.
5. Writes `posts.csv` and `posts.jsonl`.
6. Builds `report.md`: volume per subreddit, mentions per phrase, phrases mentioned together, posts per year and per month, flair breakdown, most upvoted and most discussed posts, and the words and two-word terms that surround the phrases. The tables behind the report are also written as CSV and JSON.

Only submissions are collected. Comments are not fetched.

## Requirements

- Python 3.9 or newer
- A Reddit account and a "script" type app created at <https://www.reddit.com/prefs/apps> (click "create another app", choose "script", any redirect URI such as `http://localhost:8080`). The app page shows the client id (under the app name) and the secret.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.template .env
```

Fill in `.env`:

```
REDDIT_CLIENT_ID=your_client_id
REDDIT_CLIENT_SECRET=your_client_secret
REDDIT_USER_AGENT=reddit-mention-radar/1.0 by u/your_username
```

Reddit asks every API client to send a descriptive user agent that names the app and the account running it. The variables can also be exported in the shell instead of using the file.

## Configuration

Everything else lives in `config.yaml`:

| Key | Meaning |
| --- | --- |
| `subreddits` | Subreddits to cover, with or without the `r/` prefix |
| `phrases` | Product phrases to look for in titles and bodies |
| `limits.max_posts` | Global cap on the posts kept after collection (default 1000) |
| `limits.search_limit` | Results requested per phrase per subreddit. Reddit search returns at most about 250 per query |
| `limits.listing_limit` | Items scanned per listing per subreddit. Reddit listings stop at about 1000 |
| `listings` | Listings scanned in full: any of `new`, `hot`, `top`, `rising` |
| `time_filter` | Window for search and the `top` listing: `hour`, `day`, `week`, `month`, `year`, `all` |
| `since` | Optional ISO date; older posts are dropped however they were found |
| `keep` | `newest` or `top`: which posts survive `max_posts` |
| `include_nsfw` | Keep posts marked over 18 (default `false`) |
| `output_dir` | Where the CSV, JSONL and report are written |

## Usage

```bash
python -m radar collect          # fetch posts, write output/posts.csv and output/posts.jsonl
python -m radar report           # build output/report.md and output/tables/ from posts.csv
python -m radar run              # both, one after the other
```

Options:

```
--config PATH        configuration file (default: config.yaml)
--env-file PATH      credentials file (default: .env)
--output-dir PATH    override output_dir for this run
--input PATH         posts.csv to analyse (report only)
-v, --verbose        debug logging including PRAW request details
```

The collector logs one line per query with the number of results and new matches, then a summary of how many posts matched and how many the cap dropped. A private, banned or misspelled subreddit is logged and skipped; transient API errors (5xx, connection resets, rate-limit responses) are retried three times with exponential backoff.

`pip install -e .` also installs a `radar` console command with the same interface.

## Output

`posts.csv` and `posts.jsonl` carry one record per post:

| Column | Content |
| --- | --- |
| `id` | Reddit post id |
| `subreddit` | Subreddit the post was collected from |
| `title`, `body` | Title and self-text (empty body for link and image posts) |
| `author` | Username, or `[deleted]` |
| `created_utc` | ISO 8601 timestamp, UTC |
| `score`, `upvote_ratio`, `num_comments` | Engagement as observed at collection time |
| `permalink`, `url` | Link to the post, and the linked URL for link posts |
| `flair` | Link flair text, if any |
| `is_self`, `over_18` | Post type flags |
| `matched_phrases` | Phrases found in the post (`|` separated in the CSV, a list in JSONL) |
| `found_via` | `search:<phrase>` or `listing:<name>`, whichever route found it first |

`report.md` sections: Overview, Posts per subreddit, Mentions per phrase, Phrases mentioned together, Posts per year, Posts per month (with a column per phrase), Post flair, Most upvoted posts, Most discussed posts, Frequent words around the phrases, Frequent two-word terms, Method. The same tables are written to `output/tables/` as `overview.json`, `subreddits.csv`, `phrases.csv`, `phrase_pairs.csv`, `monthly.csv` and `yearly.csv`, ready for a spreadsheet or a notebook.

A post is counted as a question when its title contains a question mark or opens with a word that usually starts a request for advice (what, which, any, how, recommend, looking for, advice, and so on). The share of such posts is a quick read on whether a community mostly asks about a product or mostly reports on it.

## Reddit API notes

- Search returns at most about 250 results per query and listings stop at about 1000 items; these are Reddit limits, not PRAW limits. Splitting the phrase list finely and scanning several listings is what pushes coverage up.
- PRAW paces requests to stay under Reddit's limit of 100 requests per minute per client and pauses on its own when Reddit asks it to. A full run over ten subreddits with a handful of phrases takes a few minutes.
- Reddit's free API tier is intended for non-commercial use. Check the current Reddit Data API terms before running this against a commercial project.
- Scores and comment counts are snapshots. Re-running later refreshes them.

## Tests

The suite uses in-memory fakes for the PRAW objects, so it runs offline:

```bash
pytest
```

## Project layout

```
config.yaml           subreddits, phrases and limits
radar/config.py       YAML loading and validation
radar/matching.py     whole-word phrase matcher
radar/collector.py    PRAW client, search and listing scans, retries, global cap
radar/export.py       CSV and JSONL writers
radar/analysis.py     pandas analysis and Markdown report
radar/cli.py          collect / report / run commands
radar/env.py          .env loading
tests/                offline test suite
```
