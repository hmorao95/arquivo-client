"""This module defines the exception types raised by the :mod:`arquivo` package."""

from __future__ import annotations  # For postponed evaluation of annotations


class ArquivoError(Exception):
    """This class is the base class for all errors raised by this package."""


class ArquivoHTTPError(ArquivoError):
    """This class is raised when Arquivo.pt answers with a non-success status code."""

    def __init__(self, status_code: int, url: str, message: str = "") -> None:
        """
        This method stores the request context alongside the human-readable message.

        Args:
            status_code: HTTP status code returned by the service.
            url: URL that produced the error.
            message: Optional detail from the response body (the service's
                JSON ``message`` when it sends one).
        """
        # Kept as attributes so callers can branch on them programmatically
        # instead of parsing the formatted message.
        self.status_code = status_code
        self.url = url
        self.detail = message
        # Only append the body detail when there is one, to avoid a dangling ": ".
        detail = f": {message}" if message else ""
        super().__init__(f"Arquivo.pt request to {url} failed [{status_code}]{detail}")


class ArquivoNotFoundError(ArquivoHTTPError):
    """This class is raised when the requested capture, text or record does not exist."""


class ArquivoRateLimitError(ArquivoHTTPError):
    """
    This class is raised when Arquivo.pt answers HTTP 429 (too many requests).

    It is never retried: Arquivo.pt asks clients to slow down and states that
    IP addresses exceeding its limits are permanently blocked.
    """


class ArquivoResponseError(ArquivoError, ValueError):
    """This class is raised when a success answer is not in the shape the API documents."""
