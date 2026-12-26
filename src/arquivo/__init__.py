"""This module is a typed Python wrapper for the public APIs of Arquivo.pt, the Portuguese web archive."""

from __future__ import annotations  # For postponed evaluation of annotations

# Re-export the public surface so callers can do `from arquivo import
# ArquivoClient` without reaching into the private submodules.
from arquivo.client import (
    RATE_LIMIT,  # For re-exporting the rate limit
    ArquivoClient,  # For re-exporting the client
)
from arquivo.exceptions import (
    ArquivoError,  # For re-exporting the base error
    ArquivoHTTPError,  # For re-exporting the HTTP error
    ArquivoNotFoundError,  # For re-exporting the not-found error
    ArquivoRateLimitError,  # For re-exporting the rate-limit error
    ArquivoResponseError,  # For re-exporting the response-shape error
)
from arquivo.models import (
    ArchivedPage,  # For re-exporting the archived page model
    HistoryFilters,  # For re-exporting the history filters
    ImageFilters,  # For re-exporting the image filters
    SearchFilters,  # For re-exporting the search filters
    api_timestamp,  # For re-exporting the timestamp formatter
    parse_timestamp,  # For re-exporting the timestamp parser
)

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.3.0"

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
