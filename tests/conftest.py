"""
This module provides shared pytest fixtures for the arquivo test-suite.

The files in ``tests/fixtures`` are real answers of the Arquivo.pt APIs,
recorded on 2026-12-11 (see ``tests/fixtures/NOTICE.md``). The tests never
touch the network: ``responses`` serves these answers, and any request to an
unregistered URL fails the test.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import copy  # For fresh copies of recorded answers
import json  # For reading recorded answers
import logging  # For resetting the package logger
from pathlib import Path  # For the fixtures folder
from typing import TYPE_CHECKING, Any  # For the type-checking guard and loose types
from urllib.parse import parse_qsl, urlsplit  # For the query of a recorded request

import pytest  # For fixtures and monkeypatching
import responses  # For mocking the HTTP API
from responses import matchers  # For matching query parameters

from arquivo import ArquivoClient  # For the client fixture
from arquivo.cli import _CLI_HANDLER_FLAG  # For the CLI's handler flag

if TYPE_CHECKING:
    from collections.abc import Iterator  # For annotating the client fixture

# wrapkit's fixtures: fresh throttles and recorded sleeps.
pytest_plugins = ["wrapkit.testing"]

# Root URL every mocked ``responses`` route is registered against.
BASE = "https://arquivo.pt"

# Where the recorded answers live.
FIXTURES = Path(__file__).parent / "fixtures"

# The capture used across the tests: the Banco de Portugal home page in 2000.
BP_URL = "https://bportugal.pt/"
BP_STAMP = "20000511203001"

_JSON: dict[str, Any] = {}


def load(name: str) -> Any:
    """
    This function returns a fresh copy of a recorded JSON answer.

    Args:
        name: The fixture's file name without ``.json``.

    Returns:
        The decoded JSON.
    """
    if name not in _JSON:
        _JSON[name] = json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))
    return copy.deepcopy(_JSON[name])


def raw(name: str) -> bytes:
    """
    This function returns the bytes of a recorded answer.

    Args:
        name: The fixture's file name, with its extension.

    Returns:
        The file's bytes.
    """
    return (FIXTURES / name).read_bytes()


def add_json(
    path: str,
    payload: Any,
    *,
    params: dict[str, str] | None = None,
    status: int = 200,
) -> None:
    """
    This function registers a JSON answer.

    Args:
        path: The path under ``BASE``, such as ``/textsearch``.
        payload: The JSON to serve, or a fixture name as ``str``.
        params: When given, the route only matches exactly this query.
        status: The HTTP status.
    """
    data = load(payload) if isinstance(payload, str) else payload
    match = [matchers.query_param_matcher(params)] if params is not None else []
    responses.add(
        responses.GET,
        f"{BASE}{path}",
        json=data,
        status=status,
        match=match,
    )


def add_body(
    path: str,
    body: bytes | str,
    *,
    content_type: str,
    params: dict[str, str] | None = None,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> None:
    """
    This function registers a non-JSON answer (CDX lines, text, a page).

    Args:
        path: The path under ``BASE``.
        body: The body.
        content_type: Its ``Content-Type``.
        params: When given, the route only matches exactly this query.
        status: The HTTP status.
        headers: Extra response headers.
    """
    match = [matchers.query_param_matcher(params)] if params is not None else []
    responses.add(
        responses.GET,
        f"{BASE}{path}",
        body=body,
        status=status,
        content_type=content_type,
        headers=headers,
        match=match,
    )


def sent_url(index: int = 0) -> str:
    """
    This function returns the URL of a recorded request.

    Args:
        index: Which request, in order.

    Returns:
        The full URL that was sent.
    """
    return str(responses.calls[index].request.url)


def sent_params(index: int = 0) -> dict[str, str]:
    """
    This function returns the query of a recorded request as a dict.

    Args:
        index: Which request, in order.

    Returns:
        The query parameters (the last value of a repeated one).
    """
    return dict(parse_qsl(urlsplit(sent_url(index)).query, keep_blank_values=True))


@pytest.fixture
def client() -> Iterator[ArquivoClient]:
    """This function returns a client at the default rate (sleeps are recorded, not slept)."""
    with ArquivoClient() as instance:
        yield instance


@pytest.fixture(autouse=True)
def _reset_package_logger() -> Iterator[None]:
    """This function undoes any CLI logging setup a test made, so tests stay independent."""
    yield
    log = logging.getLogger("arquivo")
    for handler in list(log.handlers):
        if getattr(handler, _CLI_HANDLER_FLAG, False):
            log.removeHandler(handler)
            handler.close()
    log.setLevel(logging.NOTSET)


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """
    This function records wrapkit's throttle and retry sleeps instead of sleeping.

    The throttle's request history is shared per host across clients, so it
    is also cleared, letting each test start with a fresh budget.

    Args:
        wrapkit_fresh_throttles: Clears the shared throttle state.
        wrapkit_sleeps: wrapkit's recorded sleeps.

    Returns:
        The seconds each sleep asked for, in order.
    """
    return wrapkit_sleeps


@pytest.fixture(autouse=True)
def _outputs_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """This function runs each test in a temporary folder, so ``outputs/`` lands there."""
    monkeypatch.chdir(tmp_path)
