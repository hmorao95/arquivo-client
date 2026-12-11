# Test fixtures: source and terms

These files are small answers of the public APIs of
[Arquivo.pt](https://arquivo.pt), the Portuguese web archive run by
FCT|FCCN, recorded on 11 December 2026 for this package's tests:

| File | Request |
|---|---|
| `textsearch_bportugal.json` | `/textsearch?q=banco+de+portugal&from=2000&to=2005&maxItems=2&siteSearch=bportugal.pt` |
| `metadata_bportugal.json` | `/textsearch?metadata=https://bportugal.pt//20000511203001` |
| `metadata_missing.json` | `/textsearch?metadata=https://bportugal.pt//19000101000000` (no such capture) |
| `cdx_bportugal.jsonl` | `/wayback/cdx?url=bportugal.pt&output=json&limit=3` |
| `imagesearch_lisboa.json` | `/imagesearch?q=lisboa&maxItems=2` |
| `textextracted_bportugal.txt` | `/textextracted?m=https://bportugal.pt//20000511203001`, **made up**: the shape of the answer, none of the page's text |
| `replay_bportugal_id.html` | `/noFrame/replay/20000511203001id_/https://bportugal.pt/`, **made up**: a short ISO-8859-1 page with its charset in `<meta>`, as the real one has, and none of its content |
| `error_400.json` | `/textsearch?maxItems=1` (no query) |
| `error_404.json` | `/textextracted?m=https://no-such-host-arquivo-client.pt//20000511203001` |

No archived content is kept. The JSON answers keep Arquivo.pt's structure,
field names, URLs, timestamps, digests and counts as received, but every
title, snippet, caption, alt text and image title in them was replaced with
made-up text, and the image-search answer's page and image addresses point to
`example.pt`. The extracted text and the page are made up entirely. This
follows the terms below, which forbid modifying archived contents or passing
them on.

Source: Arquivo.pt, 11/12/2026 (the citation form its terms ask for).

Arquivo.pt's
[terms and conditions](https://sobre.arquivo.pt/en/legal-information/terms-and-conditions/)
(last updated 16 October 2026) allow use for educational, scientific or
research work only, forbid commercial use, ask that Arquivo.pt be cited as the
source with the date of access, and say accessed contents may not be modified
or forwarded to other sites. These files are kept only to test this
package; they are not part of its published distribution (the sdist and wheel
leave `tests/` out) and are not offered for any other use. They are not
covered by the package's MIT License.
