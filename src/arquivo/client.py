"""
This module provides the HTTP client for the public APIs of Arquivo.pt, the Portuguese web archive.

The public entry point is :class:`ArquivoClient`. It wraps five services under
``https://arquivo.pt``:

* ``/textsearch``: full-text search, and the ``metadata`` lookup of one
  capture;
* ``/imagesearch``: image search;
* ``/wayback/cdx``: the CDX index, every capture of a URL (or of a prefix,
  host or domain);
* ``/noFrame/replay``: the archived page itself;
* ``/textextracted``: the text extracted from an archived page.

Search, metadata and history results are :class:`pandas.DataFrame` objects
(or polars, with ``as_polars=True``) that keep every raw field and add parsed
UTC datetimes.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import calendar  # For the last day of a month
import json  # For decoding CDX lines
import re  # For the replay path of a final URL
from typing import (
    TYPE_CHECKING,  # For the type-checking guard
    Any,  # For loose JSON types
    Literal,  # For the as_polars overloads
    cast,  # For keeping the filter type of checked filters
    overload,  # For typing pandas and polars results apart
    override,  # For marking overridden base-client methods
)
from urllib.parse import (
    urlencode,  # For logging the query as it is sent
    urlsplit,  # For keying the throttle by host
)

import pandas as pd  # For the result frames
import requests  # For the session and response types and status codes
from wrapkit.client import BaseClient  # For the shared HTTP client base
from wrapkit.frames import as_polars as _to_polars  # For converting results to polars
from wrapkit.http import (
    RateLimit,  # For the published rate limit
    RetryPolicy,  # For the retry policy
)
from wrapkit.io import write_frame  # For writing result frames
from wrapkit.log import package_logger  # For the package logger

from arquivo.exceptions import (
    ArquivoError,  # For the package's base error
    ArquivoHTTPError,  # For other non-success answers
    ArquivoNotFoundError,  # For HTTP 404 answers
    ArquivoRateLimitError,  # For HTTP 429 answers
    ArquivoResponseError,  # For answers not in the documented shape
)
from arquivo.models import (
    ArchivedPage,  # For the fetched pages
    HistoryFilters,  # For the names of the history options
    ImageFilters,  # For the names of the image filters
    SearchFilters,  # For the names of the search filters
    api_timestamp,  # For the timestamp arguments
)

if TYPE_CHECKING:
    from collections.abc import (
        Callable,  # For annotating the page fetchers
        Iterator,  # For annotating the result iterators
        Mapping,  # For annotating the options given
    )
    from pathlib import Path  # For annotating output paths
    from typing import Unpack  # For typing the filter keyword arguments

    import polars as pl  # For annotating polars results
    from wrapkit.io import FrameFormat  # For annotating the output format

    from arquivo.models import (
        DateLike,  # For annotating date arguments
        Names,  # For annotating name lists
    )

DEFAULT_BASE_URL = "https://arquivo.pt"

#: Seconds to connect, then to wait for the answer. Full-text searches can
#: take half a minute or more, so the read timeout is generous.
DEFAULT_TIMEOUT: tuple[float, float] = (10.0, 120.0)

# Arquivo.pt's published limits, per IP address (read 2026-12-11 at
# https://github.com/arquivo/pwa-technologies/wiki/APIs): 250 requests per
# 60 s for the full-text search and the CDX server, 400 for the image search
# and Memento, 4000 for replay. "IP addresses that exceed these limits will be
# permanently blocked from using Arquivo.pt." Every service shares one host,
# so the strictest limit is the ceiling for all of them.
RATE_LIMIT = RateLimit(
    per_minute=250,
    source=(
        "Arquivo.pt API usage limits: 250 requests/60 s per IP for textsearch "
        "and CDX (https://github.com/arquivo/pwa-technologies/wiki/APIs, "
        "read 2026-12-11)"
    ),
)

#: The client's default rate, well under :data:`RATE_LIMIT` because going over
#: it gets an IP address permanently blocked. Faster rates, up to the limit,
#: are allowed.
DEFAULT_REQUESTS_PER_SECOND = 1.0

# Retries for transient failures (5xx, dropped connections, timeouts). HTTP
# 429 is not retried: Arquivo.pt asks clients to slow down, so it is raised as
# ArquivoRateLimitError at once.
RETRY_POLICY = RetryPolicy(
    max_retries=3,
    statuses=frozenset({500, 502, 503, 504}),
    retry_after_statuses=frozenset({503}),
)

#: Most results per full-text search page (``maxItems``).
TEXT_SEARCH_MAX_ITEMS = 500
#: Most results per image search page (``maxItems``).
IMAGE_SEARCH_MAX_ITEMS = 200
#: Most captures one CDX request returns (``limit``).
CDX_MAX_LIMIT = 100_000
#: Hard cap on the results gathered across pages by ``all_pages=True``.
MAX_RESULTS_CAP = 10_000
#: The default of ``max_results``.
DEFAULT_MAX_RESULTS = 1_000

# How far a full-text search goes on without a new result while the service
# names a next page: this many places in its list of results, or this many
# pages if that is further. See _drops_results.
_GAP_PLACES = 1_000
_GAP_PAGES = 10

#: Full-text search and metadata fields, in the order the service sends them.
SEARCH_COLUMNS = (
    "title",
    "originalURL",
    "linkToArchive",
    "tstamp",
    "contentLength",
    "digest",
    "mimeType",
    "linkToScreenshot",
    "linkToNoFrame",
    "linkToExtractedText",
    "linkToMetadata",
    "linkToOriginalFile",
    "snippet",
    "fileName",
    "collection",
    "offset",
    "statusCode",
    "language",
    "languageConfidence",
)

#: CDX fields, in the order the service sends them.
CDX_COLUMNS = (
    "urlkey",
    "timestamp",
    "url",
    "mime",
    "status",
    "digest",
    "length",
    "offset",
    "filename",
    "collection",
    "source",
    "source-coll",
)

#: Image search fields (the defaults, then the hidden ones).
IMAGE_COLUMNS = (
    "imgSrc",
    "imgWidth",
    "imgHeight",
    "imgTitle",
    "imgAlt",
    "imgCaption",
    "imgTstamp",
    "imgMimeType",
    "imgLinkToArchive",
    "imgDigest",
    "pageURL",
    "pageTstamp",
    "pageTitle",
    "pageLinkToArchive",
    "collection",
    "pageHost",
    "pageImages",
    "safe",
    "matchingImages",
    "matchingPages",
)

# The full-text search field that names one capture: overlapping pages repeat it.
_RESULT_ID = "linkToArchive"

# Fields held as whole numbers; the service sends some as text (CDX).
_INTEGER_FIELDS = frozenset(
    {
        "contentLength",
        "statusCode",
        "offset",
        "status",
        "length",
        "imgWidth",
        "imgHeight",
        "pageImages",
        "matchingImages",
        "matchingPages",
    }
)

# Options that take one name or several (see _names).
_LIST_OPTIONS = frozenset({"site", "doc_type", "image_type", "collection", "fields"})

# The image search sends titles, alt texts, captions and collections as lists;
# they are joined with this separator so the frame writes to CSV and Excel.
LIST_SEPARATOR = " | "

# The package logger. As a library it only emits records; its NullHandler keeps
# them silent until an application (or the CLI, see ``arquivo.cli``)
# attaches a handler. The service is public and keyless: nothing to redact.
_log = package_logger("arquivo")

# The capture timestamp and archived URL in a final replay URL.
_REPLAY_PATH = re.compile(r"/noFrame/replay/(\d{4,14})(?:[a-z]{2}_)?/(.+)$")

# What completes a year, or a longer timestamp cut at any field, to the start
# of its period: ``stamp + _START[len(stamp):]``.
_START = "YYYY0101000000"

# The longest slice of an HTML error page kept in an error message.
_DETAIL_CHARS = 200


class ArquivoClient(BaseClient):
    """
    This class is a thin, typed wrapper over the public APIs of Arquivo.pt.

    The session, User-Agent, timeouts, retries and throttle come from
    :class:`wrapkit.client.BaseClient`. The client keeps no answers: every
    call asks the service.

    Example:
        >>> client = ArquivoClient()
        >>> hits = client.search("banco de portugal", to_date=2005, max_items=5)
        >>> hits[["datetime", "title", "originalURL"]].head()  # doctest: +SKIP

    Use it as a context manager to close the HTTP session::

        with ArquivoClient() as client:
            history = client.history("bportugal.pt", to_date=2001)
            page = client.page("bportugal.pt", "20000511203001")
    """

    distribution = "arquivo-client"
    project_url = "https://github.com/hmorao95/arquivo-client"
    default_base_url = DEFAULT_BASE_URL
    default_timeout = DEFAULT_TIMEOUT[1]
    rate_limit = RATE_LIMIT
    retry_policy = RETRY_POLICY
    logger = _log
    error_class = ArquivoError
    # Each method sets UTF-8 where it reads text; an error page keeps the
    # encoding requests finds for it.
    response_encoding = None
    # The client's User-Agent goes on every request, a caller's session too.
    force_user_agent = True

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        requests_per_second: float | None = DEFAULT_REQUESTS_PER_SECOND,
    ) -> None:
        """
        This method configures the client.

        Args:
            base_url: Root URL of Arquivo.pt.
            timeout: Seconds to wait: one number for both connecting and
                reading, or a ``(connect, read)`` pair. The default allows
                two minutes for slow full-text searches. A pair is kept as
                :attr:`connect_timeout` and :attr:`timeout`; one number sets
                :attr:`timeout` and leaves :attr:`connect_timeout` ``None``.
            session: An existing :class:`requests.Session` to reuse. When
                omitted, the client creates and owns one.
            requests_per_second: Request rate; one per second by default.
                ``None`` or ``0`` means as fast as :data:`RATE_LIMIT` allows
                (250 per minute); a faster rate is an error. Every client of
                the same host in the process shares one budget.

        Raises:
            RateLimitError: If ``requests_per_second`` is faster than
                :data:`RATE_LIMIT` (``wrapkit.http.RateLimitError``).
        """  # ruff: ignore[extraneous-docstring-exception] - RateLimitError propagates from wrapkit Throttle
        connect, read = timeout if isinstance(timeout, tuple) else (None, timeout)
        super().__init__(
            # Strip a trailing slash so path joins never produce a double slash.
            base_url=base_url.rstrip("/"),
            timeout=read,
            connect_timeout=connect,
            session=session,
            requests_per_second=requests_per_second,
        )

    # -- low-level ---------------------------------------------------------

    @override
    def _throttle_key(self) -> str:
        """
        This method returns the key the throttle shares its history under.

        One throttle per host, shared by every client in the process.

        Returns:
            The base URL's ``host[:port]``, or the base URL itself when it
            has none.
        """
        return urlsplit(self.base_url).netloc or self.base_url

    @override
    def _announce(
        self,
        method: str,
        label: str,
        pairs: list[tuple[str, Any]],
        body: object = None,
    ) -> None:
        """
        This method logs a request at DEBUG: method, path and the URL-encoded query.

        Args:
            method: The HTTP method.
            label: The request's path.
            pairs: Its query parameters (the service takes no key).
            body: The request body (none: every request is a GET).
        """
        del body
        _log.debug("%s %s %s", method, label, urlencode(pairs))

    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """
        This method turns a non-success answer into the package's exception.

        Args:
            resp: The answer, after any retries.
            label: A short name of the request (the messages quote the URL).

        Raises:
            ArquivoRateLimitError: On HTTP 429.
            ArquivoNotFoundError: On HTTP 404.
            ArquivoHTTPError: On any other non-success status.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _raise_for_error
        del label
        if not resp.ok:
            _raise_for_error(resp)

    @override
    def _retry_answer(self, resp: requests.Response, attempt: int) -> float | None:
        """
        This method retries a full-text search that failed inside Arquivo.pt.

        Args:
            resp: The answer.
            attempt: The attempt that got it, starting at 1.

        Returns:
            Seconds to wait before asking again (the retry policy's), or
            ``None`` for any other answer.
        """
        if not (resp.ok and urlsplit(resp.url).path.endswith("/textsearch")):
            return None
        try:
            payload = resp.json()
        except ValueError:
            return None
        return self._policy.wait(attempt) if _search_failed(payload) else None

    def _request(
        self, path: str, params: list[tuple[str, str]] | None, label: str
    ) -> requests.Response:
        """
        This method sends one GET request through the throttle and retries.

        Args:
            path: The path under :attr:`base_url`, starting with ``/``.
            params: Query parameters, in order (repeats allowed).
            label: A short name of the request for the log.

        Returns:
            The successful response.

        Raises:
            ArquivoRateLimitError: On HTTP 429.
            ArquivoNotFoundError: On HTTP 404.
            ArquivoHTTPError: On any other non-success status.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _check
        return self._send("GET", path, params=params, label=label, log_label=path)

    def _get_json(self, path: str, params: list[tuple[str, str]], label: str) -> Any:
        """
        This method sends a GET request and decodes its JSON object.

        Args:
            path: The path under :attr:`base_url`.
            params: Query parameters, in order.
            label: A short name of the request for the log.

        Returns:
            The decoded JSON object.

        Raises:
            ArquivoResponseError: If the body is not a JSON object.
        """
        response = self._request(path, params, label)
        response.encoding = "utf-8"
        try:
            payload = response.json()
        except ValueError as exc:
            msg = f"Arquivo.pt answered {response.url} with a body that is not JSON."
            raise ArquivoResponseError(msg) from exc
        if not isinstance(payload, dict):
            msg = f"Arquivo.pt answered {response.url} with JSON that is not an object."
            raise ArquivoResponseError(msg)
        return payload

    # -- full-text search --------------------------------------------------

    def search_page(
        self,
        query: str,
        *,
        max_items: int = 50,
        offset: int = 0,
        **filters: Unpack[SearchFilters],
    ) -> dict[str, Any]:
        """
        This method runs one full-text search request and returns the decoded answer.

        Args:
            query: The search terms. ``"exact phrase"`` and ``-excluded``
                terms work; a URL does not (use :meth:`history`).
            max_items: Results asked for (``maxItems``, 1 to 500). The
                service may return a few more.
            offset: Results to skip (``offset``).
            **filters: Dates, sites, types and other filters; see
                :class:`~arquivo.models.SearchFilters`.

        Returns:
            The answer: ``estimated_nr_results``, ``next_page``,
            ``request_parameters``, ``response_items`` and so on.

        Raises:
            ValueError: If an argument is out of range.
            ArquivoResponseError: If the service's search engine did not
                answer, also after the retries.
        """
        if not str(query).strip():
            msg = "query must not be empty."
            raise ValueError(msg)
        params = [("q", str(query))]
        params += _paging(max_items, offset, TEXT_SEARCH_MAX_ITEMS)
        params += _search_params(filters)
        payload = self._get_json("/textsearch", params, "textsearch")
        if _search_failed(payload):
            msg = (
                f"The search engine of Arquivo.pt did not answer the search {query!r} "
                "(nothing found, an estimate of 0 and yet a next page); try again later."
            )
            raise ArquivoResponseError(msg)
        _log.info(
            "Full-text search %r: %d results of about %s",
            query,
            len(payload.get("response_items") or []),
            payload.get("estimated_nr_results"),
        )
        return dict(payload)

    def iter_search(
        self,
        query: str,
        *,
        page_size: int = 50,
        max_results: int = DEFAULT_MAX_RESULTS,
        offset: int = 0,
        **filters: Unpack[SearchFilters],
    ) -> Iterator[dict[str, Any]]:
        """
        This method iterates over full-text search results, page after page.

        Pages are fetched lazily, one request each. A result already seen
        (the service's pages can overlap) is skipped; results are told apart
        by ``linkToArchive``, which is asked for even when ``fields`` leaves
        it out, and is then not returned.

        With both ``from_date`` and ``to_date``, Arquivo.pt chooses the
        documents of a page first and then drops those without a capture
        between the dates, so a page can be short or empty while later pages
        hold results. The same holds for any two of a date, ``site`` and
        ``collection``. Such a search goes on over empty pages as long as the
        service names a next page. It ends, with a warning in the log, after
        1,000 places or ten pages without a new result, whichever is further.
        For a few days or less, use a large ``page_size``: far fewer requests
        reach the same results.

        Args:
            query: The search terms (see :meth:`search_page`).
            page_size: Results per request (1 to 500).
            max_results: Stop after this many results (at most
                :data:`MAX_RESULTS_CAP`).
            offset: Results to skip before the first page.
            **filters: See :class:`~arquivo.models.SearchFilters`.

        Yields:
            One decoded result item at a time.
        """
        _check_cap(max_results)
        filters = cast("SearchFilters", _options(filters, SearchFilters))
        asked = str(filters["fields"]).split(",") if "fields" in filters else []
        # Without a field list the service sends every field, the link included.
        hidden = bool(asked) and _RESULT_ID.lower() not in {f.lower() for f in asked}
        if hidden:
            filters["fields"] = [*asked, _RESULT_ID]

        def fetch(size: int, start: int) -> tuple[list[dict[str, Any]], bool]:
            payload = self.search_page(query, max_items=size, offset=start, **filters)
            return _items(payload, "response_items"), bool(payload.get("next_page"))

        def key(item: dict[str, Any]) -> object:
            # A result without the link is told apart by all it holds.
            return item.get(_RESULT_ID) or json.dumps(item, sort_keys=True)

        gap = max(_GAP_PLACES, _GAP_PAGES * page_size) if _drops_results(filters) else 0
        for item in _paginate(fetch, page_size, max_results, offset, key, gap):
            if hidden:
                item.pop(_RESULT_ID, None)
            yield item

    @overload
    def search(
        self,
        query: str,
        *,
        max_items: int = ...,
        offset: int = ...,
        all_pages: bool = ...,
        max_results: int = ...,
        as_polars: Literal[False] = ...,
        **filters: Unpack[SearchFilters],
    ) -> pd.DataFrame: ...

    @overload
    def search(
        self,
        query: str,
        *,
        max_items: int = ...,
        offset: int = ...,
        all_pages: bool = ...,
        max_results: int = ...,
        as_polars: Literal[True],
        **filters: Unpack[SearchFilters],
    ) -> pl.DataFrame: ...

    def search(
        self,
        query: str,
        *,
        max_items: int = 50,
        offset: int = 0,
        all_pages: bool = False,
        max_results: int = DEFAULT_MAX_RESULTS,
        as_polars: bool = False,
        **filters: Unpack[SearchFilters],
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method searches the full text of the archive.

        Args:
            query: The search terms. ``"exact phrase"`` and ``-excluded``
                terms work.
            max_items: Results per request (``maxItems``, 1 to 500).
            offset: Results to skip.
            all_pages: Follow the pages until ``max_results`` results or the
                last page, with ``max_items`` results per request (see
                :meth:`iter_search` for searches between two dates).
            max_results: The cap for ``all_pages`` (at most
                :data:`MAX_RESULTS_CAP`).
            as_polars: Return a :class:`polars.DataFrame` (needs the
                ``polars`` extra).
            **filters: ``from_date``, ``to_date``, ``site``, ``doc_type``,
                ``collection``, ``title``, ``language``, dedup options and
                ``fields``; see :class:`~arquivo.models.SearchFilters`.

        Returns:
            One row per result (with both dates, one page can hold far fewer
            than ``max_items``, or none, though later pages have results):
            ``datetime`` (the capture time, UTC, parsed
            from ``tstamp``) and then the service's fields as sent
            (``title``, ``originalURL``, ``linkToArchive``, ``tstamp``,
            ``digest``, ``mimeType``, the ``linkTo...`` links, ``snippet``
            with its ``<em>`` highlights, ``collection``).
        """
        if all_pages:
            items = list(
                self.iter_search(
                    query,
                    page_size=max_items,
                    max_results=max_results,
                    offset=offset,
                    **filters,
                )
            )
        else:
            payload = self.search_page(
                query, max_items=max_items, offset=offset, **filters
            )
            items = _items(payload, "response_items")
        frame = _search_frame(items)
        return _to_polars(frame, "arquivo-client") if as_polars else frame

    # -- metadata ------------------------------------------------------------

    def metadata_raw(self, url: str, timestamp: DateLike) -> dict[str, Any]:
        """
        This method looks up the metadata of one capture and returns the decoded item.

        Args:
            url: The archived URL.
            timestamp: The capture's exact 14-digit timestamp.

        Returns:
            The item: the search fields plus ``contentLength``,
            ``statusCode``, ``fileName`` and ``offset``.

        Raises:
            ArquivoNotFoundError: If there is no capture of ``url`` at exactly
                ``timestamp`` (the service answers with no items).
        """
        stamp = api_timestamp(timestamp)
        payload = self._get_json(
            "/textsearch", [("metadata", f"{url}/{stamp}")], "metadata"
        )
        items = _items(payload, "response_items")
        if not items:
            msg = (
                f"no capture of {url} at {stamp} (metadata needs the exact "
                "14-digit timestamp; see history())"
            )
            raise ArquivoNotFoundError(404, f"{self.base_url}/textsearch", msg)
        return items[0]

    @overload
    def metadata(
        self, url: str, timestamp: DateLike, *, as_polars: Literal[False] = ...
    ) -> pd.DataFrame: ...

    @overload
    def metadata(
        self, url: str, timestamp: DateLike, *, as_polars: Literal[True]
    ) -> pl.DataFrame: ...

    def metadata(
        self, url: str, timestamp: DateLike, *, as_polars: bool = False
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method looks up the metadata of one capture as a one-row frame.

        Args:
            url: The archived URL.
            timestamp: The capture's exact 14-digit timestamp.
            as_polars: Return a :class:`polars.DataFrame`.

        Returns:
            The columns of :meth:`search` plus ``contentLength``,
            ``statusCode``, ``fileName`` (the ARC/WARC file) and ``offset``.
        """
        frame = _search_frame([self.metadata_raw(url, timestamp)])
        return _to_polars(frame, "arquivo-client") if as_polars else frame

    # -- CDX history -------------------------------------------------------

    def history_raw(
        self,
        url: str,
        *,
        limit: int = DEFAULT_MAX_RESULTS,
        **options: Unpack[HistoryFilters],
    ) -> list[dict[str, Any]]:
        """
        This method fetches the CDX records of a URL and returns them decoded.

        Args:
            url: The URL (or prefix, host or domain with ``match_type``).
            limit: Most index lines returned (1 to 100,000; 1,000 by
                default). A warning in the log says when the answer is as
                long as that.
            **options: See :class:`~arquivo.models.HistoryFilters`.

        Returns:
            One dict per index line, oldest first unless ``sort`` says
            otherwise; an empty list when there is none. A capture held in
            several archive files has several lines.

        Raises:
            ValueError: If ``limit`` is out of range.
            ArquivoResponseError: If a line is not a JSON object.
        """
        if not 1 <= limit <= CDX_MAX_LIMIT:
            msg = f"limit must be between 1 and {CDX_MAX_LIMIT}, got {limit!r}."
            raise ValueError(msg)
        params = [("url", str(url)), ("output", "json"), ("limit", str(limit))]
        params += _history_params(options)
        response = self._request("/wayback/cdx", params, "cdx")
        response.encoding = "utf-8"
        records: list[dict[str, Any]] = []
        for line in response.text.splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError as exc:
                msg = f"Arquivo.pt CDX answered a line that is not JSON: {line[:80]!r}"
                raise ArquivoResponseError(msg) from exc
            if not isinstance(record, dict):
                msg = f"Arquivo.pt CDX answered a line that is not an object: {line[:80]!r}"
                raise ArquivoResponseError(msg)
            records.append(record)
        _log.info("CDX %s: %d captures", url, len(records))
        if len(records) >= limit:
            _log.warning(
                "CDX %s: the answer reached the limit of %d lines, so there may be "
                "more captures. Raise limit (up to %d) or narrow the dates.",
                url,
                limit,
                CDX_MAX_LIMIT,
            )
        several = options.get("match_type", "exact") != "exact"
        if "collapse_time" in options and (
            several or str(url).startswith("*.") or str(url).endswith("*")
        ):
            _log.warning(
                "CDX %s: collapse_time compares each line with the one before it "
                "whatever its URL, so whole URLs can be missing.",
                url,
            )
        return records

    @overload
    def history(
        self,
        url: str,
        *,
        limit: int = ...,
        as_polars: Literal[False] = ...,
        **options: Unpack[HistoryFilters],
    ) -> pd.DataFrame: ...

    @overload
    def history(
        self,
        url: str,
        *,
        limit: int = ...,
        as_polars: Literal[True],
        **options: Unpack[HistoryFilters],
    ) -> pl.DataFrame: ...

    def history(
        self,
        url: str,
        *,
        limit: int = DEFAULT_MAX_RESULTS,
        as_polars: bool = False,
        **options: Unpack[HistoryFilters],
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method lists the captures of a URL from the CDX index.

        Args:
            url: The URL, such as ``"bportugal.pt"`` or
                ``"https://www.bportugal.pt/page"``; with
                ``match_type="prefix"``, ``"host"`` or ``"domain"``, a prefix,
                host or domain.
            limit: Most index lines returned (1 to 100,000; 1,000 by
                default). A warning in the log says when the answer is as
                long as that, so there may be more captures.
            as_polars: Return a :class:`polars.DataFrame`.
            **options: ``match_type``, ``from_date``, ``to_date``,
                ``filters``, ``collapse_time``, ``sort`` and ``closest``;
                see :class:`~arquivo.models.HistoryFilters`.

        Returns:
            One row per line of the index: ``datetime`` (UTC, parsed from
            ``timestamp``), then ``urlkey``, ``timestamp`` (the text
            the replay and metadata calls take, 14 digits or, for some old
            captures, fewer), ``url``, ``mime``,
            ``status``, ``length`` and ``offset`` (nullable integers),
            ``digest``, ``filename``, ``collection``, ``source`` and
            ``source-coll``. The index has a line for each archive file that
            holds a capture, so an old capture can have two rows or more,
            which differ in ``filename`` and ``offset``; count captures after
            ``drop_duplicates(["url", "timestamp", "digest"])``.
        """
        frame = _frame(
            self.history_raw(url, limit=limit, **options),
            CDX_COLUMNS,
            {"datetime": "timestamp"},
        )
        return _to_polars(frame, "arquivo-client") if as_polars else frame

    # -- image search --------------------------------------------------------

    def images_page(
        self,
        query: str,
        *,
        max_items: int = 50,
        offset: int = 0,
        **filters: Unpack[ImageFilters],
    ) -> dict[str, Any]:
        """
        This method runs one image search request and returns the decoded answer.

        Args:
            query: The search terms.
            max_items: Results asked for (``maxItems``, 1 to 200).
            offset: Results to skip.
            **filters: See :class:`~arquivo.models.ImageFilters`.

        Returns:
            The answer: ``totalItems``, ``numberOfResponseItems``,
            ``nextPage``, ``responseItems`` and so on.

        Raises:
            ValueError: If an argument is out of range.
        """
        if not str(query).strip():
            msg = "query must not be empty."
            raise ValueError(msg)
        params = [("q", str(query))]
        params += _paging(max_items, offset, IMAGE_SEARCH_MAX_ITEMS)
        params += _image_params(filters)
        payload = self._get_json("/imagesearch", params, "imagesearch")
        _log.info(
            "Image search %r: %d results of %s",
            query,
            len(payload.get("responseItems") or []),
            payload.get("totalItems"),
        )
        return dict(payload)

    def iter_images(
        self,
        query: str,
        *,
        page_size: int = 50,
        max_results: int = DEFAULT_MAX_RESULTS,
        offset: int = 0,
        **filters: Unpack[ImageFilters],
    ) -> Iterator[dict[str, Any]]:
        """
        This method iterates over image search results, page after page.

        Args:
            query: The search terms.
            page_size: Results per request (1 to 200).
            max_results: Stop after this many results (at most
                :data:`MAX_RESULTS_CAP`).
            offset: Results to skip before the first page.
            **filters: See :class:`~arquivo.models.ImageFilters`.

        Yields:
            One decoded result item at a time.
        """
        _check_cap(max_results)
        filters = cast("ImageFilters", _options(filters, ImageFilters))

        def fetch(size: int, start: int) -> tuple[list[dict[str, Any]], bool]:
            payload = self.images_page(query, max_items=size, offset=start, **filters)
            return _items(payload, "responseItems"), bool(payload.get("nextPage"))

        def key(item: dict[str, Any]) -> object:
            return (item.get("imgLinkToArchive"), item.get("pageLinkToArchive"))

        yield from _paginate(fetch, page_size, max_results, offset, key)

    @overload
    def images(
        self,
        query: str,
        *,
        max_items: int = ...,
        offset: int = ...,
        all_pages: bool = ...,
        max_results: int = ...,
        as_polars: Literal[False] = ...,
        **filters: Unpack[ImageFilters],
    ) -> pd.DataFrame: ...

    @overload
    def images(
        self,
        query: str,
        *,
        max_items: int = ...,
        offset: int = ...,
        all_pages: bool = ...,
        max_results: int = ...,
        as_polars: Literal[True],
        **filters: Unpack[ImageFilters],
    ) -> pl.DataFrame: ...

    def images(
        self,
        query: str,
        *,
        max_items: int = 50,
        offset: int = 0,
        all_pages: bool = False,
        max_results: int = DEFAULT_MAX_RESULTS,
        as_polars: bool = False,
        **filters: Unpack[ImageFilters],
    ) -> pd.DataFrame | pl.DataFrame:
        """
        This method searches the archived images.

        Args:
            query: The search terms.
            max_items: Results per request (``maxItems``, 1 to 200).
            offset: Results to skip.
            all_pages: Follow the pages until ``max_results`` results or the
                last page.
            max_results: The cap for ``all_pages`` (at most
                :data:`MAX_RESULTS_CAP`).
            as_polars: Return a :class:`polars.DataFrame`.
            **filters: ``from_date``, ``to_date``, ``site``, ``image_type``,
                ``size``, ``collection`` and ``safe_search``; see
                :class:`~arquivo.models.ImageFilters`.

        Returns:
            One row per image: ``img_datetime`` and ``page_datetime`` (UTC,
            parsed from ``imgTstamp`` and ``pageTstamp``), then the service's
            fields (``imgSrc``, ``imgWidth``, ``imgHeight``, ``imgTitle``,
            ``imgAlt``, ``imgCaption``, ``imgMimeType``, ``imgLinkToArchive``,
            ``imgDigest``, ``pageURL``, ``pageTitle``, ``pageLinkToArchive``,
            ``collection``, ...). List fields are joined with ``" | "``.
        """
        if all_pages:
            items = list(
                self.iter_images(
                    query,
                    page_size=max_items,
                    max_results=max_results,
                    offset=offset,
                    **filters,
                )
            )
        else:
            payload = self.images_page(
                query, max_items=max_items, offset=offset, **filters
            )
            items = _items(payload, "responseItems")
        frame = _frame(
            [_join_lists(item) for item in items],
            IMAGE_COLUMNS,
            {"img_datetime": "imgTstamp", "page_datetime": "pageTstamp"},
        )
        return _to_polars(frame, "arquivo-client") if as_polars else frame

    # -- archived pages and text -------------------------------------------

    def page(
        self, url: str, timestamp: DateLike, *, original: bool = True
    ) -> ArchivedPage:
        """
        This method fetches an archived capture of a URL.

        The replay service redirects to the capture closest to ``timestamp``,
        so a partial timestamp (``2000``) works; the capture served is in
        :attr:`ArchivedPage.timestamp`.

        Args:
            url: The archived URL.
            timestamp: The capture's timestamp, or a prefix of it.
            original: ``True`` (default) for the bytes as archived
                (``{timestamp}id_``); ``False`` for the replay, with links
                rewritten to point into the archive.

        Returns:
            The capture: its bytes, headers, timestamp and URLs.
        """
        stamp = api_timestamp(timestamp)
        modifier = "id_" if original else ""
        response = self._request(
            f"/noFrame/replay/{stamp}{modifier}/{url}", None, "replay"
        )
        served, archived = stamp, url
        # The archived URL runs to the end of the address, its own query included.
        if match := _REPLAY_PATH.search(response.url.partition("#")[0]):
            served, archived = match.group(1), match.group(2)
        _log.info(
            "Fetched %s at %s (%d bytes)", archived, served, len(response.content)
        )
        return ArchivedPage(
            url=url,
            requested_timestamp=stamp,
            timestamp=served,
            archive_url=response.url,
            original_url=archived,
            content=response.content,
            content_type=response.headers.get("Content-Type"),
            memento_datetime=ArchivedPage.parse_memento_datetime(
                response.headers.get("Memento-Datetime")
            ),
        )

    def extracted_text(self, url: str, timestamp: DateLike) -> str:
        """
        This method fetches the text Arquivo.pt extracted from a capture.

        Args:
            url: The archived URL.
            timestamp: The capture's exact 14-digit timestamp.

        Returns:
            The plain text.

        Raises:
            ArquivoNotFoundError: If there is no such capture or no text was
                extracted from it.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _request
        stamp = api_timestamp(timestamp)
        response = self._request(
            "/textextracted", [("m", f"{url}/{stamp}")], "textextracted"
        )
        response.encoding = "utf-8"
        _log.info(
            "Extracted text of %s at %s: %d characters", url, stamp, len(response.text)
        )
        return response.text

    # -- writers -----------------------------------------------------------

    @staticmethod
    def write(
        frame: pd.DataFrame | pl.DataFrame,
        path: str | Path,
        fmt: FrameFormat | None = None,
    ) -> Path:
        """
        This method writes a result frame to a file, by extension or ``fmt``.

        Args:
            frame: A frame this client returned (pandas or polars).
            path: The destination; ``.csv``, ``.xlsx``, ``.parquet`` or
                ``.json`` choose the format. Its folder must exist.
            fmt: ``"csv"``, ``"excel"``, ``"parquet"`` or ``"json"`` to
                override the extension.

        Returns:
            The path written.
        """
        if isinstance(frame, pd.DataFrame):
            data = frame
        else:
            data = frame.to_pandas()
            for name, dtype in frame.schema.items():
                # polars turns whole numbers with a gap into decimals (200.0).
                if dtype.is_integer() and frame[name].null_count():
                    data[name] = pd.array(frame[name].to_list(), dtype="Int64")
        written = write_frame(data, path, fmt)
        _log.info("Wrote %d rows to %s", len(data), written)
        return written

    @classmethod
    def to_csv(cls, frame: pd.DataFrame | pl.DataFrame, path: str | Path) -> Path:
        """
        This method writes a result frame to a CSV file.

        Args:
            frame: A frame this client returned.
            path: The destination.

        Returns:
            The path written.
        """
        return cls.write(frame, path, "csv")

    @classmethod
    def to_excel(cls, frame: pd.DataFrame | pl.DataFrame, path: str | Path) -> Path:
        """
        This method writes a result frame to an Excel workbook (sheet ``data``).

        Time zones are dropped (Excel has none); the times stay UTC.

        Args:
            frame: A frame this client returned.
            path: The destination ``.xlsx``.

        Returns:
            The path written.
        """
        return cls.write(frame, path, "excel")

    @classmethod
    def to_parquet(cls, frame: pd.DataFrame | pl.DataFrame, path: str | Path) -> Path:
        """
        This method writes a result frame to a Parquet file.

        Args:
            frame: A frame this client returned.
            path: The destination ``.parquet``.

        Returns:
            The path written.
        """
        return cls.write(frame, path, "parquet")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _raise_for_error(response: requests.Response) -> None:
    """
    This function turns a non-success answer into the package's exception.

    The search and text services answer errors with a JSON body
    (``message``, ``httpStatus``, ``timestamp``); replay and CDX may answer
    with an HTML page.

    Args:
        response: The failed response.

    Raises:
        ArquivoRateLimitError: On HTTP 429.
        ArquivoNotFoundError: On HTTP 404.
        ArquivoHTTPError: Otherwise.
    """
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("message"):
        detail = str(body["message"])
    else:
        # An HTML error page: keep a short slice, the rest is noise.
        detail = " ".join(re.sub(r"<[^>]+>", " ", response.text).split())[
            :_DETAIL_CHARS
        ]
    status = response.status_code
    if status == requests.codes.too_many_requests:
        detail = (
            "too many requests; slow down (Arquivo.pt permanently blocks IP "
            "addresses that exceed its limits)"
        )
        raise ArquivoRateLimitError(status, response.url, detail)
    if status == requests.codes.not_found:
        raise ArquivoNotFoundError(status, response.url, detail)
    raise ArquivoHTTPError(status, response.url, detail)


def _names(value: Names, option: str) -> str:
    """
    This function joins one name or several into the comma-separated list the API takes.

    Spaces around a name are dropped: the image search would take the second
    of ``a.pt, b.pt`` for a site whose name starts with a space.

    Args:
        value: A name, a comma-separated string, or several of them.
        option: The option's name, for the message.

    Returns:
        The comma-separated text.

    Raises:
        ValueError: If there is no name; the service would then drop the
            filter and send everything.
    """
    given = [value] if isinstance(value, str) else value
    names = [name.strip() for text in given for name in str(text).split(",")]
    joined = ",".join(name for name in names if name)
    if not joined:
        msg = f"{option} needs at least one name, got {value!r}; leave it out for all."
        raise ValueError(msg)
    return joined


def _options(given: Mapping[str, Any], known: type) -> dict[str, Any]:
    """
    This function checks the names of the options given and joins the lists among them.

    Python does not check the names of ``**filters`` when it runs, so a
    misspelt one would go unnoticed and its filter would not be applied.

    Args:
        given: The options given.
        known: The ``TypedDict`` with the options of the method.

    Returns:
        The options, each list as comma-separated text (so names that can be
        read only once, from a generator, hold for every page).

    Raises:
        ValueError: If an option is not one of ``known``.
    """
    if unknown := sorted(given.keys() - known.__annotations__.keys()):
        msg = (
            f"unknown option {', '.join(map(repr, unknown))}; besides its own "
            f"arguments this method takes {', '.join(known.__annotations__)}."
        )
        raise ValueError(msg)
    return {
        name: _names(value, name) if name in _LIST_OPTIONS else value
        for name, value in given.items()
    }


def _paging(max_items: int, offset: int, most: int) -> list[tuple[str, str]]:
    """
    This function validates and builds the ``maxItems`` and ``offset`` parameters.

    Args:
        max_items: Results per page.
        offset: Results to skip.
        most: The service's ``maxItems`` ceiling.

    Returns:
        The two parameters.

    Raises:
        ValueError: If either is out of range.
    """
    if isinstance(max_items, bool) or not 1 <= max_items <= most:
        msg = f"max_items must be between 1 and {most}, got {max_items!r}."
        raise ValueError(msg)
    if isinstance(offset, bool) or offset < 0:
        msg = f"offset must be zero or more, got {offset!r}."
        raise ValueError(msg)
    return [("maxItems", str(max_items)), ("offset", str(offset))]


def _image_stamp(value: DateLike, *, end: bool = False) -> str:
    """
    This function converts a date into the timestamp the image search reads as meant.

    The image search reads a year or a full 14-digit timestamp. To any other
    length it adds the start or the end of a *year*: ``to=201506`` would end
    on 13 June and ``to=20150630`` on 3 July. A month, day, hour or minute is
    therefore completed here.

    Args:
        value: The date.
        end: ``True`` for the end of the period ``value`` names, ``False``
            for its start.

    Returns:
        The timestamp: a year, or 14 digits.
    """
    stamp = api_timestamp(value)
    if len(stamp) in {4, 14}:
        return stamp
    if not end:
        return stamp + _START[len(stamp) :]
    if len(stamp) == len("YYYYMM"):
        days = calendar.monthrange(int(stamp[:4]), int(stamp[4:]))[1]
        stamp += str(days)
    return stamp + "YYYYMMDD235959"[len(stamp) :]


def _search_params(filters: SearchFilters) -> list[tuple[str, str]]:
    """
    This function builds the full-text search filter parameters.

    Args:
        filters: The filters given.

    Returns:
        The query parameters, in a fixed order.
    """
    # A plain dict: the loops below look keys up by name.
    given = _options(filters, SearchFilters)
    params: list[tuple[str, str]] = []
    if "from_date" in given:
        params.append(("from", api_timestamp(given["from_date"])))
    if "to_date" in given:
        params.append(("to", api_timestamp(given["to_date"])))
    for key, name in (
        ("site", "siteSearch"),
        ("doc_type", "type"),
        ("collection", "collection"),
        ("fields", "fields"),
        ("title", "titleSearch"),
        ("language", "language"),
        ("min_language_confidence", "minLanguageConfidence"),
        ("dedup_value", "dedupValue"),
        ("dedup_field", "dedupField"),
        ("snippet_max_length", "snippetMaxLength"),
    ):
        if key in given:
            params.append((name, str(given[key])))
    return params


def _image_params(filters: ImageFilters) -> list[tuple[str, str]]:
    """
    This function builds the image search filter parameters.

    Args:
        filters: The filters given.

    Returns:
        The query parameters, in a fixed order.
    """
    given = _options(filters, ImageFilters)
    params: list[tuple[str, str]] = []
    if "from_date" in given:
        params.append(("from", _image_stamp(given["from_date"])))
    if "to_date" in given:
        params.append(("to", _image_stamp(given["to_date"], end=True)))
    if "site" in given:
        params.append(("siteSearch", given["site"]))
    if "image_type" in given:
        params.append(("type", given["image_type"]))
    if "size" in given:
        params.append(("size", str(given["size"])))
    if "collection" in given:
        params.append(("collection", given["collection"]))
    if "safe_search" in given:
        params.append(("safeSearch", "on" if given["safe_search"] else "off"))
    return params


def _history_params(options: HistoryFilters) -> list[tuple[str, str]]:
    """
    This function builds the CDX option parameters.

    Args:
        options: The options given.

    Returns:
        The query parameters; one ``filter`` per filter.
    """
    _options(options, HistoryFilters)  # refuses unknown names
    params: list[tuple[str, str]] = []
    if "match_type" in options:
        params.append(("matchType", str(options["match_type"])))
    if "from_date" in options:
        params.append(("from", api_timestamp(options["from_date"])))
    if "to_date" in options:
        params.append(("to", api_timestamp(options["to_date"])))
    if "filters" in options:
        wanted = options["filters"]
        expressions = [wanted] if isinstance(wanted, str) else list(wanted)
        params.extend(("filter", str(e)) for e in expressions)
    if "collapse_time" in options:
        params.append(("collapseTime", str(options["collapse_time"])))
    if "sort" in options:
        params.append(("sort", str(options["sort"])))
    if "closest" in options:
        params.append(("closest", api_timestamp(options["closest"])))
    return params


def _search_failed(payload: object) -> bool:
    """
    This function tells a full-text search that failed inside Arquivo.pt from one that found nothing.

    When its search engine does not answer, the service still replies HTTP
    200, with no results and an estimate of 0, but it names a next page. A
    search that finds nothing has no next page.

    Args:
        payload: The decoded answer.

    Returns:
        ``True`` for a failed search.
    """
    return (
        isinstance(payload, dict)
        and payload.get("estimated_nr_results") == 0
        and not payload.get("response_items")
        and bool(payload.get("next_page"))
    )


def _items(payload: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """
    This function returns the result items of a search answer.

    Args:
        payload: The decoded answer.
        key: ``response_items`` or ``responseItems``.

    Returns:
        The items (an empty list when the key is missing or null).

    Raises:
        ArquivoResponseError: If the items are not a list of objects.
    """
    items = payload.get(key) or []
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        msg = f"Arquivo.pt answered {key} that is not a list of objects."
        raise ArquivoResponseError(msg)
    return items


def _check_cap(max_results: int) -> None:
    """
    This function checks ``max_results`` against :data:`MAX_RESULTS_CAP`.

    Args:
        max_results: The cap asked for.

    Raises:
        ValueError: If it is not between 1 and the hard cap.
    """
    if isinstance(max_results, bool) or not 1 <= max_results <= MAX_RESULTS_CAP:
        msg = (
            f"max_results must be between 1 and {MAX_RESULTS_CAP}, got {max_results!r}."
        )
        raise ValueError(msg)


def _drops_results(filters: SearchFilters) -> bool:
    """
    This function tells whether the service may leave results out of a page.

    A document holds every capture with the same content. The service chooses
    documents by each filter on its own, then drops those without a single
    capture that meets all of them. One bound alone drops nothing; two dates
    drop every document captured before and after them but not between
    (https://github.com/arquivo/pwa-technologies/issues/1659).

    Args:
        filters: The filters given.

    Returns:
        ``True`` if two or more filters apply to the capture.
    """
    names = ("from_date", "to_date", "site", "collection")
    return sum(name in filters for name in names) > 1


def _paginate(
    fetch: Callable[[int, int], tuple[list[dict[str, Any]], bool]],
    page_size: int,
    max_results: int,
    offset: int,
    key: Callable[[dict[str, Any]], object],
    gap: int = 0,
) -> Iterator[dict[str, Any]]:
    """
    This function yields results page after page, skipping repeats.

    Each page asks for ``page_size`` results at the running offset, which
    grows by ``page_size``. The service can return more results than asked
    and its pages can overlap, so a result whose ``key`` was already seen is
    skipped. Paging stops at ``max_results``, when the service names no next
    page, or at a page with nothing new (an empty one included). With ``gap``
    it goes on over such pages for that many places, then stops with a
    warning.

    Args:
        fetch: Gets ``(items, has_next)`` for a page size and offset.
        page_size: Results per request.
        max_results: Most results yielded.
        offset: The first offset.
        key: Identifies a result.
        gap: Places without a new result to go through before stopping.

    Yields:
        The results, in the service's order.
    """
    seen: set[object] = set()
    count = 0
    start = offset
    passed = 0  # places since the last new result
    while True:
        items, has_next = fetch(page_size, start)
        start += page_size
        passed += page_size
        for item in items:
            ident = key(item)
            if ident in seen:
                continue
            seen.add(ident)
            passed = 0
            count += 1
            yield item
            if count >= max_results:
                return
        if not has_next or (passed and not gap):
            return
        if passed and passed >= gap:
            _log.warning(
                "Stopped after %d results: nothing new in the last %d places, "
                "though Arquivo.pt names a next page. To look further, ask "
                "again with offset=%d.",
                count,
                passed,
                start,
            )
            return


def _join_lists(item: dict[str, Any]) -> dict[str, Any]:
    """
    This function joins the list values of an image result into text.

    Args:
        item: One image result.

    Returns:
        A copy with every list joined by :data:`LIST_SEPARATOR`.
    """
    return {
        k: LIST_SEPARATOR.join(str(v) for v in value)
        if isinstance(value, list)
        else value
        for k, value in item.items()
    }


def _parse_stamps(values: pd.Series) -> pd.Series:
    """
    This function parses timestamps into UTC datetimes.

    Some old captures have fewer than 14 digits (``200011181019``, without
    the seconds). They are read to the precision given, as in
    :attr:`ArchivedPage.captured_at`: the parts not given are the first of
    their kind.

    Args:
        values: The timestamps as text (missing or malformed ones allowed).

    Returns:
        ``datetime64[ns, UTC]`` values, ``NaT`` where a timestamp is missing
        or malformed.
    """

    def complete(stamp: str) -> str | None:
        # No part of a timestamp is one digit long: 13 digits are a fault.
        readable = stamp.isdigit() and len(stamp) in {4, 6, 8, 10, 12, 14}
        return stamp + _START[len(stamp) :] if readable else None

    full = values.astype("string").map(complete, na_action="ignore")
    return pd.to_datetime(
        full, format="%Y%m%d%H%M%S", utc=True, errors="coerce"
    ).astype("datetime64[ns, UTC]")


def _frame(
    items: list[dict[str, Any]],
    columns: tuple[str, ...],
    stamps: dict[str, str],
) -> pd.DataFrame:
    """
    This function builds a result frame: parsed datetimes first, then the raw fields.

    Known fields come in ``columns`` order, then any others the service sent.
    An empty result has every known column. Integer fields become nullable
    ``Int64`` (a CDX ``-`` becomes ``<NA>``); the timestamps stay as text.

    Args:
        items: The decoded results.
        columns: The known fields, in order.
        stamps: New datetime column name to the timestamp field it parses.

    Returns:
        The frame.
    """
    raw = pd.DataFrame(items)
    if raw.empty:
        raw = pd.DataFrame({c: pd.Series(dtype="object") for c in columns})
    order = [c for c in columns if c in raw.columns]
    order += [c for c in raw.columns if c not in order]
    raw = raw[order]
    for name in order:
        if name in _INTEGER_FIELDS:
            raw[name] = pd.to_numeric(raw[name], errors="coerce").astype("Int64")
    parsed = {
        new: _parse_stamps(raw[field])
        for new, field in stamps.items()
        if field in raw.columns
    }
    return pd.concat([pd.DataFrame(parsed, index=raw.index), raw], axis=1)


def _search_frame(items: list[dict[str, Any]]) -> pd.DataFrame:
    """
    This function builds the full-text search (and metadata) frame.

    Args:
        items: The decoded results.

    Returns:
        The frame (see :meth:`ArquivoClient.search`).
    """
    return _frame(items, SEARCH_COLUMNS, {"datetime": "tstamp"})
