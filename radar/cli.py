"""Command line interface: collect posts, build the report, or both."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .analysis import load_posts, write_report_bundle
from .collector import Collector, build_reddit
from .config import ConfigError, RadarConfig, load_config
from .env import load_env_file
from .export import write_csv, write_jsonl

log = logging.getLogger("radar")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radar",
        description="Collect subreddit posts that mention tracked phrases and report the trends.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", default="config.yaml", help="path to the YAML configuration (default: config.yaml)")
    parser.add_argument("--env-file", default=".env", help="file with REDDIT_* credentials (default: .env)")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging, including PRAW request details")

    commands = parser.add_subparsers(dest="command", required=True)

    collect = commands.add_parser("collect", help="fetch matching posts and write posts.csv / posts.jsonl")
    collect.add_argument("--output-dir", help="override output_dir from the config")

    report = commands.add_parser("report", help="build report.md from a previously collected posts.csv")
    report.add_argument("--input", help="posts.csv to analyse (default: <output_dir>/posts.csv)")
    report.add_argument("--output-dir", help="where report.md and tables/ are written (default: output_dir from the config)")

    run = commands.add_parser("run", help="collect and then report")
    run.add_argument("--output-dir", help="override output_dir from the config")
    return parser


def run_collect(config: RadarConfig, output_dir: Path) -> Path:
    reddit = build_reddit()
    collector = Collector(reddit, config)
    posts = collector.collect()
    csv_path = write_csv(posts, output_dir / "posts.csv")
    jsonl_path = write_jsonl(posts, output_dir / "posts.jsonl")
    log.info("wrote %d posts to %s and %s", len(posts), csv_path, jsonl_path)
    return csv_path


def run_report(csv_path: Path, output_dir: Path, config: Optional[RadarConfig]) -> Path:
    if not csv_path.is_file():
        raise RuntimeError(f"no collected posts at {csv_path}; run 'collect' first")
    df = load_posts(csv_path)
    report_path = write_report_bundle(df, output_dir, config.phrases if config else None)
    log.info("analysed %d posts; report written to %s", len(df), report_path)
    return report_path


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stderr,
    )
    if not args.verbose:
        logging.getLogger("prawcore").setLevel(logging.WARNING)
    load_env_file(args.env_file)

    config: Optional[RadarConfig] = None
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        # The report can run from an existing CSV even without a config file.
        if args.command != "report" or Path(args.config).is_file():
            parser.error(str(exc))

    output_dir = Path(args.output_dir) if args.output_dir else (config.output_dir if config else Path("output"))
    try:
        if args.command in ("collect", "run"):
            csv_path = run_collect(config, output_dir)
        else:
            csv_path = Path(args.input) if args.input else output_dir / "posts.csv"
        if args.command in ("report", "run"):
            run_report(csv_path, output_dir, config)
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1
    return 0
