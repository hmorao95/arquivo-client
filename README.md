# arquivo-client
*This project is independent and not affiliated with or endorsed by Arquivo.pt or the Foundation for Science and Technology (FCT).*
*It was built to make research data extraction from Arquivo.pt less burdensome and more reproducible: every request is rate-limited, logged and recorded with its provenance.*

[![PyPI](https://img.shields.io/pypi/v/arquivo-client.svg)](https://pypi.org/project/arquivo-client/)
[![Downloads](https://static.pepy.tech/badge/arquivo-client/month)](https://pepy.tech/projects/arquivo-client)
[![GitHub release](https://img.shields.io/github/v/release/hmorao95/arquivo-client)](https://github.com/hmorao95/arquivo-client/releases)
[![CI](https://github.com/hmorao95/arquivo-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/arquivo-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/arquivo-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/arquivo-client/actions/workflows/docs.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
[![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)](https://keepachangelog.com)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://opensource.org/license/mit)

A typed Python wrapper for the [public APIs](https://github.com/arquivo/pwa-technologies/wiki/APIs)
of [Arquivo.pt](https://arquivo.pt), the Portuguese web archive.

Arquivo.pt has preserved the Portuguese web (and much else) since 1996. Its
keyless APIs search the full text and the images of billions of archived
pages, list every capture of a URL, and serve the archived pages and the text
extracted from them. This wrapper:

- Searches the full text (`search`) with the documented filters: dates, sites,
  document types, collections, title, language and deduplication; one page or
  every page up to a hard cap.
- Looks up one capture's metadata (`metadata`): size, HTTP status, ARC/WARC
  file and offset.
- Lists the captures of a URL, or of a prefix, host or domain, from the CDX
  index (`history`).
- Searches the archived images (`images`).
- Fetches an archived page, as archived or as replayed (`page`), and the text
  Arquivo.pt extracted from it (`extracted_text`).
- Returns pandas DataFrames that keep every raw field and add parsed UTC
  datetimes (or polars, with `as_polars=True`), and writes CSV, Excel or
  Parquet.
- Keeps well under the published request limit, retries server errors and
  never retries HTTP 429. There is no cache.
- Is fully typed (strict `mypy` and `ty`, PEP 561 `py.typed`).

No API key required.

## Installation

Python 3.12 or newer is required.

```bash
uv add arquivo-client
# or
pip install arquivo-client
```

Try it: the oldest captures of the Banco de Portugal's site, then a search.

```bash
arquivo history bportugal.pt --limit 5
arquivo search "banco de portugal" --from-date 2000 --to-date 2005 --max-items 20 --out results.csv
```

## Usage

```python
from arquivo import ArquivoClient

# Use as a context manager so the HTTP session is closed for you.
with ArquivoClient() as client:
    # Full-text search: one page of up to 50 results (maxItems, up to 500).
    hits = client.search("banco de portugal", from_date=2000, to_date=2005)
    hits[["datetime", "title", "originalURL", "linkToArchive"]]

    # Filters: sites (*.host includes subdomains), types, collections, language.
    client.search("relatório anual", site="bportugal.pt", doc_type="pdf")

    # Every page, up to max_results (hard cap 10,000).
    client.search("euro", to_date=2002, max_items=500, all_pages=True, max_results=2000)

    # One capture's metadata (exact 14-digit timestamp).
    client.metadata("https://bportugal.pt/", "20000511203001")

    # The captures of a URL, or of a whole domain, from the CDX index: the
    # oldest 1,000 lines, unless limit says otherwise (up to 100,000).
    client.history("bportugal.pt", to_date=2001)
    client.history(
        "bportugal.pt", match_type="domain", filters="status:200", limit=5000
    )

    # Image search.
    client.images("lisboa", from_date=2010, size="lg", max_items=20)

    # The archived page (the closest capture to the timestamp) and its text.
    page = client.page("https://bportugal.pt/", "20000511203001")
    page.timestamp, page.content_type, page.encoding
    page.text  # decoded with the page's charset (iso-8859-1 as windows-1252)
    page.save("bportugal-2000.html")
    client.extracted_text("https://bportugal.pt/", "20000511203001")

    # Any frame to a file.
    client.to_csv(hits, "hits.csv")
    client.to_excel(hits, "hits.xlsx")
    client.to_parquet(hits, "hits.parquet")
```

What the options mean:

- **Dates** (`from_date`, `to_date`, `closest`) take a timestamp prefix as
  text or a number (`2000`, `"2000-05"`, `"2000-05-11"`, `"20000511203001"`),
  a `date` or a `datetime` (converted to UTC). A short `to_date` is the *end*
  of its period: `2005` keeps all of 2005, `"2005-06"` all of June and
  `date(2005, 6, 30)` the whole day. A `datetime` is an exact moment, even at
  midnight.
- **Timestamps** of captures are 14 digits, `YYYYMMDDhhmmss`, in UTC, and are
  the time of the *crawl*, not of publication. In `history`, some old captures
  have fewer (`200011181019`, without the seconds); `datetime` then holds the
  start of the minute, hour or day given. `metadata` and
  `extracted_text` need the exact one (take it from `history` or `search`);
  `page` accepts a prefix and is redirected to the closest capture.
- **Lists** (`site`, `doc_type`, `collection`, `fields`, `image_type`) take
  one name, a comma-separated string (spaces after the commas are fine), or a
  list or other collection of names. An empty one is refused: leave the option
  out to search everything.
- **Paging**: `max_items` and `offset` choose one page; `all_pages=True`
  follows the pages until `max_results` (default 1,000, at most 10,000). The
  service often returns more results than asked (31 for `max_items=20`) and its
  pages overlap, so results already seen are skipped. Results are told apart by
  `linkToArchive`: with `fields`, it is asked for too, and left out of the
  result unless you named it. `iter_search` and `iter_images` yield results
  lazily, one request per page.
- **Searches between two dates**: with both `from_date` and `to_date`,
  Arquivo.pt chooses the documents of a page first and then drops those
  without a capture between the dates
  ([their issue 1659](https://github.com/arquivo/pwa-technologies/issues/1659)).
  For a day or a few days, one page can hold very few results, or none, while
  later pages have more. Use `all_pages=True`, which goes on over empty pages,
  and `max_items=500`: with small pages the same search takes many more
  requests. It ends after 1,000 places or ten pages (whichever is further)
  without a new result, with a warning in the log that names the `offset` to
  go on from. The same holds for any two of a date, `site` and `collection`.
- **History**: `history` returns at most `limit` lines of the index, oldest
  first: 1,000 by default, 100,000 at most. When the answer is as long as the
  limit, a warning in the log says that there may be more. The index has a line
  for each archive file that holds a capture, so an old capture can have two
  rows or more (same `url`, `timestamp` and `digest`, another `filename`), and
  they count towards the limit. To count captures, first use
  `drop_duplicates(["url", "timestamp", "digest"])`.
- **`collapse_time`** drops a line whose status and first digits of the
  timestamp are those of the line before it: for one URL, `8` keeps about one
  capture a day. It does not compare the URL, so with `match_type` `prefix`,
  `host` or `domain` it also drops whole URLs that were captured on the same
  day as the one before them in the list; a warning in the log says so. For one
  capture a day of each page, leave it out there and keep the first row of each
  `urlkey` and day.
- `search_page`, `images_page`, `metadata_raw` and `history_raw` return the
  decoded answers as the service sent them.

## Output

Each frame keeps every field the service sent, under its own name, and adds
parsed UTC datetimes (`datetime64[ns, UTC]`) in front:

| Method | Added | Raw fields |
|---|---|---|
| `search` | `datetime` (from `tstamp`) | `title`, `originalURL`, `linkToArchive`, `tstamp`, `digest`, `mimeType`, `linkToScreenshot`, `linkToNoFrame`, `linkToExtractedText`, `linkToMetadata`, `linkToOriginalFile`, `snippet` (with `<em>` highlights), `collection` |
| `metadata` | `datetime` | the search fields plus `contentLength`, `statusCode`, `fileName`, `offset` (nullable integers) |
| `history` | `datetime` (from `timestamp`) | `urlkey`, `timestamp`, `url`, `mime`, `status`, `digest`, `length`, `offset`, `filename`, `collection`, `source`, `source-coll`; `status`, `length` and `offset` are nullable integers |
| `images` | `img_datetime`, `page_datetime` | `imgSrc`, `imgWidth`, `imgHeight`, `imgTitle`, `imgAlt`, `imgCaption`, `imgTstamp`, `imgMimeType`, `imgLinkToArchive`, `imgDigest`, `pageURL`, `pageTstamp`, `pageTitle`, `pageLinkToArchive`, `collection`; list fields are joined with `" | "` |

The timestamps stay as text, ready for `page`, `metadata` and
`extracted_text`. An empty result has every column. `as_polars=True` returns a
`polars.DataFrame` (install the `polars` extra:
`pip install "arquivo-client[polars]"`). Excel output drops the time zone (the
times stay UTC).

## Request limits

Arquivo.pt publishes per-IP limits (<https://github.com/arquivo/pwa-technologies/wiki/APIs>,
read 11 December 2026): **250 requests per 60 s** for the full-text search and
the CDX server, 400 for the image search and Memento, 4,000 for replay. A
client over the limit gets HTTP 429 and "must decrease its access rate", and
"IP addresses that exceed these limits will be permanently blocked from using
Arquivo.pt".

All the services share one host, so this client takes the strictest limit,
250 per minute, as a hard ceiling (`arquivo.RATE_LIMIT`) and by default sends
**one request per second**, well under it. Every request waits its turn,
retries included; all clients in one Python process share the budget;
separate processes are not coordinated.

```python
ArquivoClient(requests_per_second=0.5)  # slower: one request every 2 s
ArquivoClient(requests_per_second=None)  # up to the limit, 250 per minute
```

Asking for more than the limit raises `wrapkit.http.RateLimitError`. Server
errors (5xx) and dropped connections are retried up to three times with a
growing pause. HTTP 429 is never retried: it raises
`arquivo.ArquivoRateLimitError` at once. Full-text searches can take half a
minute, so the read timeout is two minutes (`timeout=(10, 120)`).

## Command line

The CLI is generated from the library with
[python-fire](https://github.com/google/python-fire). Run `arquivo --help`, or
`arquivo search --help`, to see every flag (`python -m arquivo` works too;
inside a uv project, prefix with `uv run`).

```bash
# Full-text search, to stdout as CSV or to a file
arquivo search "banco de portugal" --from-date 2000 --to-date 2005 --max-items 20 --out results.csv
arquivo search euro --site bportugal.pt --doc-type pdf --all-pages --max-results 200

# Captures of a URL (CDX), one a day, and of a whole domain
arquivo history bportugal.pt
arquivo history bportugal.pt --collapse-time 8 --cdx-filter status:200
arquivo history bportugal.pt --match-type domain --cdx-filter status:200 --limit 20000

# Image search
arquivo images lisboa --size lg --max-items 10

# One capture: metadata, extracted text, the page itself
arquivo metadata https://bportugal.pt/ 20000511203001
arquivo text https://bportugal.pt/ 20000511203001
arquivo page https://bportugal.pt/ 20000511203001 --out page.html

# Progress on stderr and a full debug log
arquivo --log-level info --log-file arquivo.log history bportugal.pt
```

Tables print as CSV; `--out` writes CSV, Excel, Parquet or JSON by extension.
A bare file name (`results.csv`) is written under `outputs/`; a path with a
folder is used as given. `page --out` saves the bytes unchanged; without it the
decoded page is printed. Piped or redirected output is UTF-8. A service error, a capture not found or an invalid
argument prints a one-line `Error: ...` message and exits with status 1; the
traceback goes to the log.

## Logging

The library logs to the `arquivo` logger and stays silent until you attach a
handler: each request (its path and query, HTTP status and time) at `DEBUG`,
one summary per call at `INFO`, retries and results that may be incomplete at
`WARNING`.

```python
import logging

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("arquivo").setLevel(logging.INFO)
```

## Errors

Every package error derives from `arquivo.ArquivoError`. A refused request
raises `arquivo.ArquivoHTTPError` (with `status_code`, `url` and the service's
message in `detail`); a missing capture or text raises its subclass
`ArquivoNotFoundError` (also for a metadata lookup that finds nothing, which
the service answers with HTTP 200 and no items); HTTP 429 raises
`ArquivoRateLimitError`. A success answer in an unexpected shape raises
`ArquivoResponseError` (also a `ValueError`). So does a full-text search whose
answer shows that Arquivo.pt's search engine did not reply (HTTP 200, nothing
found, and yet a next page), once three retries have not helped. Bad arguments,
an option the method does not know among them, raise `ValueError` before any
request is sent.

## Documentation

A Sphinx site (installation, usage guide, API reference, glossary and
changelog) lives in `docs/`. Build it with
`uv run --group docs sphinx-build docs docs/_build/html`, then open
`docs/_build/html/index.html`. CI builds it on every push and pull request,
with warnings as errors and publishes it to
<https://hmorao95.github.io/arquivo-client/> from `main`.

## Development

See AGENTS.md for the conventions and the full quality gate, which CI runs on
every push and pull request:

```bash
uv sync                                                 # .venv with the dev + typing groups
uv run ruff check .                                     # lint
uv run ruff format --check .                            # formatting
uv run codespell src tests docs README.md CHANGELOG.md  # spelling
uv run deptry src                                       # dependency hygiene
uv run interrogate -c pyproject.toml src tests          # docstring coverage >= 95%
uv run mypy                                             # strict type checking
uv run ty check                                         # second type checker
uv run pytest                                           # tests + coverage >= 95%
uv run --group docs sphinx-build -W -b html docs docs/_build/html  # docs site
```

The tests never touch the network: they stub HTTP with
[`responses`](https://github.com/getsentry/responses) and serve a few small
real answers recorded from Arquivo.pt (`tests/fixtures`, credited in
`tests/fixtures/NOTICE.md`). One smoke test of the live service (two requests)
is marked `live` and deselected by default: `uv run pytest -m live`.

In a clone, `uv sync` uses Python 3.12, set in `.python-version`.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *arquivo-client* (version 0.3.0). https://github.com/hmorao95/arquivo-client

Please also cite Arquivo.pt as the source of the archived content (see below).

## Data and terms

The MIT License covers this code only, not the archived content. Arquivo.pt
is managed and operated by FCT|FCCN. Its
[terms and conditions](https://sobre.arquivo.pt/en/legal-information/terms-and-conditions/)
(last updated 16 October 2026, read 11 December 2026) say that:

- access is intended to support work of an **educational, scientific or
  research** nature, and **use for commercial purposes is strictly
  forbidden**;
- accessed contents may not be used for commercial purposes or for
  distribution, nor be modified or forwarded to other sites;
- contents are defined as all information on the site, including "any other
  data that is an integral part of the website", so search results and
  capture metadata (URLs, titles, snippets, digests, timestamps, CDX lines)
  also count as archive contents: they fall under the same research-only,
  no-distribution rule, including what you export to CSV, Excel or Parquet;
- users must comply with the applicable law, copyright included: the archived
  pages, texts and images belong to their authors and rights holders, not to
  Arquivo.pt;
- users must **cite Arquivo.pt as the source with the date of access**, in the
  form `[source: Arquivo.pt, dd/mm/yyyy]`;
- contents are made available "as is", and FCT|FCCN is not responsible for
  the use made of them.

The API pages add the request limits above, including the permanent block of
IP addresses that exceed them. The package ships no archived content; the test
fixtures are a few short answers of the APIs, kept for the tests only and left
out of the published package. Not affiliated with or endorsed by Arquivo.pt or
FCT|FCCN.
