"""This module tests :class:`arquivo.ArquivoClient`, on recorded answers."""

from __future__ import annotations  # For postponed evaluation of annotations

import datetime as dt  # For date arguments
import json  # For the made-up search answers
import logging  # For capturing DEBUG log lines
from operator import itemgetter  # For the paging test's result keys
from urllib.parse import parse_qsl, urlsplit  # For reading the queries sent

import pandas as pd  # For expected timestamps and frames
import polars as pl  # For checking polars results
import pytest  # For raises and parametrised cases
import requests  # For caller-supplied sessions
import responses  # For mocking the HTTP API
from wrapkit.http import RateLimitError  # For checking refused rates

from arquivo import (
    ArquivoClient,  # For the client under test
    ArquivoHTTPError,  # For checking HTTP errors
    ArquivoNotFoundError,  # For checking not-found errors
    ArquivoRateLimitError,  # For checking HTTP 429 errors
    ArquivoResponseError,  # For checking malformed answers
)
from arquivo.client import (
    CDX_COLUMNS,  # For the CDX columns
    MAX_RESULTS_CAP,  # For the result cap
    RATE_LIMIT,  # For checking the published limit
    SEARCH_COLUMNS,  # For the search columns
    _paginate,  # For the pager under test
)
from tests.conftest import (
    BASE,  # For the mocked base URL
    BP_STAMP,  # For the recorded capture's timestamp
    BP_URL,  # For the recorded capture's URL
    add_body,  # For registering non-JSON answers
    add_json,  # For registering JSON answers
    load,  # For recorded JSON answers
    raw,  # For recorded answer bytes
    sent_params,  # For the query of a recorded request
    sent_url,  # For the URL of a recorded request
)

# The exact query of the recorded full-text search.
SEARCH_QUERY = {
    "q": "banco de portugal",
    "maxItems": "2",
    "offset": "0",
    "from": "2000",
    "to": "2005",
    "siteSearch": "bportugal.pt",
}


def _search(client, **kwargs):
    """This function runs the recorded search with extra keyword arguments."""
    return client.search(
        "banco de portugal",
        max_items=2,
        from_date=2000,
        to_date="2005",
        site="bportugal.pt",
        **kwargs,
    )


# -- configuration -------------------------------------------------------------


def test_rate_limit_is_published_limit():
    """This function checks that the ceiling is 250 requests per minute, with its source."""
    assert RATE_LIMIT.per_minute == 250
    assert "pwa-technologies/wiki/APIs" in RATE_LIMIT.source


def test_faster_than_limit_is_refused():
    """This function checks that asking for more than 250 per minute raises."""
    with pytest.raises(RateLimitError):
        ArquivoClient(requests_per_second=5)


def test_owned_session_is_closed():
    """This function checks that a client closes the session it created, not one it was given."""
    session = requests.Session()
    with ArquivoClient(session=session, base_url=f"{BASE}/") as client:
        assert client.base_url == BASE
    assert session.adapters  # still usable: not closed by the client
    owned = ArquivoClient()
    owned.close()


@responses.activate
def test_user_agent_names_the_package(client):
    """This function checks that requests carry the package's User-Agent."""
    add_json("/textsearch", "textsearch_bportugal")
    _search(client)
    agent = responses.calls[0].request.headers["User-Agent"]
    assert agent.startswith("Mozilla/5.0 (compatible; arquivo-client/")


@responses.activate
def test_a_callers_session_gets_the_user_agent():
    """This function checks that the client's User-Agent replaces a caller's session's own."""
    add_json("/textsearch", "textsearch_bportugal")
    session = requests.Session()
    session.headers["User-Agent"] = "someone-else/1.0"
    with ArquivoClient(session=session) as client:
        assert client.session is session
        _search(client)
    agent = responses.calls[0].request.headers["User-Agent"]
    assert agent == client.user_agent
    assert agent.startswith("Mozilla/5.0 (compatible; arquivo-client/")


@responses.activate
def test_timeout_pair_and_number(monkeypatch):
    """This function checks that a (connect, read) pair and a single number reach requests as given."""
    add_json("/textsearch", "textsearch_bportugal")
    sent = []
    real = requests.Session.request

    def spy(self, method, url, **kwargs):
        sent.append(kwargs.get("timeout"))
        return real(self, method, url, **kwargs)

    monkeypatch.setattr(requests.Session, "request", spy)
    default = ArquivoClient()
    assert (default.connect_timeout, default.timeout) == (10.0, 120.0)
    _search(default)
    pair = ArquivoClient(timeout=(3.0, 40.0))
    assert (pair.connect_timeout, pair.timeout) == (3.0, 40.0)
    _search(pair)
    single = ArquivoClient(timeout=25.0)
    assert (single.connect_timeout, single.timeout) == (None, 25.0)
    _search(single)
    assert sent == [(10.0, 120.0), (3.0, 40.0), 25.0]


def test_repr_shows_the_timeouts():
    """This function checks that ``repr`` names the client's timeouts."""
    assert repr(ArquivoClient()) == (
        "ArquivoClient(timeout=120.0, connect_timeout=10.0)"
    )
    assert repr(ArquivoClient(timeout=30)) == "ArquivoClient(timeout=30)"


def test_throttle_is_shared_per_host():
    """This function checks that the throttle key is the base URL's host and port."""
    assert ArquivoClient()._throttle_key() == "arquivo.pt"
    local = ArquivoClient(base_url="http://localhost:8080/")
    assert local._throttle_key() == "localhost:8080"


@responses.activate
def test_request_line_is_logged(client, caplog):
    """This function checks that each request is logged at DEBUG with its path and URL-encoded query."""
    add_json("/textsearch", "textsearch_bportugal")
    with caplog.at_level(logging.DEBUG, logger="arquivo"):
        client.search("banco de portugal", max_items=5)
    assert "GET /textsearch q=banco+de+portugal&maxItems=5" in caplog.text


# -- full-text search ----------------------------------------------------------


@responses.activate
def test_search_frame(client):
    """This function checks that the search frame parses tstamp and keeps the raw fields."""
    add_json("/textsearch", "textsearch_bportugal", params=SEARCH_QUERY)
    frame = _search(client)

    # The service sent three results for maxItems=2.
    assert len(frame) == 3
    assert frame.columns[0] == "datetime"
    assert str(frame["datetime"].dtype) == "datetime64[ns, UTC]"
    assert frame["datetime"].iloc[0] == pd.Timestamp("2000-10-19 07:59:00", tz="UTC")
    assert frame["tstamp"].iloc[0] == "20001019075900"
    assert frame["originalURL"].tolist()[1] == BP_URL
    assert "<em>Banco</em>" in frame["snippet"].iloc[0]
    assert list(frame.columns[1:]) == [c for c in SEARCH_COLUMNS if c in frame.columns]


@responses.activate
def test_search_filters_are_sent(client):
    """This function checks that every filter becomes its documented parameter."""
    add_json("/textsearch", "textsearch_bportugal")
    client.search(
        "euro",
        from_date=dt.date(2000, 5, 11),
        to_date=dt.datetime(2001, 1, 2, 3, 4, 5, tzinfo=dt.UTC),
        site=["bportugal.pt", "*.gov.pt"],
        doc_type="pdf",
        collection=("IA", "AWP*"),
        title="Banco de Portugal",
        language="pt",
        min_language_confidence="LOW",
        dedup_value=-1,
        dedup_field="url",
        fields=["title", "tstamp"],
        snippet_max_length=0,
    )
    sent = sent_params(0)
    assert sent == {
        "q": "euro",
        "maxItems": "50",
        "offset": "0",
        "from": "20000511",
        "to": "20010102030405",
        "siteSearch": "bportugal.pt,*.gov.pt",
        "type": "pdf",
        "collection": "IA,AWP*",
        "fields": "title,tstamp",
        "titleSearch": "Banco de Portugal",
        "language": "pt",
        "minLanguageConfidence": "LOW",
        "dedupValue": "-1",
        "dedupField": "url",
        "snippetMaxLength": "0",
    }


@responses.activate
def test_search_with_fields_keeps_only_those(client):
    """This function checks that with ``fields``, the frame has only the fields sent."""
    payload = load("textsearch_bportugal")
    payload["response_items"] = [
        {"title": i["title"], "tstamp": i["tstamp"]} for i in payload["response_items"]
    ]
    add_json("/textsearch", payload)
    frame = client.search("banco", fields="title,tstamp")
    assert list(frame.columns) == ["datetime", "title", "tstamp"]


@responses.activate
def test_search_empty(client):
    """This function checks that no results give an empty frame with the known columns."""
    add_json("/textsearch", {"response_items": [], "estimated_nr_results": 0})
    frame = client.search("zzzzqqq")
    assert frame.empty
    assert list(frame.columns) == ["datetime", *SEARCH_COLUMNS]


@responses.activate
def test_search_as_polars(client):
    """This function checks that ``as_polars=True`` returns polars."""
    add_json("/textsearch", "textsearch_bportugal")
    frame = _search(client, as_polars=True)
    assert isinstance(frame, pl.DataFrame)
    assert frame.height == 3


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_items": 0}, "max_items"),
        ({"max_items": 501}, "max_items"),
        ({"max_items": True}, "max_items"),
        ({"offset": -1}, "offset"),
        ({"from_date": "2000-13"}, "timestamp"),
        ({"to_date": True}, "timestamp"),
    ],
)
def test_search_validation(client, kwargs, message):
    """This function checks that bad arguments fail before any request."""
    with pytest.raises(ValueError, match=message):
        client.search("x", **kwargs)


@pytest.mark.parametrize(
    ("method", "options", "message"),
    [
        ("search", {"sites": "exemplo.pt"}, "'sites'.*site"),
        ("search", {"type": "pdf"}, "'type'.*doc_type"),
        ("search", {"all_page": True}, "'all_page'"),
        ("search_page", {"to": "2005"}, "'to'.*to_date"),
        ("iter_search", {"dedup": -1}, "'dedup'.*dedup_value"),
        ("images", {"doc_type": "png"}, "'doc_type'.*image_type"),
        ("images_page", {"safesearch": False}, "'safesearch'.*safe_search"),
        ("iter_images", {"language": "pt"}, "'language'"),
        ("history", {"filter": "status:200"}, "'filter'.*filters"),
        ("history", {"max_results": 5000}, "'max_results'"),
        ("history_raw", {"collapse": 8, "a": 1}, "'a', 'collapse'"),
    ],
)
def test_unknown_options_are_refused(client, method, options, message):
    """This function checks that an option the method does not know is refused before any request, not ignored."""
    with pytest.raises(ValueError, match=message):
        list(getattr(client, method)("exemplo.pt", **options))


@pytest.mark.parametrize(
    "site",
    [
        "publico.pt, exemplo.pt",
        " publico.pt ,exemplo.pt,",
        ["publico.pt", " exemplo.pt"],
        ("publico.pt,exemplo.pt",),
        pd.Series(["publico.pt", "exemplo.pt"], index=[7, 9]),
        pd.Index(["publico.pt", "exemplo.pt"]),
        {"publico.pt": 1, "exemplo.pt": 2}.keys(),
    ],
)
@responses.activate
def test_lists_are_sent_without_spaces(client, site):
    """This function checks that every way of giving several names sends the same list."""
    add_json("/imagesearch", "imagesearch_lisboa")
    add_json("/textsearch", "textsearch_bportugal")
    client.images("lisboa", site=site, image_type="jpeg, png", collection="A, B")
    sent = sent_params(0)
    assert sent["siteSearch"] == "publico.pt,exemplo.pt"
    assert (sent["type"], sent["collection"]) == ("jpeg,png", "A,B")
    client.search("lisboa", site=site, doc_type="pdf, doc")
    sent = sent_params(1)
    assert (sent["siteSearch"], sent["type"]) == ("publico.pt,exemplo.pt", "pdf,doc")


@responses.activate
def test_names_from_a_generator_hold_on_every_page(client):
    """This function checks that names that can be read only once still filter the later pages."""
    _pages_of(_CAPTURES)
    names = (name for name in ("title", "tstamp"))
    sites = (name for name in ("a.pt", "b.pt"))
    frame = client.search(
        "inventada", max_items=2, all_pages=True, fields=names, site=sites
    )
    assert list(frame.columns) == ["datetime", "title", "tstamp"]
    assert len(responses.calls) == 3
    assert {sent_params(n)["siteSearch"] for n in range(3)} == {"a.pt,b.pt"}
    assert {sent_params(n)["fields"] for n in range(3)} == {
        "title,tstamp,linkToArchive"
    }


@pytest.mark.parametrize("empty", ["", " , ", [], pd.Series([], dtype="object"), set()])
def test_an_empty_list_is_refused(client, empty):
    """This function checks that no name at all is refused: the service would drop the filter and send everything."""
    for call in (
        lambda: client.search("x", site=empty),
        lambda: client.search("x", all_pages=True, fields=empty),
        lambda: client.images("x", image_type=empty),
        lambda: client.images("x", all_pages=True, collection=empty),
    ):
        with pytest.raises(ValueError, match="at least one name"):
            call()


def test_search_needs_a_query(client):
    """This function checks that an empty query is refused."""
    with pytest.raises(ValueError, match="query"):
        client.search("  ")


@responses.activate
def test_search_all_pages_skips_repeats(client):
    """This function checks that paging follows offsets and skips results the pages repeat."""
    first = load("textsearch_bportugal")
    second = load("textsearch_bportugal")
    # The second page repeats the third result of the first, then a new one.
    extra = dict(
        first["response_items"][0], linkToArchive="https://arquivo.pt/wayback/x"
    )
    second["response_items"] = [first["response_items"][2], extra]
    second.pop("next_page")
    add_json("/textsearch", first, params={**SEARCH_QUERY, "offset": "0"})
    add_json("/textsearch", second, params={**SEARCH_QUERY, "offset": "2"})

    frame = _search(client, all_pages=True)
    assert len(frame) == 4
    assert frame["linkToArchive"].is_unique
    assert len(responses.calls) == 2


def _pages_of(results):
    """This function serves made-up results by page, with the fields asked for and an overlap of one."""

    def answer(request):
        """This function answers one page of the search."""
        query = dict(parse_qsl(urlsplit(request.url).query))
        start, size = int(query["offset"]), int(query["maxItems"])
        fields = query["fields"].split(",")
        page = results[start : start + size + 1]
        items = [{f: r[f] for f in fields if f in r} for r in page]
        more = "https://arquivo.pt/textsearch?more"
        links = {"next_page": more} if start + size < len(results) else {}
        return 200, {}, json.dumps({"response_items": items, **links})

    responses.add_callback(responses.GET, f"{BASE}/textsearch", answer)


# Five made-up captures; the first two share their title, URL and time.
_CAPTURES = [
    {
        "title": f"Página inventada {max(n, 1)}",
        "originalURL": f"https://exemplo.pt/{max(n, 1)}",
        "tstamp": f"2005010100000{max(n, 1)}",
        "linkToArchive": f"https://arquivo.pt/wayback/captura-{n}",
    }
    for n in range(5)
]


@pytest.mark.parametrize(
    "fields", [["title", "originalURL", "tstamp"], "title, originalURL, tstamp"]
)
@responses.activate
def test_search_all_pages_with_fields(client, fields):
    """This function checks that every distinct result is kept, with only the fields asked for."""
    _pages_of(_CAPTURES)
    frame = client.search("inventada", max_items=2, all_pages=True, fields=fields)
    assert list(frame.columns) == ["datetime", "title", "originalURL", "tstamp"]
    assert frame["tstamp"].tolist() == [c["tstamp"] for c in _CAPTURES]
    assert len(responses.calls) == 3


@responses.activate
def test_search_all_pages_keeps_an_asked_link(client):
    """This function checks that ``linkToArchive`` is returned when the caller names it."""
    _pages_of(_CAPTURES)
    fields = ["linkToArchive", "title"]
    items = list(client.iter_search("inventada", page_size=2, fields=fields))
    assert items == [{f: c[f] for f in fields} for c in _CAPTURES]
    assert dict(parse_qsl(urlsplit(sent_url()).query))["fields"] == ",".join(fields)


@responses.activate
def test_search_all_pages_without_links(client):
    """This function checks that results the service sends without a link are still told apart."""
    _pages_of([{"title": f"Página inventada {n}"} for n in range(5)])
    frame = client.search("inventada", max_items=2, all_pages=True, fields="title")
    assert frame["title"].tolist() == [f"Página inventada {n}" for n in range(5)]


@responses.activate
def test_search_all_pages_stops_at_max_results(client):
    """This function checks that ``max_results`` stops paging mid-page."""
    add_json("/textsearch", "textsearch_bportugal")
    frame = _search(client, all_pages=True, max_results=2)
    assert len(frame) == 2
    assert len(responses.calls) == 1


def test_max_results_is_capped(client):
    """This function checks that ``max_results`` above the hard cap is refused."""
    with pytest.raises(ValueError, match="max_results"):
        list(client.iter_search("x", max_results=MAX_RESULTS_CAP + 1))


def test_paginate_stops_on_empty_and_stale_pages():
    """This function checks that paging ends on an empty page and on a page with nothing new."""
    pages = {0: ([{"k": 1}], True), 1: ([], True)}
    got = list(_paginate(lambda size, start: pages[start], 1, 10, 0, itemgetter("k")))
    assert got == [{"k": 1}]

    stale = {0: ([{"k": 1}], True), 1: ([{"k": 1}], True)}
    got = list(_paginate(lambda size, start: stale[start], 1, 10, 0, itemgetter("k")))
    assert got == [{"k": 1}]


# Where the results of one day sit among the documents the service chooses from.
_PLACES = (3, 55, 60, 80, 90, 95, 110, 120, 130, 140, 150, 160, 1100)


def _gapped_service(places, total):
    """
    This function serves made-up results at some places only, as a search between two dates does.

    The service chooses ``maxItems`` documents and then drops those without a
    capture between the dates, so a page can be short or empty while
    ``next_page`` names more.
    """

    def answer(request):
        """This function answers one page, empty places left out."""
        query = dict(parse_qsl(urlsplit(request.url).query))
        start, size = int(query["offset"]), int(query["maxItems"])
        items = [
            {"linkToArchive": f"https://arquivo.pt/wayback/{n}"}
            for n in places
            if start <= n < start + size
        ]
        more = "https://arquivo.pt/textsearch?more"
        links = {"next_page": more} if start + size < total else {}
        payload = {"response_items": items, "estimated_nr_results": total, **links}
        return 200, {}, json.dumps(payload)

    responses.add_callback(responses.GET, f"{BASE}/textsearch", answer)


@pytest.mark.parametrize("size", [10, 20, 50, 500])
@responses.activate
def test_search_between_dates_goes_past_empty_pages(client, caplog, size):
    """This function checks that empty pages do not end a search between two dates while a next page is named."""
    _gapped_service(_PLACES, 1200)
    day = dt.date(2005, 3, 12)
    frame = client.search(
        "inventada", from_date=day, to_date=day, max_items=size, all_pages=True
    )
    assert len(frame) == len(_PLACES)
    assert len(responses.calls) == -(-1200 // size)
    assert not caplog.records


@responses.activate
def test_search_first_page_empty(client):
    """This function checks that a search between two dates goes on when its first page is empty."""
    _gapped_service([14, 33], 60)
    pages = client.iter_search(
        "inventada", page_size=10, from_date="2015-04-02", to_date="2015-04-03"
    )
    assert len(list(pages)) == 2


@pytest.mark.parametrize(("size", "asked", "resume"), [(50, 21, 1050), (500, 11, 5500)])
@responses.activate
def test_search_between_dates_ends_after_a_long_gap(
    client, caplog, sleeps, size, asked, resume
):
    """This function checks that a search with a next page for ever ends, says so, and keeps to the rate."""
    _gapped_service([3, 9000], 10**9)
    options = {"from_date": 20050312, "to_date": 20050312, "max_items": size}
    frame = client.search("inventada", all_pages=True, **options)
    assert len(frame) == 1
    assert len(responses.calls) == asked
    assert len(sleeps) == asked - 1
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert f"offset={resume}" in caplog.text


@responses.activate
def test_search_goes_on_from_the_offset_named(client, caplog):
    """This function checks that a search continued at the offset of the warning loses and repeats nothing."""
    _gapped_service([3, 49, 1099, 1100, 1600], 2000)
    options = {"from_date": 20050312, "to_date": 20050312, "all_pages": True}
    first = client.search("inventada", **options)
    offset = int(caplog.text.partition("offset=")[2].partition(".")[0])
    assert offset == 1050
    second = client.search("inventada", offset=offset, **options)
    found = [*first["linkToArchive"], *second["linkToArchive"]]
    assert [int(link.rpartition("/")[2]) for link in found] == [3, 49, 1099, 1100, 1600]
    assert len(responses.calls) == 40
    assert len(caplog.records) == 1


@pytest.mark.parametrize(
    "filters",
    [{}, {"to_date": 2005}, {"from_date": 2005}, {"site": "exemplo.pt"}],
)
@responses.activate
def test_search_without_two_bounds_ends_at_an_empty_page(client, caplog, filters):
    """This function checks that an empty page is the end when the service drops no result."""
    _gapped_service([3], 10**9)
    frame = client.search("inventada", max_items=50, all_pages=True, **filters)
    assert len(frame) == 1
    assert len(responses.calls) == 2
    assert not caplog.records


# What the service answers when its search engine does not: HTTP 200, nothing
# found, and yet a next page.
_FAILED_SEARCH = {
    "response_items": [],
    "estimated_nr_results": 0,
    "next_page": "https://arquivo.pt/textsearch?q=inventada&offset=50",
}


@responses.activate
def test_failed_search_is_retried(client, sleeps):
    """This function checks that an answer of a search engine that is down is asked for again."""
    add_json("/textsearch", _FAILED_SEARCH)
    add_json("/textsearch", "textsearch_bportugal")
    assert len(_search(client)) == 3
    assert len(responses.calls) == 2
    assert sleeps


@responses.activate
def test_failed_search_raises(client):
    """This function checks that a search that keeps failing raises instead of finding nothing."""
    add_json("/textsearch", _FAILED_SEARCH)
    with pytest.raises(ArquivoResponseError, match="search engine"):
        client.search("inventada")
    assert len(responses.calls) == 4


@responses.activate
def test_failed_page_raises(client):
    """This function checks that a failed page does not end a search over all pages as if it were the last."""
    first = load("textsearch_bportugal")
    add_json("/textsearch", first, params={**SEARCH_QUERY, "offset": "0"})
    add_json("/textsearch", _FAILED_SEARCH, params={**SEARCH_QUERY, "offset": "2"})
    with pytest.raises(ArquivoResponseError, match="search engine"):
        _search(client, all_pages=True)


@responses.activate
def test_search_page_returns_raw_answer(client):
    """This function checks that ``search_page`` returns the decoded answer."""
    add_json("/textsearch", "textsearch_bportugal")
    payload = client.search_page("banco de portugal", max_items=2)
    assert payload["estimated_nr_results"] == 11050
    assert payload["request_parameters"]["to"] == "20051231235959"


# -- metadata ------------------------------------------------------------------


@responses.activate
def test_metadata(client):
    """This function checks that metadata is a one-row frame with typed integer fields."""
    add_json(
        "/textsearch",
        "metadata_bportugal",
        params={"metadata": f"{BP_URL}/{BP_STAMP}"},
    )
    frame = client.metadata(BP_URL, BP_STAMP)
    assert len(frame) == 1
    row = frame.iloc[0]
    assert row["contentLength"] == 6093
    assert row["statusCode"] == 200
    assert row["offset"] == 822077
    assert str(frame["statusCode"].dtype) == "Int64"
    assert row["fileName"].endswith(".arc.gz")
    assert row["datetime"] == pd.Timestamp("2000-05-11 20:30:01", tz="UTC")


@responses.activate
def test_metadata_as_polars(client):
    """This function checks that metadata can come as polars."""
    add_json("/textsearch", "metadata_bportugal")
    assert client.metadata(BP_URL, BP_STAMP, as_polars=True).height == 1


@responses.activate
def test_metadata_missing(client):
    """This function checks that no capture at that timestamp (an empty 200 answer) is not found."""
    add_json("/textsearch", "metadata_missing")
    with pytest.raises(ArquivoNotFoundError, match="exact 14-digit"):
        client.metadata(BP_URL, "19000101000000")


# -- CDX history ---------------------------------------------------------------


@responses.activate
def test_history(client):
    """This function checks that CDX lines become a typed frame."""
    add_body(
        "/wayback/cdx",
        raw("cdx_bportugal.jsonl"),
        content_type="text/x-ndjson",
        params={"url": "bportugal.pt", "output": "json", "limit": "3"},
    )
    frame = client.history("bportugal.pt", limit=3)
    assert len(frame) == 3
    assert list(frame.columns) == ["datetime", *CDX_COLUMNS]
    assert frame["timestamp"].iloc[0] == "19980131101014"
    assert frame["datetime"].iloc[0] == pd.Timestamp("1998-01-31 10:10:14", tz="UTC")
    assert frame["status"].tolist() == [200, 200, 200]
    assert frame["length"].tolist() == [1496, 1519, 1520]
    assert str(frame["length"].dtype) == "Int64"


@responses.activate
def test_history_options_are_sent(client):
    """This function checks that CDX options map to their parameters; filters repeat."""
    add_body("/wayback/cdx", "", content_type="text/x-ndjson")
    client.history(
        "bportugal.pt",
        match_type="domain",
        from_date="1998",
        to_date=2001,
        filters=["status:200", "!mime:text/html"],
        collapse_time=8,
        sort="closest",
        closest="20000511",
    )
    url = sent_url(0)
    assert "matchType=domain" in url
    assert "from=1998&to=2001" in url
    assert "filter=status%3A200&filter=%21mime%3Atext%2Fhtml" in url
    assert "collapseTime=8&sort=closest&closest=20000511" in url


def _index_lines(count):
    """This function returns made-up index lines, one a day from 1 January 2001."""
    first = dt.date(2001, 1, 1)
    days = (first + dt.timedelta(days=n) for n in range(count))
    return "\n".join(json.dumps({"timestamp": f"{day:%Y%m%d}120000"}) for day in days)


@pytest.mark.parametrize(("sent", "warned"), [(9, False), (10, True)])
@responses.activate
def test_history_says_when_the_limit_is_reached(client, caplog, sent, warned):
    """This function checks that an answer as long as the limit is reported as probably cut."""
    add_body("/wayback/cdx", _index_lines(sent), content_type="text/x-ndjson")
    assert len(client.history("exemplo.pt", limit=10)) == sent
    assert [r.levelname for r in caplog.records] == ["WARNING"] * warned
    assert ("limit of 10" in caplog.text) is warned


@responses.activate
def test_history_says_when_the_default_limit_is_reached(client, caplog):
    """This function checks that a plain call that returns 1,000 captures says that there may be more."""
    add_body("/wayback/cdx", _index_lines(1000), content_type="text/x-ndjson")
    assert len(client.history("exemplo.pt")) == 1000
    assert "limit of 1000" in caplog.text


@pytest.mark.parametrize(
    ("url", "options", "warned"),
    [
        ("exemplo.pt", {"match_type": "domain"}, True),
        ("exemplo.pt", {"match_type": "prefix"}, True),
        ("*.exemplo.pt", {}, True),
        ("exemplo.pt/noticias/*", {}, True),
        ("exemplo.pt", {"match_type": "exact"}, False),
        ("exemplo.pt", {}, False),
    ],
)
@responses.activate
def test_history_says_that_collapsing_can_drop_urls(
    client, caplog, url, options, warned
):
    """This function checks that ``collapse_time`` over several URLs warns that whole URLs can be missing."""
    add_body("/wayback/cdx", raw("cdx_bportugal.jsonl"), content_type="text/x-ndjson")
    client.history(url, collapse_time=8, **options)
    assert ("collapse_time" in caplog.text) is warned


@responses.activate
def test_history_single_filter_and_polars(client):
    """This function checks one filter given as text, and polars output."""
    add_body("/wayback/cdx", raw("cdx_bportugal.jsonl"), content_type="text/x-ndjson")
    frame = client.history("bportugal.pt", filters="status:200", as_polars=True)
    assert isinstance(frame, pl.DataFrame)
    assert "filter=status%3A200" in sent_url(0)


@responses.activate
def test_history_empty(client):
    """This function checks that no captures (an empty 200 body) give an empty frame."""
    add_body("/wayback/cdx", "", content_type="text/x-ndjson")
    frame = client.history("no-such-host.pt")
    assert frame.empty
    assert list(frame.columns) == ["datetime", *CDX_COLUMNS]


@responses.activate
def test_history_revisit_status_is_missing(client):
    """This function checks that a non-numeric status (``-``, revisit records) becomes <NA>."""
    line = raw("cdx_bportugal.jsonl").decode().splitlines()[0]
    revisit = line.replace('"status": "200"', '"status": "-"')
    add_body("/wayback/cdx", revisit, content_type="text/x-ndjson")
    frame = client.history("bportugal.pt")
    assert frame["status"].isna().all()


@pytest.mark.parametrize("as_polars", [False, True])
@responses.activate
def test_history_short_timestamps(client, as_polars):
    """This function checks that a short timestamp is read to its precision, never as another time."""
    times = {
        "20001118101942": "2000-11-18 10:19:42",
        "200011181019": "2000-11-18 10:19:00",
        "2000111810": "2000-11-18 10:00:00",
        "20001118": "2000-11-18 00:00:00",
        "2000": "2000-01-01 00:00:00",
        "2000111810194": None,
        "200013": None,
        "-": None,
    }
    lines = "\n".join(json.dumps({"timestamp": stamp}) for stamp in times)
    add_body("/wayback/cdx", lines, content_type="text/x-ndjson")
    frame = client.history("exemplo.pt", as_polars=as_polars)
    assert frame["timestamp"].to_list() == list(times)
    assert [
        None if pd.isna(t) else f"{t:%Y-%m-%d %H:%M:%S}" for t in frame["datetime"]
    ] == list(times.values())


@responses.activate
def test_history_skips_blank_lines(client):
    """This function checks that blank lines between records are ignored."""
    body = raw("cdx_bportugal.jsonl").decode().replace("\n", "\n\n")
    add_body("/wayback/cdx", body, content_type="text/x-ndjson")
    assert len(client.history("bportugal.pt")) == 3


@pytest.mark.parametrize("body", ["not json\n", "[1, 2]\n"])
@responses.activate
def test_history_bad_lines(client, body):
    """This function checks that a line that is not a JSON object raises."""
    add_body("/wayback/cdx", body, content_type="text/x-ndjson")
    with pytest.raises(ArquivoResponseError, match="CDX"):
        client.history("bportugal.pt")


@pytest.mark.parametrize("limit", [0, 100_001])
def test_history_limit_range(client, limit):
    """This function checks that ``limit`` must be between 1 and 100,000."""
    with pytest.raises(ValueError, match="limit"):
        client.history("bportugal.pt", limit=limit)


# -- image search --------------------------------------------------------------


@responses.activate
def test_images(client):
    """This function checks that image results parse both timestamps and join list fields."""
    add_json(
        "/imagesearch",
        "imagesearch_lisboa",
        params={"q": "lisboa", "maxItems": "2", "offset": "0"},
    )
    frame = client.images("lisboa", max_items=2)
    assert len(frame) == 2
    assert list(frame.columns[:3]) == ["img_datetime", "page_datetime", "imgSrc"]
    assert frame["img_datetime"].iloc[0] == pd.Timestamp(
        "2014-10-22 07:18:39", tz="UTC"
    )
    assert frame["page_datetime"].iloc[0] == pd.Timestamp(
        "2014-09-30 16:47:00", tz="UTC"
    )
    assert frame["collection"].iloc[0] == "AWP16"
    assert frame["imgAlt"].iloc[0] == "Lisboa, exemplo | Imagem inventada"
    assert frame["imgWidth"].tolist() == [69, 63]
    assert len(frame["imgDigest"].iloc[0]) == 64


@responses.activate
def test_images_filters_are_sent(client):
    """This function checks that image filters map to their parameters."""
    add_json("/imagesearch", "imagesearch_lisboa")
    client.images(
        "lisboa",
        from_date=2010,
        to_date=2015,
        site="*.sapo.pt",
        image_type=["png", "jpeg"],
        size="lg",
        collection="AWP16",
        safe_search=False,
    )
    assert sent_params(0) == {
        "q": "lisboa",
        "maxItems": "50",
        "offset": "0",
        "from": "2010",
        "to": "2015",
        "siteSearch": "*.sapo.pt",
        "type": "png,jpeg",
        "size": "lg",
        "collection": "AWP16",
        "safeSearch": "off",
    }


# Capture times on both sides of the ends of a year, a month, a leap month, a day,
# an hour and a minute.
_IMAGE_STAMPS = [
    "20141231235959",
    "20150101000000",
    "20150531235959",
    "20150601000000",
    "20150615115959",
    "20150615120000",
    "20150615123000",
    "20150615123059",
    "20150615123100",
    "20150615125959",
    "20150615130000",
    "20150630000000",
    "20150630235959",
    "20150701000000",
    "20151231235959",
    "20160101000000",
    "20160201000000",
    "20160229235959",
    "20160301000000",
]


def _image_bound(text, rest):
    """
    This function reads a date as the image search does.

    Fourteen digits are read as they are. Anything else gets the start or the
    end of a year added, whatever its length, and the last field, the
    seconds, takes every digit left over.
    """
    if len(text) != 14:
        text += rest
    year, month, day, hour, minute = (
        int(text[a:b]) for a, b in ((0, 4), (4, 6), (6, 8), (8, 10), (10, 12))
    )
    return dt.datetime(year, month, 1, tzinfo=dt.UTC) + dt.timedelta(
        days=day - 1, hours=hour, minutes=minute, seconds=int(text[12:])
    )


def _image_service():
    """This function serves made-up images captured at ``_IMAGE_STAMPS``, between the dates asked for."""

    def answer(request):
        """This function answers with the images between ``from`` and ``to``."""
        query = dict(parse_qsl(urlsplit(request.url).query))
        first = _image_bound(query["from"], "0101000000")
        last = _image_bound(query["to"], "1231235959")
        items = [
            {"imgTstamp": s, "imgLinkToArchive": f"https://arquivo.pt/wayback/{s}"}
            for s in _IMAGE_STAMPS
            if first <= _image_bound(s, "") <= last
        ]
        return 200, {}, json.dumps({"responseItems": items, "totalItems": len(items)})

    responses.add_callback(responses.GET, f"{BASE}/imagesearch", answer)


@pytest.mark.parametrize(
    ("from_date", "to_date", "first", "last"),
    [
        (2015, 2015, "20150101000000", "20151231235959"),
        ("2015-06", "2015-06", "20150601000000", "20150630235959"),
        ("2016-02", "2016-02", "20160201000000", "20160229235959"),
        (dt.date(2015, 6, 30), "20150630", "20150630000000", "20150630235959"),
        ("2015-06-15 12", "2015-06-15 12", "20150615120000", "20150615125959"),
        ("2015-06-15 12:30", "201506151230", "20150615123000", "20150615123059"),
        ("20150615123059", "20150615123100", "20150615123059", "20150615123100"),
        (2015, "2015-06", "20150101000000", "20150630235959"),
    ],
)
@responses.activate
def test_images_dates_cover_their_whole_period(client, from_date, to_date, first, last):
    """This function checks that a short date starts and ends an image search where its period does."""
    _image_service()
    frame = client.images("lisboa", from_date=from_date, to_date=to_date)
    kept = [s for s in _IMAGE_STAMPS if first <= s <= last]
    assert frame["imgTstamp"].tolist() == kept
    pages = client.iter_images("lisboa", from_date=from_date, to_date=to_date)
    assert [item["imgTstamp"] for item in pages] == kept


@responses.activate
def test_images_safe_search_on(client):
    """This function checks that ``safe_search=True`` sends ``on``."""
    add_json("/imagesearch", "imagesearch_lisboa")
    client.images("lisboa", safe_search=True)
    assert sent_params(0)["safeSearch"] == "on"


@responses.activate
def test_images_all_pages_and_polars(client):
    """This function checks that image paging stops when there is no next page."""
    first = load("imagesearch_lisboa")
    second = load("imagesearch_lisboa")
    second["responseItems"] = second["responseItems"][:1]
    second["responseItems"][0]["imgLinkToArchive"] = "https://arquivo.pt/wayback/y"
    second.pop("nextPage")
    add_json(
        "/imagesearch", first, params={"q": "lisboa", "maxItems": "2", "offset": "0"}
    )
    add_json(
        "/imagesearch", second, params={"q": "lisboa", "maxItems": "2", "offset": "2"}
    )
    frame = client.images("lisboa", max_items=2, all_pages=True, as_polars=True)
    assert frame.height == 3


def test_images_validation(client):
    """This function checks that image search refuses more than 200 per page and an empty query."""
    with pytest.raises(ValueError, match="max_items"):
        client.images("lisboa", max_items=201)
    with pytest.raises(ValueError, match="query"):
        client.images_page("")


@responses.activate
def test_images_empty(client):
    """This function checks that no images give an empty frame."""
    add_json("/imagesearch", {"responseItems": [], "totalItems": 0})
    assert client.images("zzzzqqq").empty


# -- pages and text ------------------------------------------------------------


@responses.activate
def test_page_original_follows_redirect(client):
    """This function checks that a partial timestamp is redirected to the closest capture."""
    archived = f"{BASE}/noFrame/replay/{BP_STAMP}id_/http://www.bportugal.pt:80/"
    responses.add(
        responses.GET,
        f"{BASE}/noFrame/replay/20000512id_/{BP_URL}",
        status=307,
        headers={"Location": archived},
    )
    add_body(
        f"/noFrame/replay/{BP_STAMP}id_/http://www.bportugal.pt:80/",
        raw("replay_bportugal_id.html"),
        content_type="text/html",
        headers={"Memento-Datetime": "Thu, 11 May 2000 20:30:01 GMT"},
    )
    page = client.page(BP_URL, "2000-05-12")
    assert page.requested_timestamp == "20000512"
    assert page.timestamp == BP_STAMP
    assert page.original_url == "http://www.bportugal.pt:80/"
    assert page.archive_url == archived
    assert page.memento_datetime == dt.datetime(2000, 5, 11, 20, 30, 1, tzinfo=dt.UTC)
    assert page.captured_at == dt.datetime(2000, 5, 11, 20, 30, 1, tzinfo=dt.UTC)
    # The header names no charset; the page's <meta> says iso-8859-1.
    assert page.encoding == "iso-8859-1"
    assert "Página de exemplo" in page.text
    assert page.content.startswith(b"<!DOCTYPE HTML")


@pytest.mark.parametrize("original", [True, False])
@responses.activate
def test_page_keeps_the_query(client, original):
    """This function checks that the archived URL keeps its query string."""
    url = "http://exemplo.pt/noticia.asp?id=42&next=/noFrame/replay/2001/x"
    archived = f"{BASE}/noFrame/replay/20050102000000{'id_' * original}/{url}"
    responses.add(
        responses.GET,
        f"{BASE}/noFrame/replay/2005{'id_' * original}/{url}",
        status=307,
        headers={"Location": archived},
    )
    responses.add(responses.GET, archived, body="x", content_type="text/html")
    page = client.page(url, 2005, original=original)
    assert page.original_url == url
    assert page.archive_url == archived
    assert page.timestamp == "20050102000000"


@responses.activate
def test_page_replay_and_save(client, tmp_path):
    """This function checks that ``original=False`` asks for the replay; ``save`` writes the bytes."""
    add_body(
        f"/noFrame/replay/{BP_STAMP}/{BP_URL}",
        "<html>ok</html>",
        content_type="text/html; charset=UTF-8",
    )
    page = client.page(BP_URL, BP_STAMP, original=False)
    assert page.encoding == "UTF-8"
    assert page.memento_datetime is None
    path = page.save(tmp_path / "p.html")
    assert path.read_bytes() == b"<html>ok</html>"


@responses.activate
def test_page_redirected_elsewhere(client):
    """This function checks that a final URL outside the replay path keeps the requested capture."""
    responses.add(
        responses.GET,
        f"{BASE}/noFrame/replay/{BP_STAMP}id_/{BP_URL}",
        status=302,
        headers={"Location": f"{BASE}/notice"},
    )
    add_body("/notice", "moved", content_type="text/plain")
    page = client.page(BP_URL, BP_STAMP)
    assert (page.timestamp, page.original_url) == (BP_STAMP, BP_URL)


@responses.activate
def test_page_not_found_html(client):
    """This function checks that a replay 404 is an HTML page; its text becomes the detail."""
    add_body(
        f"/noFrame/replay/{BP_STAMP}id_/{BP_URL}",
        "<html><body><h1>Not found</h1><p>Resource not in archive</p></body></html>",
        content_type="text/html",
        status=404,
    )
    with pytest.raises(ArquivoNotFoundError, match="Not found Resource not in archive"):
        client.page(BP_URL, BP_STAMP)


@responses.activate
def test_extracted_text(client):
    """This function checks that extracted text is returned as UTF-8 text."""
    add_body(
        "/textextracted",
        raw("textextracted_bportugal.txt"),
        content_type="text/plain;charset=UTF-8",
        params={"m": f"{BP_URL}/{BP_STAMP}"},
    )
    text = client.extracted_text(BP_URL, BP_STAMP)
    assert text.startswith("Página de exemplo")


@responses.activate
def test_extracted_text_missing(client):
    """This function checks that a missing capture raises not found, with the service's message."""
    add_json("/textextracted", "error_404", status=404)
    with pytest.raises(ArquivoNotFoundError, match="Resource ID doesn't exist") as info:
        client.extracted_text("https://no-such-host-arquivo-client.pt/", BP_STAMP)
    assert info.value.status_code == 404
    assert info.value.detail.startswith("Resource ID")


# -- errors, retries and throttle ---------------------------------------------


@responses.activate
def test_bad_request(client):
    """This function checks that a 400 raises ArquivoHTTPError with the service's message."""
    add_json("/textsearch", "error_400", status=400)
    with pytest.raises(ArquivoHTTPError, match=r"\[400\]: Invalid API Request"):
        client.search("x")


@responses.activate
def test_rate_limited_is_not_retried(client):
    """This function checks that HTTP 429 raises at once, with a warning about blocking."""
    responses.add(responses.GET, f"{BASE}/textsearch", status=429, body="")
    with pytest.raises(ArquivoRateLimitError, match="permanently blocks"):
        client.search("x")
    assert len(responses.calls) == 1


@responses.activate
def test_server_errors_are_retried(client, sleeps):
    """This function checks that a 503 is retried, then the answer is used."""
    responses.add(responses.GET, f"{BASE}/textsearch", status=503, body="busy")
    add_json("/textsearch", "textsearch_bportugal")
    frame = _search(client)
    assert len(frame) == 3
    assert len(responses.calls) == 2


@responses.activate
def test_server_error_after_retries(client):
    """This function checks that persistent 500s end in ArquivoHTTPError."""
    responses.add(
        responses.GET, f"{BASE}/wayback/cdx", status=500, body="<h1>oops</h1>"
    )
    with pytest.raises(ArquivoHTTPError, match=r"\[500\]: oops"):
        client.history("bportugal.pt")
    assert len(responses.calls) == 4


@responses.activate
def test_requests_are_throttled(client, sleeps):
    """This function checks that back-to-back requests are spaced by the default rate (1 per second)."""
    add_json("/textsearch", "textsearch_bportugal")
    _search(client)
    _search(client)
    assert sleeps
    assert 0 < sleeps[-1] <= 1.0


@pytest.mark.parametrize(
    ("body", "message"),
    [("not json", "not JSON"), ("[1]", "not an object")],
)
@responses.activate
def test_bad_json(client, body, message):
    """This function checks that a success body that is not a JSON object raises."""
    add_body("/textsearch", body, content_type="application/json")
    with pytest.raises(ArquivoResponseError, match=message):
        client.search("x")


@responses.activate
def test_items_not_a_list(client):
    """This function checks that result items that are not a list of objects raise."""
    add_json("/textsearch", {"response_items": "nope"})
    with pytest.raises(ArquivoResponseError, match="response_items"):
        client.search("x")


# -- writers -------------------------------------------------------------------


@responses.activate
def test_writers(client, tmp_path):
    """This function checks that frames go to CSV, Excel and Parquet through wrapkit."""
    add_json("/textsearch", "textsearch_bportugal")
    frame = _search(client)
    csv = ArquivoClient.to_csv(frame, tmp_path / "r.csv")
    xlsx = ArquivoClient.to_excel(frame, tmp_path / "r.xlsx")
    parquet = ArquivoClient.to_parquet(pl.from_pandas(frame), tmp_path / "r.parquet")
    as_json = ArquivoClient.write(frame, tmp_path / "r.json")

    assert pd.read_csv(csv)["tstamp"].astype(str).tolist()[0] == "20001019075900"
    assert len(pd.read_excel(xlsx)) == 3
    back = pd.read_parquet(parquet)
    assert back["datetime"].iloc[0] == pd.Timestamp("2000-10-19 07:59:00", tz="UTC")
    assert as_json.read_text("utf-8").lstrip().startswith("[")


@pytest.mark.parametrize("name", ["h.csv", "h.json"])
@responses.activate
def test_polars_integers_are_written_as_integers(client, tmp_path, name):
    """This function checks that a column with a gap is written the same from polars as from pandas."""
    line = {"timestamp": "20160302221646", "length": "6195", "offset": "18978688"}
    lines = [json.dumps({**line, "status": status}) for status in ("200", "-")]
    add_body("/wayback/cdx", "\n".join(lines), content_type="text/x-ndjson")
    path = tmp_path / name
    client.write(client.history("exemplo.pt"), path)
    expected = path.read_bytes()
    client.write(client.history("exemplo.pt", as_polars=True), path)
    assert path.read_bytes() == expected


@responses.activate
def test_polars_integers_in_parquet_and_excel(client, tmp_path):
    """This function checks that a polars frame with a gap keeps its integers in Parquet and writes to Excel."""
    lines = '{"timestamp": "20160302221646", "status": "200"}\n{"url": "exemplo.pt"}'
    add_body("/wayback/cdx", lines, content_type="text/x-ndjson")
    frame = client.history("exemplo.pt", as_polars=True)
    back = pd.read_parquet(client.to_parquet(frame, tmp_path / "h.parquet"))
    assert str(back["status"].dtype) == "Int64"
    assert len(pd.read_excel(client.to_excel(frame, tmp_path / "h.xlsx"))) == 2
