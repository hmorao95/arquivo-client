"""
This module provides the command-line interface for the :mod:`arquivo` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns the :class:`ArquivoCLI`
class into a CLI: each public method becomes a subcommand and its parameters
become flags. ``--log-level``, ``--log-file`` and ``--requests-per-second``
are constructor flags shared by every subcommand.

Tables (search, history, images, metadata) print as CSV, or go to a file with
``--out`` (CSV, Excel, Parquet or JSON, by extension). A bare file name such as
``results.csv`` is written under ``outputs/``.

Examples:
    Full-text search, between two years, to a file::

        arquivo search "banco de portugal" --from-date 2000 --to-date 2005 --max-items 20 --out results.csv

    The captures of a URL, and image search::

        arquivo history bportugal.pt --to-date 2001
        arquivo images lisboa --max-items 10

    One capture: its metadata, its extracted text, the page itself::

        arquivo metadata https://bportugal.pt/ 20000511203001
        arquivo text https://bportugal.pt/ 20000511203001
        arquivo page https://bportugal.pt/ 20000511203001 --out page.html
"""

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For telling redirected text streams
import sys  # For the standard streams
from pathlib import Path  # For the output file paths
from typing import Any  # For loose flag values

import requests  # For catching request errors as expected failures
from wrapkit.cli import (
    resolve_out,  # For resolving output paths
    run,  # For the shared Fire runner
    set_parse_fns,  # For keeping text arguments as text
)
from wrapkit.log import (
    configure_logging,  # For the CLI's logging set-up
    package_logger,  # For the package logger
)

from arquivo.client import (
    DEFAULT_MAX_RESULTS,  # For the default result count
    DEFAULT_REQUESTS_PER_SECOND,  # For the default request rate
    ArquivoClient,  # For the client the commands build
)
from arquivo.exceptions import ArquivoError  # For the package's errors

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("arquivo")

# Marks the handlers the CLI installs, so reconfiguring replaces them instead of
# stacking duplicates.
_CLI_HANDLER_FLAG = "_arquivo_cli_handler"

# Boolean flags, pinned to ``True`` so a bare flag works in any position
# (``arquivo search --all-pages lisboa``).
_BOOL_FLAGS = ("all_pages", "unsafe", "replay")

# Parameters taken as typed, never parsed by Fire: a query such as
# ``lisboa, porto`` would otherwise become a tuple and ``2000`` an int, and a
# timestamp such as ``20000511203001`` must stay text.
_TEXT_PARAMS = (
    "query",
    "url",
    "timestamp",
    "from_date",
    "to_date",
    "site",
    "doc_type",
    "image_type",
    "collection",
    "language",
    "cdx_filter",
    "out",
)


def _number(value: Any, flag: str) -> int:
    """
    This function validates a whole-number flag.

    Args:
        value: What Fire parsed.
        flag: The flag's name, for the message.

    Returns:
        The number.

    Raises:
        ValueError: If ``value`` is not a whole number.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    msg = f"--{flag} must be a whole number, got {value!r}."
    raise ValueError(msg)


def _options(**values: Any) -> dict[str, Any]:
    """
    This function keeps only the options that were given.

    Args:
        **values: Option name to value (``None`` when not given).

    Returns:
        The given options.
    """
    return {k: v for k, v in values.items() if v is not None}


class ArquivoCLI:
    """This class searches and reads Arquivo.pt, the Portuguese web archive, from the command line."""

    def __init__(
        self,
        log_level: str = "WARNING",
        log_file: str | None = None,
        requests_per_second: float | None = DEFAULT_REQUESTS_PER_SECOND,
    ) -> None:
        """
        This method captures options shared by every subcommand and sets up logging.

        Args:
            log_level: Console log threshold: ``DEBUG``, ``INFO``, ``WARNING``
                (default, quiet) or ``ERROR``. Log lines go to stderr, so
                command output on stdout stays clean.
            log_file: Append a full DEBUG log with timestamps to this file.
            requests_per_second: Request rate; one per second by default, at
                most 250 per minute (Arquivo.pt's published limit).
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        # Stored privately so Fire does not expose it as its own subcommand.
        self._requests_per_second = requests_per_second

    def _client(self) -> ArquivoClient:
        """
        This method builds a client configured with the shared options.

        Returns:
            A new :class:`ArquivoClient`.
        """
        return ArquivoClient(requests_per_second=self._requests_per_second)

    @staticmethod
    def _emit(frame: Any, out: str | None) -> str:
        """
        This method returns a frame as CSV text, or writes it to ``out``.

        Args:
            frame: The result frame.
            out: A destination path, or ``None`` for CSV text.

        Returns:
            The CSV text, or a status line naming the file written.
        """
        if out is None:
            # Windows turns each \n into its own line end, and Fire prints the last.
            return str(frame.to_csv(index=False, lineterminator="\n")).removesuffix(
                "\n"
            )
        path = ArquivoClient.write(frame, resolve_out(out))
        return f"Wrote {len(frame)} rows to {path}"

    def search(  # ruff: ignore[too-many-parameters] - one flag per search option
        self,
        query: str,
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        site: str | None = None,
        doc_type: str | None = None,
        collection: str | None = None,
        language: str | None = None,
        max_items: int = 50,
        offset: int = 0,
        all_pages: bool = False,
        max_results: int = DEFAULT_MAX_RESULTS,
        out: str | None = None,
    ) -> str:
        """
        This method searches the full text of the archive.

        Args:
            query: The search terms (quote a phrase: ``'"banco de portugal"'``).
            from_date: Earliest capture (``2000``, ``20000511``, ...).
            to_date: Latest capture; a year keeps all of that year.
            site: Comma-separated sites (``bportugal.pt``, ``*.gov.pt``).
            doc_type: Comma-separated types (``pdf``, ``html``, a MIME type).
            collection: Comma-separated collection identifiers.
            language: A two-letter language code (``pt``, ``en``).
            max_items: Results per request (1 to 500).
            offset: Results to skip.
            all_pages: Follow the pages, up to ``--max-results``.
            max_results: The cap for ``--all-pages`` (at most 10,000).
            out: Write to this file (``.csv``, ``.xlsx``, ``.parquet``,
                ``.json``) instead of printing CSV.

        Returns:
            The results as CSV text, or a status line.
        """
        filters = _options(
            from_date=from_date,
            to_date=to_date,
            site=site,
            doc_type=doc_type,
            collection=collection,
            language=language,
        )
        with self._client() as client:
            frame = client.search(
                query,
                max_items=_number(max_items, "max-items"),
                offset=_number(offset, "offset"),
                all_pages=bool(all_pages),
                max_results=_number(max_results, "max-results"),
                **filters,
            )
        return self._emit(frame, out)

    def history(  # ruff: ignore[too-many-parameters] - one flag per CDX option
        self,
        url: str,
        *,
        match_type: str = "exact",
        from_date: str | None = None,
        to_date: str | None = None,
        limit: int = DEFAULT_MAX_RESULTS,
        cdx_filter: str | None = None,
        collapse_time: int | None = None,
        out: str | None = None,
    ) -> str:
        """
        This method lists the captures of a URL (CDX index).

        Args:
            url: The URL, or a prefix, host or domain with ``--match-type``.
            match_type: ``exact`` (default), ``prefix``, ``host`` or ``domain``.
            from_date: Earliest capture.
            to_date: Latest capture.
            limit: Most index lines, oldest first (1 to 100,000). A capture
                held in several archive files has several lines.
            cdx_filter: One CDX filter, such as ``status:200`` or
                ``!mime:text/html``.
            collapse_time: For one URL, keep one capture per this many
                leading timestamp digits (``8``: about one a day). With a
                prefix, host or domain, whole URLs are dropped too.
            out: Write to this file instead of printing CSV.

        Returns:
            The captures as CSV text, or a status line.
        """
        options = _options(
            match_type=match_type,
            from_date=from_date,
            to_date=to_date,
            filters=cdx_filter,
            collapse_time=(
                None
                if collapse_time is None
                else _number(collapse_time, "collapse-time")
            ),
        )
        with self._client() as client:
            frame = client.history(url, limit=_number(limit, "limit"), **options)
        return self._emit(frame, out)

    def images(  # ruff: ignore[too-many-parameters] - one flag per search option
        self,
        query: str,
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        site: str | None = None,
        image_type: str | None = None,
        size: str | None = None,
        max_items: int = 50,
        offset: int = 0,
        all_pages: bool = False,
        max_results: int = DEFAULT_MAX_RESULTS,
        unsafe: bool = False,
        out: str | None = None,
    ) -> str:
        """
        This method searches the archived images.

        Args:
            query: The search terms.
            from_date: Earliest capture (the service's default is 1996).
            to_date: Latest capture (the service's default is last year).
            site: Comma-separated sites.
            image_type: Comma-separated image types (``jpeg``, ``png``).
            size: ``sm``, ``md``, ``lg`` or ``all``.
            max_items: Results per request (1 to 200).
            offset: Results to skip.
            all_pages: Follow the pages, up to ``--max-results``.
            max_results: The cap for ``--all-pages`` (at most 10,000).
            unsafe: Turn safe search off.
            out: Write to this file instead of printing CSV.

        Returns:
            The results as CSV text, or a status line.
        """
        filters = _options(
            from_date=from_date,
            to_date=to_date,
            site=site,
            image_type=image_type,
            size=size,
            safe_search=False if unsafe else None,
        )
        with self._client() as client:
            frame = client.images(
                query,
                max_items=_number(max_items, "max-items"),
                offset=_number(offset, "offset"),
                all_pages=bool(all_pages),
                max_results=_number(max_results, "max-results"),
                **filters,
            )
        return self._emit(frame, out)

    def metadata(self, url: str, timestamp: str, out: str | None = None) -> str:
        """
        This method shows the metadata of one capture.

        Args:
            url: The archived URL.
            timestamp: The capture's exact 14-digit timestamp.
            out: Write to this file instead of printing CSV.

        Returns:
            One CSV row, or a status line.
        """
        with self._client() as client:
            frame = client.metadata(url, timestamp)
        return self._emit(frame, out)

    def text(self, url: str, timestamp: str, out: str | None = None) -> str:
        """
        This method shows the text Arquivo.pt extracted from one capture.

        Args:
            url: The archived URL.
            timestamp: The capture's exact 14-digit timestamp.
            out: Write the text (UTF-8) to this file instead of printing it.

        Returns:
            The text, or a status line.
        """
        with self._client() as client:
            content = client.extracted_text(url, timestamp)
        if out is None:
            return content
        path = Path(resolve_out(out))
        path.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} characters to {path}"

    def page(
        self, url: str, timestamp: str, out: str | None = None, replay: bool = False
    ) -> str:
        """
        This method fetches an archived page (the closest capture to ``timestamp``).

        Args:
            url: The archived URL.
            timestamp: The capture's timestamp, or a prefix of it.
            out: Save the bytes, unchanged, to this file instead of printing
                the decoded text.
            replay: Fetch the replay, with links rewritten into the archive,
                instead of the original bytes.

        Returns:
            The decoded page, or a status line.
        """
        with self._client() as client:
            archived = client.page(url, timestamp, original=not replay)
        if out is None:
            return archived.text
        path = archived.save(resolve_out(out))
        return (
            f"Wrote {len(archived.content)} bytes of {archived.original_url} "
            f"captured {archived.timestamp} to {path}"
        )


# Fire reads these parameters as typed text (see _TEXT_PARAMS).
set_parse_fns(ArquivoCLI, dict.fromkeys(_TEXT_PARAMS, str))


def main(argv: list[str] | None = None) -> Any:
    """
    This function is the entry point for the ``arquivo`` console script.

    Args:
        argv: Optional argument list; defaults to ``sys.argv`` when ``None``.
            Passing a list lets tests drive the CLI without touching argv.

    Returns:
        Whatever the invoked subcommand returns (also printed by Fire).

    Raises:
        SystemExit: With code 1 after printing a concise message for an expected
            error (service failure, capture not found, network failure,
            invalid arguments, an output path that cannot be written).
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        ArquivoCLI,
        name="arquivo",
        logger=_log,
        expected=(ArquivoError, ValueError, requests.RequestException, OSError),
        argv=argv,
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """
    This function writes UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page
    (cp1252), so Portuguese text piped to another program or redirected to a
    file arrives garbled. An interactive console is left alone: Python
    already writes Unicode to it. The original streams are changed, as
    colorama (imported with colorlog) wraps ``sys.stdout`` on Windows and
    writes through to them.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """
    This function runs the ``arquivo`` console script (and ``python -m arquivo``).

    The console-script wrapper passes the entry point's return value to
    ``sys.exit``, which would print a command's output a second time, to
    stderr, and exit with status 1. Fire has already printed it, so it is
    dropped here and a successful command exits 0. Piped output is UTF-8.
    """
    _utf8_pipes()
    main()
