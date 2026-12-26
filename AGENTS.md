# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`arquivo-client` (import name `arquivo`, command `arquivo`) is a small, typed
Python wrapper around the public APIs of Arquivo.pt, the Portuguese web archive
(`https://arquivo.pt`, documented at
<https://github.com/arquivo/pwa-technologies/wiki/APIs>). It covers five
services: full-text search and the metadata lookup (`/textsearch`), image
search (`/imagesearch`), the CDX index (`/wayback/cdx`), replay
(`/noFrame/replay`) and extracted text (`/textextracted`). Results are pandas
DataFrames that keep the raw fields and add parsed UTC datetimes, with polars
output, CSV/Excel/Parquet export and a python-fire CLI.

Layout:

- `src/arquivo/`: the package.
  - `client.py`: `ArquivoClient`, the whole HTTP and data layer, plus the
    parameter builders, the pager and the frame builders.
  - `models.py`: `ArchivedPage`, the option `TypedDict`s (`SearchFilters`,
    `ImageFilters`, `HistoryFilters`) and the timestamp helpers
    (`api_timestamp`, `parse_timestamp`).
  - `exceptions.py`: `ArquivoError` and its subclasses.
  - `cli.py`: the Fire CLI (`ArquivoCLI`; `main`, which returns the
    command's value for callers and tests; `cli`, the console-script entry
    point (`arquivo = "arquivo.cli:cli"`), which writes UTF-8 to pipes and
    returns `None` so a successful command exits 0).
  - `__main__.py`: only imports `cli` and runs it, for `python -m arquivo`.
  - `__init__.py`: re-exports the public API and defines `__version__`;
    `py.typed` marks it typed.
- `tests/`: network-mocked pytest suite; `tests/fixtures/` holds real answers
  recorded on 2026-12-11 with all archived content replaced by made-up text
  (two files made up entirely), credited in
  `tests/fixtures/NOTICE.md`.
- `docs/`: the Sphinx site (built in CI, published to GitHub Pages).
- `examples/`: runnable examples (they call the live service).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12`): the package logger and CLI logging, the CLI
runner (`wrapkit.cli.run`), `set_parse_fns` and `resolve_out`, the client base
class (`wrapkit.client.BaseClient`: the session, User-Agent, timeouts, retries
and throttle), polars conversion and every frame
write (`wrapkit.io.write_frame`; write frames only through it). Fix shared
bugs there, release it to PyPI, then raise the bound here. Do not use
`wrapkit.cache`: this package has no cache, by the owner's rule.

## Setup

Managed with [uv](https://docs.astral.sh/uv/). One command:

```bash
uv sync
```

`.python-version` pins the local environment to Python 3.12, the minimum
supported version. CI sets `UV_PYTHON` for each job (3.12 for the checks,
3.12 and 3.13 for the tests). Keep that variable.

On Windows, deep checkout paths break mypy and deptry ("filename too long"):
run `git config core.longpaths true`, and point uv at a short environment path
outside the project with `UV_PROJECT_ENVIRONMENT`.

```bash
uv run arquivo history bportugal.pt --limit 5
uv run python -m arquivo --help
```

The APIs are public: no key or other secret is needed. Never commit secrets;
should a credential ever be needed, read it from an environment variable.

Be gentle with the service: Arquivo.pt permanently blocks IP addresses that
exceed its limits (250 requests per 60 s for search and CDX). Keep live
exploration to a handful of requests, and never retry HTTP 429.

## Quality gate (must pass before every commit)

CI runs exactly these; run them locally first:

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # coverage >= 95%; checks pyproject == CITATION == README
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
```

`uvx pre-commit run --all-files` runs the hooks in `.pre-commit-config.yaml`
(install them once with `uvx pre-commit install`). Besides ruff, codespell,
mypy, ty and the whitespace checks, they validate `pyproject.toml`
(validate-pyproject), keep `uv.lock` in step with it (uv-lock), and check the
workflows with zizmor, actionlint and check-github-workflows. Every hook is
pinned to a commit SHA; the ruff and codespell hooks match the versions in
`uv.lock`.

`docs/usage.md` mirrors the README from "Usage" to "Errors": keep them in step
when a feature changes.

Do not weaken the gate to make it pass. Fix the code, or if a rule is genuinely
wrong for a case, add a narrowly-scoped ignore with a comment explaining why.

## Conventions

- **Docstrings**: Google style: a summary line, an explanatory paragraph where
  useful, then `Args:` / `Returns:` / `Raises:` (`Yields:` for generators).
  `interrogate` and the ruff `D`/`DOC` rules enforce this.
- **Typing**: `mypy --strict` and `ty check` must pass. Keyword options are
  typed with `Unpack[...]` of the `TypedDict`s in `models.py`; frame methods
  have `as_polars` overloads.
- **Exceptions**: assign the message to a `msg` variable, then `raise` (ruff
  `EM`). Package errors derive from `ArquivoError`; 404 is
  `ArquivoNotFoundError`, 429 `ArquivoRateLimitError`, any other refused
  request `ArquivoHTTPError`, a malformed success answer
  `ArquivoResponseError`. Bad arguments raise `ValueError` before any request.
- **HTTP**: `ArquivoClient` subclasses wrapkit's `BaseClient` and declares
  its settings as class attributes: `rate_limit` (`RATE_LIMIT`, 250 per
  minute; the constructor's default rate is one request per second),
  `retry_policy` (`RETRY_POLICY` retries 5xx and transport errors only; never
  add 429 to it) and `force_user_agent` (the User-Agent goes on every
  request, a caller's session too). A `timeout` pair is split into
  `connect_timeout` and `timeout`. Every request goes through
  `ArquivoClient._request`, which calls `BaseClient._send`; the hooks keep the
  rest: `_check` maps error answers to the package's errors,
  `_throttle_key` shares one throttle per `host[:port]`, and `_announce` logs
  the URL-encoded query. `response_encoding` is off: each method sets UTF-8
  where it reads text. Never pass `cache_dir` or `cache=True` to the base
  class.
- **Frames**: raw field names are kept as the service sends them (camelCase);
  added columns are snake_case datetimes placed first. Timestamps stay as
  text next to them.
- **No cache**: every call asks the service. Keep only in-memory state.
- **Line length**: formatter targets 88; `E501` allows up to 150.

## Writing for human readers

Code comments, docstrings, docs, changelog entries, commit messages and PR
descriptions are read later by people who were not in the session that wrote
them. Write for those readers.

- Base public text on the final code and on facts you have checked. Describe
  the behaviour a user sees, or the problem being fixed, before the
  implementation, and use the real names of functions, files and parameters.
- Leave out abandoned approaches, intermediate edits, tool use, the local
  commands you ran, branch or draft status and the history of the session,
  unless the reader needs them to understand the change.
- A PR description says what changed and why. Do not list the checks CI
  already runs; do mention what CI cannot show, such as a run against the live
  service or a decision about the data terms.
- Keep existing comments that are still useful; change them only when the
  change makes them wrong.
- Before finishing, reread every text you changed as someone who has none of
  the session's context.

## Code review

- Be thorough: report bugs, regressions, weak or missing tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings and order them by severity. Give the file and line for
  each, and mark it blocking or non-blocking.
- Review the change, not the codebase: do not report unrelated issues that
  were there before it. Do not hold human authors to rules meant only for
  agent sessions.

## The API, as found (verified 2026-12-11)

- **Limits** (APIs wiki page): 250 requests/60 s per IP for textsearch and
  CDX, 400 for imagesearch and Memento, 4,000 for `/wayback` and
  `/noFrame/replay`; over the limit, HTTP 429, and "IP addresses that exceed
  these limits will be permanently blocked". `textextracted` has no stated
  limit. The client applies 250/min to everything (one host, one throttle).
- **Full-text search** can be slow: 3 s to 30 s or more for a couple of
  results, so the read timeout is 120 s. `maxItems` is capped at 500.
- It returns **more items than `maxItems`** (3 for `maxItems=2`, 31 for
  `maxItems=20`, apparently from its default `dedupValue=2` grouping) while
  `next_page` still advances `offset` by `maxItems`, so pages overlap; the
  pager skips repeats by `linkToArchive`. With `fields`, the service sends only
  the fields named, so `iter_search` adds `linkToArchive` to the request and
  drops it from the results when the caller did not name it.
- With both `from` and `to`, pages can be **short or empty before the last
  one** (<https://github.com/arquivo/pwa-technologies/issues/1659>): the
  service picks `maxItems` documents and then drops those without a capture
  that meets the dates, `siteSearch` and `collection` together.
  `estimated_nr_results` counts documents before both this and the
  deduplication, so the last pages can be empty too. `_paginate` therefore
  goes on over empty pages, up to a bounded gap (`_GAP_PLACES`,
  `_GAP_PAGES`). The image search drops nothing and names a `nextPage` on
  every page, the last included, so there an empty page is the end.
- A full-text search that **fails inside the service** (its search engine does
  not answer) comes as HTTP 200 with no items, `estimated_nr_results` 0 and a
  `next_page`; a search that finds nothing has no `next_page`. Read in the
  published source and tests of the service
  (<https://github.com/arquivo/page-search-api>), not seen live.
  `_retry_answer` retries such an answer and `search_page` then raises.
- `to=2005` is echoed in `request_parameters` as `20051231235959` (the end of
  the period, not the start, whatever older documentation says); `from=2000`
  as `20000000000000`.
- `originalURL` in search results is normalised (`https://bportugal.pt/`) while
  the CDX index holds `http://www.bportugal.pt:80/` for the same capture.
- `digest` is an MD5 in hex in search results but a base32 SHA-1 in metadata
  and CDX for the same capture.
- `metadata=` with no capture at that exact timestamp answers **HTTP 200 with
  empty `response_items`** (not the documented 404); the client raises
  `ArquivoNotFoundError`. A missing `q` gets HTTP 400 with JSON
  `{message, httpStatus, timestamp}`.
- `textextracted` for a missing capture answers HTTP 404 with the same JSON
  error shape; its success body is `text/plain;charset=UTF-8`.
- **CDX** answers `output=json` as NDJSON (`text/x-ndjson`), every value a
  string (`status`, `length`, `offset`); no capture is an empty 200 body.
  `limit` is capped at 100,000 (also the default when omitted). Old captures
  have a line per archive file (60 lines for 28 captures of bportugal.pt in
  2000) and some have timestamps of 12 digits. `collapseTime` compares each
  line with the one before it by timestamp prefix and status only, not by URL.
- **Image search dates**: `from` and `to` are read as meant only as a year or
  as 14 digits. To any other length the service adds `0101000000` or
  `1231235959` and reads the result leniently (`to=201506` ends on 13 June,
  `to=20150630` on 3 July), so `_image_stamp` completes them.
- **Image search**: `maxItems` capped at 200; `imgTitle`, `imgAlt`,
  `imgCaption` and `collection` are lists; `imgDigest` (64 hex characters)
  comes by default although the docs list it as hidden; `safeSearch` is on by
  default; the default `to` is the end of last year.
- **Replay**: a timestamp prefix or a timestamp without a capture gets a 307
  to the closest capture (`/noFrame/replay/{ts}id_/{archived url}`), and that
  redirect may shorten the timestamp to 12 digits (`2000` went to
  `200101182100`, the archived URL rewritten to `http://www.bportugal.pt:80/`);
  the
  `Content-Type` header often names no charset while the archived HTML says
  `iso-8859-1`, so `ArchivedPage.encoding` also reads the `<meta>` tag. Replay
  sends `Memento-Datetime` and a `Link` header.
- All timestamps are UTC crawl times (`YYYYMMDDhhmmss`), not publication times.
- On Windows, Python writes piped output in cp1252; `cli()` switches piped
  stdout and stderr to UTF-8 so Portuguese text survives `|` and `>`.

## Tests

- Never hit the network. HTTP is stubbed with `responses`, serving the
  recorded answers in `tests/fixtures/`. Register routes with
  `tests/conftest.py`'s `add_json` and `add_body` (with `params=` for an exact
  query); unregistered URLs fail the test.
- A test that needs another answer edits a `load()`ed fixture in memory. To
  add a fixture, record one small real answer (a handful of requests at most),
  trim it and list it in `tests/fixtures/NOTICE.md`. Before committing it,
  replace every archived page text, extracted text, title, snippet, caption
  and alt text with made-up text; never commit archived text, titles or
  snippets.
- CLI tests drive `arquivo.cli.main([...])` with an argv list; each test
  runs in a temporary folder, so `outputs/` lands there.
- The autouse fixtures record wrapkit's sleeps and reset the shared throttle
  (`wrapkit.testing`'s `wrapkit_sleeps` and `wrapkit_fresh_throttles`).
- `tests/test_live.py` is marked `live` (deselected by default; run with
  `uv run pytest -m live`, two requests).

## Dependencies

- Add runtime deps with `uv add <pkg>`; dev/typing deps go in the `dev`/`typing`
  groups in `pyproject.toml`.
- A dependency used only at runtime by pandas (e.g. `pyarrow`) must be added to
  `[tool.deptry.per_rule_ignores] DEP002`, since it is not imported directly.

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release, and
keep the README "Data and terms" section true to Arquivo.pt's terms and
conditions (<https://sobre.arquivo.pt/en/legal-information/terms-and-conditions/>):
educational, scientific or research use only, no commercial use, no
distribution or modification of contents, cite `[source: Arquivo.pt,
dd/mm/yyyy]`. The MIT License covers the code only; the package ships no
archived content (the sdist and wheel leave `tests/` out).

## Git and releases

- Work on a branch (`feature/…`, `fix/…`, `chore/…`), open a PR, and squash-merge
  once CI is green.
- **Commit as the repo owner.** Do not skip hooks or bypass signing.
- **Releasing** (SemVer): after merging to `main`,
  1. move the `[Unreleased]` changelog items under a new `## [X.Y.Z] - <date>`
     section and update the compare links at the bottom;
  2. bump the version in **`pyproject.toml`**, **`CITATION.cff`** (`version` and
     `date-released`), **`src/arquivo/__init__.py`** (`__version__`), the README
     citation line, and **`uv.lock`** (`uv lock`);
  3. commit, push, wait for CI;
  4. `git tag -a vX.Y.Z` and `gh release create vX.Y.Z`.
- Publishing a GitHub release runs `.github/workflows/publish.yml` (no manual
  trigger), which checks that the tag, `pyproject`, `CITATION` and
  `__version__` agree, then runs `uv build` and `uv publish` through PyPI
  Trusted Publishing. Actions are pinned to commit SHAs; Dependabot keeps them
  current.
