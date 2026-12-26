"""
This module provides data objects, option types and timestamp helpers of the :mod:`arquivo` package.

Arquivo.pt writes every capture time as a 14-digit UTC timestamp,
``YYYYMMDDhhmmss`` (for example ``20000511203001``), and accepts shorter
prefixes (``2000``, ``200005``, ``20000511``) in its date filters.
:func:`api_timestamp` turns the dates callers pass into that form, and
:func:`parse_timestamp` reads it back as a time-zone-aware UTC datetime.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import codecs  # For recognising the names of Latin-1
import re  # For the separators in date text
from dataclasses import dataclass  # For the frozen page model
from datetime import (
    UTC,  # For UTC timestamps
    date,  # For date arguments
    datetime,  # For datetime arguments and parsed times
)
from email.utils import parsedate_to_datetime  # For the Memento-Datetime header
from pathlib import Path  # For the path a page is saved to
from typing import (
    TYPE_CHECKING,  # For the type-checking guard
    Literal,  # For the documented option values
    TypedDict,  # For the filter and option types
)

if TYPE_CHECKING:
    from collections.abc import Iterable  # For the name-list type

#: What the date arguments accept: a timestamp prefix as text or a number
#: (``"2000"``, ``2000``, ``"2000-05-11"``, ``"20000511203001"``), a
#: :class:`datetime.date` or a :class:`datetime.datetime` (converted to UTC).
type DateLike = str | int | date | datetime

#: One name or several: ``"pdf"``, ``"pdf,doc"`` or ``["pdf", "doc"]``.
type Names = str | Iterable[str]

# The format of a valid timestamp prefix, by length: year, month, day, hour,
# minute, second.
_PREFIX_FORMATS = {
    4: "%Y",
    6: "%Y%m",
    8: "%Y%m%d",
    10: "%Y%m%d%H",
    12: "%Y%m%d%H%M",
    14: "%Y%m%d%H%M%S",
}

# A date as callers commonly write it: a four-digit year, then two digits for
# each further part, with or without separators (2000-05-11T20:30:01Z). The
# fixed widths keep 2000-1-1 from being read as November 2000.
_WRITTEN_DATE = re.compile(r"[0-9]{4}([-:/ TZ.]*[0-9]{2}){0,5}[-:/ TZ.]*")

# Arquivo.pt wants digits only.
_SEPARATORS = re.compile(r"[-:/ TZ.]")

# No web page is older. A smaller year is a month written first: 122005 is
# December 2005, not May 1220.
_FIRST_YEAR = "1900"

# A charset named in a Content-Type header or an HTML <meta> tag.
_CHARSET = re.compile(rb"""charset\s*=\s*["']?([A-Za-z0-9_.:-]+)""", re.IGNORECASE)

# Python's names of iso-8859-1 (latin1), us-ascii and windows-1252. Browsers read
# pages that name any of them as windows-1252
# (https://encoding.spec.whatwg.org/#names-and-labels).
_READ_AS_WINDOWS_1252 = frozenset({"iso8859-1", "ascii", "cp1252"})

# Where windows-1252 differs from iso-8859-1: the bytes 0x80 to 0x9F are the euro
# sign, dashes and curly quotes. Browsers keep the five that stand for nothing
# (such as 0x81) as control characters, where Python's codec would lose them.
_WINDOWS_1252 = {
    byte: bytes([byte]).decode("cp1252", errors="ignore") or chr(byte)
    for byte in range(0x80, 0xA0)
}

# Only the head of a page is searched for a <meta> charset.
_SNIFF_BYTES = 4096


def api_timestamp(value: DateLike) -> str:
    """
    This function converts a date into the digits-only timestamp Arquivo.pt expects.

    Args:
        value: A timestamp prefix (``"2000"``, ``200005``, ``"2000-05-11"``,
            ``"2000-05-11T20:30:01"``, ``"20000511203001"``), the year first
            and two digits for each other part, a
            :class:`~datetime.date`, or a :class:`~datetime.datetime` (an aware
            one is converted to UTC; a naive one is taken as UTC).

    Returns:
        The timestamp: 4, 6, 8, 10, 12 or 14 digits.

    Raises:
        ValueError: If ``value`` is not a date or a timestamp prefix.
    """
    if isinstance(value, datetime):
        moment = value.astimezone(UTC) if value.tzinfo is not None else value
        return moment.strftime("%Y%m%d%H%M%S")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    if isinstance(value, bool):
        msg = f"Expected a date or a timestamp, got {value!r}."
        raise ValueError(msg)  # ruff: ignore[type-check-without-type-error] - bad value of an accepted union
    written = str(value).strip()
    text = _SEPARATORS.sub("", written) if _WRITTEN_DATE.fullmatch(written) else ""
    try:
        # strptime checks the month, day and time are real ones.
        valid = text >= _FIRST_YEAR and bool(
            datetime.strptime(text, _PREFIX_FORMATS[len(text)])  # ruff: ignore[call-datetime-strptime-without-zone] - only validates the digits
        )
    except ValueError:
        valid = False
    if not valid:
        msg = (
            f"Expected a timestamp such as 2000, 2000-05, 2000-05-11 or "
            f"20000511203001 (YYYYMMDDhhmmss, UTC, the year first and two digits "
            f"for each other part), got {value!r}."
        )
        raise ValueError(msg)
    return text


def parse_timestamp(value: str) -> datetime:
    """
    This function reads a 14-digit Arquivo.pt timestamp as a UTC datetime.

    Args:
        value: The timestamp, such as ``"20000511203001"``.

    Returns:
        The time-zone-aware UTC datetime.

    Raises:
        ValueError: If ``value`` is not ``YYYYMMDDhhmmss``.
    """
    # strptime alone would split 200011181019 into 10:01:09.
    if not re.fullmatch(r"[0-9]{14}", value):
        msg = f"timestamp {value!r} does not match YYYYMMDDhhmmss (14 digits)."
        raise ValueError(msg)
    return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


class SearchFilters(TypedDict, total=False):
    """
    This class holds the filters of the full-text search (all optional).

    Attributes:
        from_date: Earliest capture date (``from``); a shorter prefix is the
            start of its period.
        to_date: Latest capture date (``to``); the service reads a shorter
            prefix as the end of its period, so ``2005`` keeps all of 2005.
        site: Sites to search (``siteSearch``). A bare host excludes its
            subdomains; ``*.host`` includes them; paths are allowed.
        doc_type: Document types (``type``): ``pdf``, ``doc``, ``xls``,
            ``ppt``, ``ps``, ``htm``, ``rtf``, a MIME type or part of one.
        collection: Collection identifiers (``collection``); a trailing ``*``
            matches a prefix.
        title: An exact, case-sensitive page title (``titleSearch``).
        language: A two-letter ISO 639-1 code (``language``).
        min_language_confidence: ``HIGH`` (the service's default with a
            language), ``MEDIUM`` or ``LOW`` (``minLanguageConfidence``).
        dedup_value: Most results per distinct ``dedup_field`` value
            (``dedupValue``; the service's default is 2, ``-1`` turns
            deduplication off).
        dedup_field: ``title``, ``url``, ``collection``, ``type`` or
            ``site`` (``dedupField``). The API documentation warns that this
            parameter will change.
        fields: Only these result fields (``fields``), such as
            ``["title", "originalURL", "tstamp"]``.
        snippet_max_length: Truncate snippets to this many characters
            (``snippetMaxLength``; default 300, ``0`` for no limit).
    """

    from_date: DateLike
    to_date: DateLike
    site: Names
    doc_type: Names
    collection: Names
    title: str
    language: str
    min_language_confidence: Literal["HIGH", "MEDIUM", "LOW"]
    dedup_value: int
    dedup_field: Literal["title", "url", "collection", "type", "site"]
    fields: Names
    snippet_max_length: int


class ImageFilters(TypedDict, total=False):
    """
    This class holds the filters of the image search (all optional).

    Attributes:
        from_date: Earliest capture date (``from``; the service's default is
            1996); a shorter prefix is the start of its period.
        to_date: Latest capture date (``to``; the service's default is the
            end of last year); a shorter prefix is the end of its period, so
            ``2015-06`` keeps all of June 2015. The client completes both, as
            the image search reads only years and 14-digit times as meant.
        site: Sites to search (``siteSearch``); ``*.host`` includes
            subdomains.
        image_type: Image types (``type``), such as ``jpeg``, ``png``,
            ``gif`` or ``tiff``.
        size: ``sm`` (up to 65,536 px²), ``md``, ``lg`` (over 810,000 px²)
            or ``all`` (the default) (``size``).
        collection: Collection identifiers (``collection``).
        safe_search: Only images classified as safe for work (``safeSearch``;
            the service's default is on).
    """

    from_date: DateLike
    to_date: DateLike
    site: Names
    image_type: Names
    size: Literal["sm", "md", "lg", "all"]
    collection: Names
    safe_search: bool


class HistoryFilters(TypedDict, total=False):
    """
    This class holds the options of the CDX (URL history) request (all optional).

    Attributes:
        match_type: ``exact`` (the default), ``prefix`` (every URL under a
            path), ``host`` or ``domain`` (the host and its subdomains)
            (``matchType``).
        from_date: Earliest capture (``from``, inclusive).
        to_date: Latest capture (``to``, inclusive; a prefix covers its whole
            period).
        filters: CDX filters, each ``[!][=|~]field:expression``, such as
            ``"status:200"`` or ``"!mime:text/html"`` (repeatable ``filter``).
        collapse_time: Drop a line whose status and first digits of the
            timestamp (this many) are those of the line before it
            (``collapseTime``). For one URL, ``8`` keeps about one capture a
            day. The URL is not compared: with a prefix, host or domain,
            whole URLs captured on the same day as the one before them are
            dropped too.
        sort: ``reverse`` (newest first) or ``closest`` (``sort``).
        closest: Sort by distance from this time (``closest``; exact URLs
            only).
    """

    match_type: Literal["exact", "prefix", "host", "domain"]
    from_date: DateLike
    to_date: DateLike
    filters: Names
    collapse_time: int
    sort: Literal["reverse", "closest"]
    closest: DateLike


@dataclass(frozen=True)
class ArchivedPage:
    """
    This class is one archived capture of a URL, as the replay service returned it.

    Attributes:
        url: The URL asked for.
        requested_timestamp: The timestamp asked for.
        timestamp: The timestamp of the capture served. The replay service
            redirects to the closest capture, so it can differ from
            ``requested_timestamp``; the redirect may shorten it to 12 digits.
        archive_url: The final replay URL.
        original_url: The URL as archived (it may differ from ``url`` in
            scheme, ``www`` or port).
        content: The body: the original bytes, or the replay with rewritten
            links.
        content_type: The ``Content-Type`` header, if any.
        memento_datetime: The ``Memento-Datetime`` header, if any.
    """

    url: str
    requested_timestamp: str
    timestamp: str
    archive_url: str
    original_url: str
    content: bytes
    content_type: str | None
    memento_datetime: datetime | None

    @property
    def captured_at(self) -> datetime | None:
        """
        This method returns the capture time (UTC), or ``None`` if the timestamp is unreadable.

        The replay service's redirect can name a shortened timestamp (12
        digits, without the seconds); it is read to the precision given.
        """
        fmt = _PREFIX_FORMATS.get(len(self.timestamp))
        if fmt is None:
            return None
        try:
            return datetime.strptime(self.timestamp, fmt).replace(tzinfo=UTC)
        except ValueError:
            return None

    @property
    def encoding(self) -> str | None:
        """
        This method returns the charset named in the ``Content-Type`` header or an HTML ``<meta>`` tag.

        Archived pages often predate UTF-8 (``iso-8859-1`` is common) and the
        replay header seldom names a charset, so the page's own ``<meta>``
        tag is read too.
        """
        for source in (
            (self.content_type or "").encode("ascii", "ignore"),
            self.content[:_SNIFF_BYTES],
        ):
            if match := _CHARSET.search(source):
                return match.group(1).decode("ascii")
        return None

    @property
    def text(self) -> str:
        """
        This method returns the body decoded with :attr:`encoding` (UTF-8 if none is named).

        A page that names ``iso-8859-1`` or ``us-ascii`` is read as
        windows-1252, as browsers do, so the euro sign, dashes and curly
        quotes are kept. Undecodable bytes become replacement characters, and
        with an unknown charset name the body is read as UTF-8, rather than an
        error.
        """
        name = self.encoding or "utf-8"
        try:
            if codecs.lookup(name).name in _READ_AS_WINDOWS_1252:
                return self.content.decode("latin-1").translate(_WINDOWS_1252)
            return self.content.decode(name, errors="replace")
        except (LookupError, UnicodeError):  # "undefined" raises UnicodeError
            return self.content.decode("utf-8", errors="replace")

    def save(self, path: str | Path) -> Path:
        """
        This method writes the body, unchanged, to a file.

        Args:
            path: The destination; its parent folder must exist.

        Returns:
            The path written.
        """
        target = Path(path)
        target.write_bytes(self.content)
        return target

    @staticmethod
    def parse_memento_datetime(header: str | None) -> datetime | None:
        """
        This method parses a ``Memento-Datetime`` header (an HTTP date).

        Args:
            header: The header value, or ``None``.

        Returns:
            The aware datetime, or ``None`` when absent or unreadable.
        """
        if not header:
            return None
        try:
            return parsedate_to_datetime(header)
        except (TypeError, ValueError):
            return None
