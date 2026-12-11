# arquivo-client

A typed Python wrapper for the
[public APIs](https://github.com/arquivo/pwa-technologies/wiki/APIs) of
[Arquivo.pt](https://arquivo.pt), the Portuguese web archive.

It searches the full text and the images of the archive, looks up a capture's
metadata, lists every capture of a URL from the CDX index, and fetches archived
pages and the text extracted from them. Results are
[pandas](https://pandas.pydata.org/) DataFrames that keep every raw field and
add parsed UTC datetimes, with polars output, CSV/Excel/Parquet export and a
[python-fire](https://github.com/google/python-fire) command line. No API key
is required.

```python
from arquivo import ArquivoClient

with ArquivoClient() as client:
    client.search("banco de portugal", from_date=2000, to_date=2005)
    client.history("bportugal.pt", to_date=2001)
```

The import name is `arquivo`; the distribution is `arquivo-client`. Archived
content is for educational, scientific or research use only; cite Arquivo.pt
with the date of access (see {doc}`usage` and the README's "Data and terms").

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
glossary
changelog
```
