"""A typed Python wrapper for the public APIs of Arquivo.pt, the Portuguese web archive."""

from __future__ import annotations

# Re-export the public surface so callers can do `from arquivo import
# ArquivoClient` without reaching into the private submodules.
from arquivo._version import __version__
from arquivo.client import RATE_LIMIT, ArquivoClient
from arquivo.exceptions import (
    ArquivoError,
    ArquivoHTTPError,
    ArquivoNotFoundError,
    ArquivoRateLimitError,
    ArquivoResponseError,
)
from arquivo.models import (
    ArchivedPage,
    HistoryFilters,
    ImageFilters,
    SearchFilters,
    api_timestamp,
    parse_timestamp,
)

# __all__ defines the supported API and what `from arquivo import *` exposes.
__all__ = [
    "RATE_LIMIT",
    "ArchivedPage",
    "ArquivoClient",
    "ArquivoError",
    "ArquivoHTTPError",
    "ArquivoNotFoundError",
    "ArquivoRateLimitError",
    "ArquivoResponseError",
    "HistoryFilters",
    "ImageFilters",
    "SearchFilters",
    "__version__",
    "api_timestamp",
    "parse_timestamp",
]
