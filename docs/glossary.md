# Glossary

```{glossary}
capture
  One copy of a URL as the crawler fetched it at one moment, identified by the
  URL and a {term}`timestamp`. A URL usually has many captures.

timestamp
  The UTC time of a {term}`capture`'s crawl, written `YYYYMMDDhhmmss`
  (`20000511203001`). Filters accept a prefix (`2000`, `200005`). It is not
  the publication date of the page.

full-text search
  `/textsearch?q=...`: pages whose text matches the query. See
  {py:meth}`~arquivo.ArquivoClient.search`.

metadata
  `/textsearch?metadata=<url>/<timestamp>`: one capture's record, with its size,
  HTTP status and ARC/WARC file. See {py:meth}`~arquivo.ArquivoClient.metadata`.

CDX
  The capture index of the archive (`/wayback/cdx`), one line for each archive
  file that holds a {term}`capture`, with its `urlkey`, timestamp, MIME type,
  status, digest and file location. A capture held in several files has several
  lines. See {py:meth}`~arquivo.ArquivoClient.history`.

match type
  How the CDX server reads the URL: `exact`, `prefix` (everything under a
  path), `host` or `domain` (the host and its subdomains).

replay
  `/noFrame/replay/<timestamp>/<url>`: the archived page with its links
  rewritten into the archive; with `id_` after the timestamp, the original
  bytes. See {py:meth}`~arquivo.ArquivoClient.page`.

extracted text
  `/textextracted?m=<url>/<timestamp>`: the plain text Arquivo.pt extracted
  from a capture. See {py:meth}`~arquivo.ArquivoClient.extracted_text`.

collection
  The crawl or acquisition a capture belongs to (for example `IA`, from the
  Internet Archive, or `AWP16`, a broad crawl).
```
