"""Tests for the timestamp helpers and :class:`arquivo.ArchivedPage`."""

from __future__ import annotations

import datetime as dt

import pytest

from arquivo import ArchivedPage, api_timestamp, parse_timestamp


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2000", "2000"),
        (2000, "2000"),
        ("2000-05", "200005"),
        ("2000-05-11", "20000511"),
        ("2000-05-11T20:30:01Z", "20000511203001"),
        ("2000-05-11 20:30", "200005112030"),
        ("20000511203001", "20000511203001"),
        (dt.date(2000, 5, 11), "20000511"),
        (dt.datetime(2000, 5, 11, 20, 30, 1), "20000511203001"),  # ruff: ignore[call-datetime-without-tzinfo] - naive is read as UTC
        (
            dt.datetime(
                2000, 5, 11, 21, 30, 1, tzinfo=dt.timezone(dt.timedelta(hours=1))
            ),
            "20000511203001",
        ),
    ],
)
def test_api_timestamp(value, expected):
    """Dates and prefixes become digits-only timestamps (UTC)."""
    assert api_timestamp(value) == expected


@pytest.mark.parametrize(
    "value",
    ["", "abc", "200", "2000051", "200005112030011", "2000-13", "20000230", True],
)
def test_api_timestamp_rejects(value):
    """Anything that is not a timestamp prefix is refused."""
    with pytest.raises(ValueError, match="timestamp"):
        api_timestamp(value)


def test_parse_timestamp():
    """A 14-digit timestamp reads as an aware UTC datetime."""
    assert parse_timestamp("20000511203001") == dt.datetime(
        2000, 5, 11, 20, 30, 1, tzinfo=dt.UTC
    )
    with pytest.raises(ValueError, match="does not match"):
        parse_timestamp("2000")


def _page(content: bytes, content_type: str | None = None, timestamp="20000511203001"):
    """Build a page with the given body."""
    return ArchivedPage(
        url="https://bportugal.pt/",
        requested_timestamp=timestamp,
        timestamp=timestamp,
        archive_url="https://arquivo.pt/noFrame/replay/x",
        original_url="https://bportugal.pt/",
        content=content,
        content_type=content_type,
        memento_datetime=None,
    )


def test_page_without_charset_is_utf8():
    """With no charset named, the body is read as UTF-8."""
    page = _page("Página".encode())
    assert page.encoding is None
    assert page.text == "Página"


def test_page_unknown_charset_falls_back():
    """An unknown charset name falls back to UTF-8."""
    page = _page("Página".encode(), "text/html; charset=klingon")
    assert page.text == "Página"


def test_capture_time_to_the_precision_given():
    """A shortened timestamp is read to its precision; junk gives None."""
    assert _page(b"", timestamp="200101182100").captured_at == dt.datetime(
        2001, 1, 18, 21, 0, tzinfo=dt.UTC
    )
    assert _page(b"", timestamp="20001").captured_at is None
    assert _page(b"", timestamp="200013").captured_at is None


@pytest.mark.parametrize("header", [None, "", "not a date"])
def test_memento_datetime_unreadable(header):
    """A missing or unreadable Memento-Datetime is None."""
    assert ArchivedPage.parse_memento_datetime(header) is None
