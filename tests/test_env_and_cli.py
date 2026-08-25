import os

from radar import cli
from radar.env import load_env_file
from radar.export import read_jsonl, write_csv, write_jsonl

from .test_analysis import POSTS


def test_load_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# comment\nREDDIT_CLIENT_ID=abc\nREDDIT_CLIENT_SECRET="s e c"\nEXISTING=new\nBROKEN LINE\n', encoding="utf-8")
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("EXISTING", "old")

    assert load_env_file(env) == 2
    assert os.environ["REDDIT_CLIENT_ID"] == "abc"
    assert os.environ["REDDIT_CLIENT_SECRET"] == "s e c"
    assert os.environ["EXISTING"] == "old"
    assert load_env_file(tmp_path / "missing.env") == 0


def test_jsonl_round_trip(tmp_path):
    path = write_jsonl(POSTS, tmp_path / "posts.jsonl")
    assert read_jsonl(path) == POSTS


def test_cli_report_from_existing_csv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_csv(POSTS, tmp_path / "data" / "posts.csv")
    (tmp_path / "config.yaml").write_text("subreddits: [bicycling]\nphrases: [pannier, frame bag]\noutput_dir: data\n", encoding="utf-8")

    assert cli.main(["report"]) == 0
    report = (tmp_path / "data" / "report.md").read_text(encoding="utf-8")
    assert "Phrases tracked: pannier, frame bag" in report


def test_cli_report_without_config_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_csv(POSTS, tmp_path / "posts.csv")

    assert cli.main(["report", "--input", "posts.csv", "--output-dir", "out"]) == 0
    assert (tmp_path / "out" / "report.md").is_file()


def test_cli_report_missing_csv_fails_cleanly(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text("subreddits: [bicycling]\nphrases: [pannier]\n", encoding="utf-8")
    assert cli.main(["report"]) == 1


def test_cli_collect_without_credentials(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    (tmp_path / "config.yaml").write_text("subreddits: [bicycling]\nphrases: [pannier]\n", encoding="utf-8")
    assert cli.main(["collect"]) == 1
