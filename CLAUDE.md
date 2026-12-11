# CLAUDE.md

This project's agent instructions live in [AGENTS.md](AGENTS.md). Read and follow
them.

@AGENTS.md

Key reminders for this repo:

- Run the full quality gate before committing (see AGENTS.md): ruff,
  ruff-format, codespell, deptry, interrogate, mypy, ty, pytest (pytest also
  checks the version agrees across pyproject, CITATION and the README) and the
  Sphinx build.
- Branch, open a PR, squash-merge when CI is green.
- Commit as the repository owner.
- Tests never hit Arquivo.pt: stub HTTP with `responses`, serving the recorded
  answers in `tests/fixtures` (credited in `tests/fixtures/NOTICE.md`). The one
  live test is marked `live` and deselected by default.
- No disk cache, by the owner's rule: every call asks the service.
- Be gentle with the service: Arquivo.pt permanently blocks IP addresses that
  exceed its limits (250 requests/60 s for search and CDX). Keep live
  exploration to a handful of requests and never retry HTTP 429.
- The service needs no key. Never commit secrets; any future credential comes
  from an environment variable.
- Releases bump the version in `pyproject.toml`, `CITATION.cff`,
  `src/arquivo/_version.py`, the README citation and `uv.lock` together.
- Data terms: keep the README "Data and terms" section true to Arquivo.pt's
  terms and conditions (research and education only, no commercial use, cite
  "Arquivo.pt" with the date of access).
