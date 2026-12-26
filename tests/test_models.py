"""This module tests the timestamp helpers and :class:`arquivo.ArchivedPage`."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For date arguments

import pytest  # For parametrised cases and raises

from arquivo import (
    ArchivedPage,  # For the page model under test
    api_timestamp,  # For the timestamp formatter under test
    parse_timestamp,  # For the timestamp parser under test
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2000", "2000"),
        (2000, "2000"),
        ("2000-05", "200005"),
        ("2000-05-11", "20000511"),
        ("2000-05-11T20:30:01Z", "20000511203001"),
        ("2000-05-11 20:30", "200005112030"),
        ("2000/05/11", "20000511"),
        ("2000.05", "200005"),
        (" 2000-05-11 ", "20000511"),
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
    """This function checks that dates and prefixes become digits-only timestamps (UTC)."""
    assert api_timestamp(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "abc",
        "200",
        "2000051",
        "200005112030011",
        "2000-13",
        "20000230",
        True,
        # Without leading zeros, or with the year last: never read as another period.
        "2000-1-1",
        "2000-1-2",
        "2000-1-15",
        "2000-05-1",
        "1/1/2001",
        "1/5/2010",
        "01/05/2010",
        "12/2005",
        122005,
        "99-05",
    ],
)
def test_api_timestamp_rejects(value):
    """This function checks that anything that is not a timestamp prefix is refused."""
    with pytest.raises(ValueError, match="timestamp"):
        api_timestamp(value)


def test_parse_timestamp():
    """This function checks that a 14-digit timestamp reads as an aware UTC datetime."""
    assert parse_timestamp("20000511203001") == dt.datetime(
        2000, 5, 11, 20, 30, 1, tzinfo=dt.UTC
    )


@pytest.mark.parametrize("value", ["2000", "200011181019", "20001118 01019", "x"])
def test_parse_timestamp_needs_14_digits(value):
    """This function checks that a shorter timestamp is refused, not read as another time."""
    with pytest.raises(ValueError, match="does not match"):
        parse_timestamp(value)


def _page(content: bytes, content_type: str | None = None, timestamp="20000511203001"):
    """This function builds a page with the given body."""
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
    """This function checks that with no charset named, the body is read as UTF-8."""
    page = _page("Página".encode())
    assert page.encoding is None
    assert page.text == "Página"


@pytest.mark.parametrize("name", ["klingon", "undefined", "hex"])
def test_page_unknown_charset_falls_back(name):
    """This function checks that a charset name that decodes no text falls back to UTF-8."""
    page = _page("Página".encode(), f"text/html; charset={name}")
    assert page.text == "Página"


@pytest.mark.parametrize(
    "name", ["iso-8859-1", "ISO-8859-1", "latin1", "us-ascii", "windows-1252"]
)
def test_page_latin1_is_read_as_browsers_do(name):
    """This function checks that the euro sign, dash and curly quotes of a Latin-1 page are kept."""
    text = "Preço da “bica” \N{EN DASH} 0,50 €"
    page = _page(text.encode("cp1252"), f"text/html; charset={name}")
    assert page.encoding == name
    assert page.text == text


@pytest.mark.parametrize("name", ["iso-8859-1", "us-ascii", "windows-1252"])
def test_page_latin1_loses_no_byte(name):
    """This function checks that bytes without a windows-1252 character stay control characters, as in browsers."""
    page = _page(b"\x81\x8d\x8f\x90\x9d\xa0\xff", f"text/html; charset={name}")
    assert page.text == "\x81\x8d\x8f\x90\x9d\xa0\xff"


def test_page_header_charset_comes_first():
    """This function checks that a charset in the header is used when the page names another one."""
    page = _page(
        '<meta charset="iso-8859-1">Página €'.encode(), "text/html; charset=UTF-8"
    )
    assert page.text.endswith("Página €")


def test_page_other_charsets_are_kept():
    """This function checks that only the Latin-1 names are read as windows-1252."""
    page = _page("0,50 €".encode("iso-8859-15"), "text/html; charset=iso-8859-15")
    assert page.text == "0,50 €"


def test_capture_time_to_the_precision_given():
    """This function checks that a shortened timestamp is read to its precision; junk gives None."""
    assert _page(b"", timestamp="200101182100").captured_at == dt.datetime(
        2001, 1, 18, 21, 0, tzinfo=dt.UTC
    )
    assert _page(b"", timestamp="20001").captured_at is None
    assert _page(b"", timestamp="200013").captured_at is None


@pytest.mark.parametrize("header", [None, "", "not a date"])
def test_memento_datetime_unreadable(header):
    """This function checks that a missing or unreadable Memento-Datetime is None."""
    assert ArchivedPage.parse_memento_datetime(header) is None
