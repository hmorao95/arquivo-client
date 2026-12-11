"""One live smoke test of the real Arquivo.pt APIs (opt in with ``-m live``)."""

from __future__ import annotations

import pandas as pd
import pytest

from arquivo import ArquivoClient


@pytest.mark.live
def test_live_history_and_metadata():
    """Live: three CDX captures of bportugal.pt, then one capture's metadata (2 requests)."""
    with ArquivoClient() as client:
        history = client.history("bportugal.pt", limit=3)
        assert len(history) == 3
        assert history["datetime"].iloc[0] < pd.Timestamp("2000-01-01", tz="UTC")
        meta = client.metadata("https://bportugal.pt/", "20000511203001")
        assert meta["statusCode"].iloc[0] == 200
