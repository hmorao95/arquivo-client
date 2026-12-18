"""This module holds one live smoke test of the real Arquivo.pt APIs (opt in with ``-m live``)."""

from __future__ import annotations  # For postponed evaluation of annotations

import pandas as pd  # For checking the earliest capture's time
import pytest  # For the live marker

from arquivo import ArquivoClient  # For the client under test


@pytest.mark.live
def test_live_history_and_metadata():
    """This function checks, live, three CDX captures of bportugal.pt, then one capture's metadata (2 requests)."""
    with ArquivoClient() as client:
        history = client.history("bportugal.pt", limit=3)
        assert len(history) == 3
        assert history["datetime"].iloc[0] < pd.Timestamp("2000-01-01", tz="UTC")
        meta = client.metadata("https://bportugal.pt/", "20000511203001")
        assert meta["statusCode"].iloc[0] == 200
