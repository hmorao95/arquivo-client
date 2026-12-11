"""A typed Python wrapper for the public APIs of Arquivo.pt, the Portuguese web archive."""

from __future__ import annotations

# Re-export the public surface so callers can do `from arquivo import
# ArquivoClient` without reaching into the private submodules.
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

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.1.0"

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
