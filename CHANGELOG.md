# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-26

### Fixed

Every release up to 0.2.1 has the faults below. The entries say which saved
results to fetch again.

- `images`, `iter_images`, `images_page` and `arquivo images` searched the
  wrong dates unless `from_date` and `to_date` were a year or a full
  14-digit time (or a `datetime`). To any shorter date the image search adds
  the start or the end of a *year*: `to_date="2015-06"` ended on 13 June,
  `to_date=date(2015, 6, 30)` on 3 July, and `from_date="2015-06-01 12:30"`
  started in August 2018. The client now sends the exact start and end of the
  month, day, hour or minute. **Run again every saved image search with such a
  date** (a month, a day, an hour or a minute at either end). `search` and
  `history` read these dates correctly.
- `search(all_pages=True)`, `iter_search` and `arquivo search --all-pages`
  with both `from_date` and `to_date` stopped at the first empty page, without
  a word, though later pages held results. Arquivo.pt chooses the documents of
  a page first and then drops those without a capture between the dates
  ([issue 1659](https://github.com/arquivo/pwa-technologies/issues/1659), open
  at the provider), so a search of one day could return 1 result out of 13, or
  none. The client now goes on over empty pages while the service names a next
  page. It ends after 1,000 places or ten pages without a new result,
  whichever is further, and then logs a warning with the `offset` to go on
  from. It does the same for any two of a date, `site` and `collection`, which
  the service checks in the same way according to its published source code.
  Such a search can take many more requests than before: use `max_items=500`,
  which needs about a tenth of those of the default. **Run again the saved
  searches over all pages between two dates that are a few days or less
  apart**, or that used a small `max_items`. Over a month or more in which much
  was archived, with 50 results a page, an empty page is unlikely. A search
  with only one of the two dates, and no `site` or `collection`, is not
  affected.
- `search`, `iter_search`, `search_page` and `arquivo search` took a search
  that had failed inside Arquivo.pt for one that found nothing: an empty
  frame, or, over all pages, the results up to there as if they were all. When
  its search engine does not answer, the service replies HTTP 200 with no
  results, an estimate of 0 and yet a next page (read in its published source
  code; not observed live). The client now asks again up to three times and
  then raises `ArquivoResponseError`. A saved file does not show whether this
  happened: **run again any full-text search that was empty or shorter than
  expected**. A search that Arquivo.pt cuts short for lack of time still looks
  like any other.
- `history` gave a wrong time of day in `datetime` for old captures whose
  timestamp has fewer than 14 digits: `200011181019` became 10:01:09 instead
  of 10:19. It is now read to the precision given (10:19:00). `timestamp` was
  right, so a saved file need not be fetched again: **recompute `datetime` from
  `timestamp`** where that is shorter than 14 digits. `parse_timestamp` made
  the same mistake and now raises a `ValueError` for anything but 14 digits,
  as its documentation says.
- Dates without leading zeros, or with the year last, could be read as
  another period: `"2000-1-1"` as November 2000, `"2000-1-2"` as December 2000,
  `"1/5/2010"` as the year 1520. They now raise a `ValueError` that names the
  accepted form, in `from_date`, `to_date`, `closest` and the timestamp of
  `page`, `metadata` and `extracted_text`; so does a year before 1900. Run
  again any call that was given such a date.
- An option that a method does not know was ignored, so its filter was not
  applied: `history(url, filter="status:200")` returned captures of every
  status (the option is `filters`), `history(url, max_results=5000)` stopped at
  1,000 (`limit`) and `search("euro", type="pdf")` returned every type
  (`doc_type`). Such an option now raises a `ValueError` that lists the
  options. The command line refused them already. **Run again the calls that
  now raise.**
- `images`, `iter_images` and `arquivo images` with a string such as
  `site="publico.pt, sapo.pt"` left out every site after the first, because
  the image search takes the space for part of the name. `image_type` was sent
  in the same way. Spaces around names are now dropped, for all lists and all
  methods. **Run again the saved image searches with a space after a comma**;
  lists and strings without spaces were right.
- An empty list, such as `site=[]`, searched everything, as Arquivo.pt drops an
  empty filter. It now raises a `ValueError`. A list from a generator filtered
  the first page only, with `all_pages=True`; it now holds for every page.
- `history` said nothing when the answer was cut at `limit`, and the README
  promised every capture although the default is the oldest 1,000 lines. The
  client now logs a warning when as many lines come back as the limit, and the
  README names the default. The limit itself is unchanged. **Fetch again, with
  a higher `limit`, the saved histories with exactly 1,000 rows** (or exactly
  the limit asked for) if you need the later captures.
- The README, the documentation and the command line help promised one capture
  a day for a whole domain with `collapse_time=8`. Arquivo.pt compares each
  line with the one before it whatever its URL, so whole URLs can be missing.
  The texts now say so, and the client logs a warning when `collapse_time` is
  used with a prefix, host or domain. **Fetch again, without `collapse_time`,
  the saved histories made that way** if you need every URL.
- The documentation of `history` promised one row per capture. The index has a
  line for each archive file that holds a capture, so old captures can have two
  rows or more. The rows are unchanged; the README says how to count captures.
- `ArchivedPage.text`, and `arquivo page` without `--out`, turned the euro
  sign, dashes and curly quotes into control or replacement characters on pages
  that name `iso-8859-1`, `latin1` or `us-ascii` as their charset. Such pages
  are now read as windows-1252, as browsers do; the five bytes that have no
  character there stay control characters, also on pages that name
  `windows-1252`. A page that names the charset `undefined` raised a
  `UnicodeError`; it is now read as UTF-8, like any other unknown name.
  `encoding`, `content` and files saved with `save` or `--out` were right. Make
  text files taken from `text` again.
- On Windows, a table printed by a command and redirected to a file had an
  empty line after every row, and on every system one at the end. pandas skips
  these lines, so the values read from such a file are right. Files written
  with `--out` were not affected.
- `write`, `to_csv` and `to_parquet` wrote the whole numbers of a polars frame
  as decimals (status `200.0`) when a capture had no value in that column. They
  are now written as from a pandas frame. The values were right; write the file
  again if you compare these columns as text.

## [0.2.1] - 2026-12-24

### Fixed

- `search(all_pages=True)` and `iter_search` with a `fields` list that left out
  `linkToArchive`, such as `["title", "originalURL", "tstamp"]`, returned a
  single result: every result counted as a repeat of the first. They now return
  every distinct result. The client asks Arquivo.pt for `linkToArchive` as
  well, to recognise repeats, and does not return it unless you asked for it.
  If you saved such a search, run it again: the file holds one result.
- `ArchivedPage.original_url`, and the message of `arquivo page`, lost the query
  of an archived URL: `http://exemplo.pt/noticia.asp` instead of
  `http://exemplo.pt/noticia.asp?id=42`. The content, the timestamp and
  `archive_url` were right.

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`). Nothing changes for users of this package: 0.11 adds a shared update engine (`wrapkit.incremental.update_frame`) that a later release may use.
- Require wrapkit 0.10 (`wrapkit>=0.10,<0.11`). `ArquivoClient` subclasses
  `BaseClient`, so every answer is now recorded with its time and hashes and
  the client can record and replay snapshots. Files it writes through
  `wrapkit.io.write_frame` are now the same bytes on every run and operating
  system (CSV with `\n` line endings).
- The README's "Data and terms" section says that search results and capture
  metadata (URLs, titles, snippets, digests, timestamps, CDX lines) also count
  as Arquivo.pt contents under the research-only, no-distribution rule, and
  `AGENTS.md` requires made-up text in every new test fixture.

## [0.2.0] - 2026-12-18

### Changed

- Require wrapkit 0.9 (`wrapkit>=0.9,<0.10`).
- Require wrapkit 0.8 (`wrapkit>=0.8,<0.9`).
- `ArquivoClient` is built on wrapkit's `BaseClient`, which now provides the
  session handling (`close`, `with`), the User-Agent, the timeouts, the
  retries and the throttle. The constructor and its defaults, methods,
  return values, exceptions and their messages, log lines and the CLI are
  unchanged, and there is still no cache. `timeout` still takes one number
  or a `(connect, read)` pair, and requests get it as before. Small
  differences:
  - `client.timeout` holds the read timeout as a number, and a pair's
    connect timeout is in the new `client.connect_timeout` (`None` for a
    single number); `timeout` used to hold the value as given;
  - `repr(client)` shows the timeouts
    (`ArquivoClient(timeout=120.0, connect_timeout=10.0)`);
  - the client gains a `session` property and `user_agent` and `retries`
    attributes;
  - the User-Agent carries the installed distribution's version rather than
    `arquivo.__version__` (the same in an installed package);
  - a transport error (`requests.ConnectionError`, ...) is re-raised as the
    same type without the original chained to it;
  - `base_url=""` falls back to `https://arquivo.pt`.
- Require wrapkit 0.7 (`wrapkit>=0.7,<0.8`).
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- The documentation is published to GitHub Pages, at
  <https://hmorao95.github.io/arquivo-client/>: the Docs workflow deploys the
  site on pushes to `main` instead of keeping it as a run artifact.
- Every pre-commit hook is pinned to a commit SHA, and new hooks check
  `pyproject.toml` (validate-pyproject), keep `uv.lock` in step (uv-lock) and
  check the workflows (zizmor, actionlint, check-github-workflows). Git
  normalises line endings to LF (`.gitattributes`); an `.editorconfig` and a
  pull request template were added. `CLAUDE.md` now only points to
  `AGENTS.md`, which gained guidance on writing for readers and on code review.
- Code moved to the standard wrapper layout (`cli.py`, `client.py`,
  `exceptions.py`, `models.py`): the Fire CLI (`ArquivoCLI`, `main`, `cli`)
  moved from `__main__.py` to `cli.py`, and `__main__.py` now only runs `cli`;
  the console script now targets `arquivo.cli:cli`. `_version.py` is gone:
  `__version__` lives in `__init__.py` (the publish workflow's version check
  reads it there).
  Public imports from `arquivo` are unchanged.
- Every import carries a comment on what the module uses it for, and every
  docstring summary starts with "This module", "This class", "This method" or
  "This function".

### Security

- The workflows check out the repository without keeping the GitHub token in
  the Git configuration (`persist-credentials: false`), and Dependabot waits
  seven days after a release before proposing it.

## [0.1.0] - 2026-12-11

### Added

- `ArquivoClient`, a typed wrapper over the public APIs of Arquivo.pt
  (`https://arquivo.pt`), usable as a context manager.
- `search()`, `search_page()` and `iter_search()`: full-text search
  (`/textsearch`) with the documented filters (dates, sites, types,
  collections, title, language, deduplication, fields), one page or every
  page up to a hard cap of 10,000 results, skipping results repeated across
  pages.
- `metadata()` and `metadata_raw()`: the metadata of one capture
  (`/textsearch?metadata=`).
- `history()` and `history_raw()`: the CDX index of a URL (`/wayback/cdx`),
  with `match_type` (exact, prefix, host, domain), date bounds, filters,
  `collapse_time` and sorting.
- `images()`, `images_page()` and `iter_images()`: image search
  (`/imagesearch`).
- `page()`: an archived capture (original bytes or the replay), as an
  `ArchivedPage` with the capture actually served, its headers, a charset
  guess and `save()`; `extracted_text()`: the text extracted from a capture.
- Frames keep every raw field and add parsed UTC datetimes; `as_polars=True`
  everywhere; `write()`, `to_csv()`, `to_excel()` and `to_parquet()` through
  `wrapkit.io.write_frame`.
- Retries for server errors and dropped connections; HTTP 429 is raised at
  once as `ArquivoRateLimitError`. A throttle shared per host: one request per
  second by default, never above the published 250 requests per minute
  (`RATE_LIMIT`). No cache.
- `ArquivoError`, `ArquivoHTTPError`, `ArquivoNotFoundError`,
  `ArquivoRateLimitError` and `ArquivoResponseError`.
- The `arquivo` command line (python-fire): `search`, `history`, `images`,
  `metadata`, `text` and `page`, with `--out`, `--log-level`, `--log-file` and
  `--requests-per-second`.
- Network-free test suite on recorded real answers, one opt-in live test,
  Sphinx docs, CI, docs and release-triggered publish workflows.

[Unreleased]: https://github.com/hmorao95/arquivo-client/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/hmorao95/arquivo-client/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/hmorao95/arquivo-client/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/hmorao95/arquivo-client/compare/03ea963abf72...v0.2.0
[0.1.0]: https://github.com/hmorao95/arquivo-client/tree/03ea963abf72
