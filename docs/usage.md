# Usage

## Searching, history, pages and text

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
