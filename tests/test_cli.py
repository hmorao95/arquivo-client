"""This module tests the ``arquivo`` command line (python-fire), driven through ``main``."""

from __future__ import annotations  # For postponed evaluation of annotations

import csv  # For reading a redirected table row by row
import io  # For reading CSV output
import logging  # For flushing the log file handler
from pathlib import Path  # For the expected output path

import pandas as pd  # For reading CSV output as frames
import pytest  # For parametrised cases, monkeypatching and raises
import responses  # For mocking the HTTP API

from arquivo.cli import (
    _number,  # For the whole-number check under test
    _utf8_pipes,  # For the UTF-8 stream switch under test
    cli,  # For the console-script entry point
    main,  # For running commands
)
from tests.conftest import (
    BASE,  # For the mocked base URL
    BP_STAMP,  # For the recorded capture's timestamp
    BP_URL,  # For the recorded capture's URL
    add_body,  # For registering non-JSON answers
    add_json,  # For registering JSON answers
    raw,  # For recorded answer bytes
    sent_params,  # For the query of a recorded request
    sent_url,  # For the URL of a recorded request
)


def _read(out: str) -> pd.DataFrame:
    """This function parses CSV output, keeping text columns as text."""
    return pd.read_csv(io.StringIO(out), dtype=str)


@pytest.mark.parametrize("bad", ["7", 7.5, True])
def test_number_must_be_whole(bad):
    """This function checks that only a whole number is accepted."""
    with pytest.raises(ValueError, match="--limit"):
        _number(bad, "limit")


@responses.activate
def test_search_prints_csv(capsys):
    """This function checks that ``arquivo search`` prints CSV and returns it; filters are sent as typed."""
    add_json(
        "/textsearch",
        "textsearch_bportugal",
        params={
            "q": "banco de portugal",
            "maxItems": "20",
            "offset": "0",
            "from": "2000",
            "to": "2005",
            "siteSearch": "bportugal.pt",
        },
    )
    out = main(
        [
            "search",
            "banco de portugal",
            "--from-date",
            "2000",
            "--to-date",
            "2005",
            "--site",
            "bportugal.pt",
            "--max-items",
            "20",
        ]
    )
    frame = _read(out)
    assert frame["tstamp"].tolist()[0] == "20001019075900"
    assert "bportugal.pt" in capsys.readouterr().out


@responses.activate
def test_search_query_with_comma_stays_text():
    """This function checks that a query with a comma is not split by Fire."""
    add_json("/textsearch", "textsearch_bportugal")
    main(["search", "lisboa, porto"])
    assert sent_params(0)["q"] == "lisboa, porto"


@responses.activate
def test_search_to_file_in_outputs():
    """This function checks that a bare ``--out`` name is written under ``outputs/``."""
    add_json("/textsearch", "textsearch_bportugal")
    message = main(
        ["search", "banco", "--all-pages", "--max-results", "2", "--out", "results.csv"]
    )
    assert message == f"Wrote 2 rows to {Path('outputs') / 'results.csv'}"
    assert len(pd.read_csv(Path("outputs") / "results.csv")) == 2


@responses.activate
def test_search_filters_all_flags():
    """This function checks that every search flag reaches the request."""
    add_json("/textsearch", "textsearch_bportugal")
    main(
        [
            "search",
            "euro",
            "--doc-type",
            "pdf",
            "--collection",
            "IA",
            "--language",
            "pt",
            "--offset",
            "10",
        ]
    )
    sent = sent_params(0)
    assert (sent["type"], sent["collection"], sent["language"], sent["offset"]) == (
        "pdf",
        "IA",
        "pt",
        "10",
    )


@responses.activate
def test_history(tmp_path):
    """This function checks that ``arquivo history`` prints the captures; options reach the request."""
    add_body("/wayback/cdx", raw("cdx_bportugal.jsonl"), content_type="text/x-ndjson")
    out = main(
        [
            "history",
            "bportugal.pt",
            "--match-type",
            "domain",
            "--to-date",
            "2001",
            "--limit",
            "3",
            "--cdx-filter",
            "status:200",
            "--collapse-time",
            "8",
        ]
    )
    assert _read(out)["timestamp"].tolist() == [
        "19980131101014",
        "19981207011824",
        "19981212023339",
    ]
    url = sent_url(0)
    assert "matchType=domain" in url
    assert "filter=status%3A200" in url
    assert "collapseTime=8" in url
    out_path = tmp_path / "h.parquet"
    assert main(["history", "bportugal.pt", "--out", str(out_path)]).startswith(
        "Wrote 3 rows"
    )


@responses.activate
def test_images():
    """This function checks that ``arquivo images`` prints image results; ``--unsafe`` turns safe search off."""
    add_json("/imagesearch", "imagesearch_lisboa")
    out = main(
        [
            "images",
            "lisboa",
            "--max-items",
            "2",
            "--unsafe",
            "--size",
            "lg",
            "--image-type",
            "jpeg",
        ]
    )
    assert len(_read(out)) == 2
    sent = sent_params(0)
    assert (sent["safeSearch"], sent["size"], sent["type"]) == ("off", "lg", "jpeg")


@responses.activate
def test_images_of_one_month():
    """This function checks that ``--from-date`` and ``--to-date`` of a month ask for all of it."""
    add_json("/imagesearch", "imagesearch_lisboa")
    main(["images", "lisboa", "--from-date", "2015-06", "--to-date", "2015-06"])
    sent = sent_params(0)
    assert (sent["from"], sent["to"]) == ("20150601000000", "20150630235959")


@responses.activate
def test_images_of_two_sites():
    """This function checks that a list with a space after the comma asks for every name in it."""
    add_json("/imagesearch", "imagesearch_lisboa")
    main(["images", "lisboa", "--site", "a.pt, b.pt", "--image-type", "jpeg, png"])
    sent = sent_params(0)
    assert (sent["siteSearch"], sent["type"]) == ("a.pt,b.pt", "jpeg,png")


@responses.activate
def test_metadata():
    """This function checks that ``arquivo metadata`` prints one row; the timestamp stays text."""
    add_json(
        "/textsearch",
        "metadata_bportugal",
        params={"metadata": f"{BP_URL}/{BP_STAMP}"},
    )
    out = main(["metadata", BP_URL, BP_STAMP])
    assert _read(out)["fileName"].iloc[0].endswith(".arc.gz")


@responses.activate
def test_text_prints_and_writes():
    """This function checks that ``arquivo text`` prints the text, or writes it with ``--out``."""
    add_body(
        "/textextracted",
        raw("textextracted_bportugal.txt"),
        content_type="text/plain;charset=UTF-8",
    )
    assert main(["text", BP_URL, BP_STAMP]).startswith("Página de exemplo")
    message = main(["text", BP_URL, BP_STAMP, "--out", "bp.txt"])
    assert message.startswith("Wrote ")
    assert (
        (Path("outputs") / "bp.txt").read_text("utf-8").startswith("Página de exemplo")
    )


@responses.activate
def test_page_prints_and_saves():
    """This function checks that ``arquivo page`` prints the decoded page, or saves its bytes."""
    add_body(
        f"/noFrame/replay/{BP_STAMP}id_/{BP_URL}",
        raw("replay_bportugal_id.html"),
        content_type="text/html",
    )
    assert "Página de exemplo" in main(["page", BP_URL, BP_STAMP])
    message = main(["page", BP_URL, BP_STAMP, "--out", "page.html"])
    assert message == (
        f"Wrote {len(raw('replay_bportugal_id.html'))} bytes of {BP_URL} captured {BP_STAMP} to {Path('outputs') / 'page.html'}"
    )
    assert (Path("outputs") / "page.html").read_bytes() == raw(
        "replay_bportugal_id.html"
    )


@responses.activate
def test_page_replay_flag():
    """This function checks that ``--replay`` asks for the rewritten replay."""
    add_body(
        f"/noFrame/replay/{BP_STAMP}/{BP_URL}", "<html/>", content_type="text/html"
    )
    assert main(["page", BP_URL, BP_STAMP, "--replay"]) == "<html/>"


@responses.activate
def test_not_found_exits_1(capsys):
    """This function checks that an expected error prints one line and exits 1."""
    add_json("/textextracted", "error_404", status=404)
    with pytest.raises(SystemExit) as info:
        main(["text", BP_URL, BP_STAMP])
    assert info.value.code == 1
    err = capsys.readouterr().err
    assert err.startswith("Error: Arquivo.pt request to")
    assert "Resource ID doesn't exist" in err


def test_bad_number_exits_1(capsys):
    """This function checks that a non-numeric ``--max-items`` is an expected error."""
    with pytest.raises(SystemExit):
        main(["search", "x", "--max-items", "many"])
    assert "--max-items must be a whole number" in capsys.readouterr().err


def test_bad_rate_exits_1(capsys):
    """This function checks that a rate above the published limit is refused."""
    with pytest.raises(SystemExit):
        main(["--requests-per-second", "10", "search", "x"])
    assert "exceeds the provider's limit" in capsys.readouterr().err


@responses.activate
def test_log_options(tmp_path):
    """This function checks that ``--log-level`` and ``--log-file`` configure the package logger."""
    add_json("/textsearch", "textsearch_bportugal")
    log_file = tmp_path / "arquivo.log"
    main(["--log-level", "info", "--log-file", str(log_file), "search", "banco"])
    logging.getLogger("arquivo").handlers[-1].flush()
    text = log_file.read_text("utf-8")
    assert "GET /textsearch" in text
    assert "Full-text search 'banco'" in text


@responses.activate
def test_console_script_returns_none(monkeypatch, capsys):
    """This function checks that ``cli()`` prints the output and returns None, so the exit status is 0."""
    add_json("/textsearch", "textsearch_bportugal")
    monkeypatch.setattr("sys.argv", ["arquivo", "search", "banco"])
    assert cli() is None
    assert "tstamp" in capsys.readouterr().out
    assert sent_url(0).startswith(BASE)


@responses.activate
def test_printed_csv_has_no_blank_lines(monkeypatch, tmp_path):
    """This function checks that a table redirected to a file has no empty row, also with Windows line ends."""
    add_body("/wayback/cdx", raw("cdx_bportugal.jsonl"), content_type="text/x-ndjson")
    path = tmp_path / "history.csv"
    # newline="\r\n" is what a redirected stream does on Windows.
    with path.open("w", encoding="utf-8", newline="\r\n") as redirected:
        monkeypatch.setattr("sys.stdout", redirected)
        main(["history", "bportugal.pt"])
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert len(rows) == 4
    assert {len(row) for row in rows} == {len(rows[0])}


def test_pipes_are_utf8(monkeypatch, tmp_path):
    """This function checks that piped (non-console) output is switched to UTF-8."""
    with (tmp_path / "out.txt").open("w", encoding="cp1252") as piped:
        monkeypatch.setattr("sys.__stdout__", piped)
        monkeypatch.setattr("sys.__stderr__", None)
        _utf8_pipes()
        assert piped.encoding == "utf-8"
