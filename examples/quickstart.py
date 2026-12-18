"""
This module is a runnable tour of arquivo-client (calls the live Arquivo.pt APIs, 5 requests).

Run with ``uv run python examples/quickstart.py``. Archived content is for
educational, scientific or research use; cite "Arquivo.pt" with the date.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from arquivo import ArquivoClient  # For the client the tour uses

URL = "https://bportugal.pt/"

with ArquivoClient() as client:
    # The oldest captures of the Banco de Portugal's site (CDX index).
    history = client.history("bportugal.pt", limit=5)
    print(history[["datetime", "url", "status", "length"]])

    # Full-text search on that site, 2000 to 2005.
    hits = client.search(
        "banco de portugal", site="bportugal.pt", from_date=2000, to_date=2005
    )
    print(hits[["datetime", "title", "originalURL"]].head())

    # One capture: its metadata, its extracted text and the page itself.
    stamp = "20000511203001"
    print(client.metadata(URL, stamp).T)
    print(client.extracted_text(URL, stamp)[:300])
    page = client.page(URL, stamp)
    print(page.timestamp, page.encoding, len(page.content), "bytes")
