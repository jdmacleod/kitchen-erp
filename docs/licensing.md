# Licensing

Kitchen ERP is released under the MIT License (see `LICENSE`). Everything below
exists to keep that true.

## Reference projects

Clones of other projects sit beside this repository as design references. They
are gitignored, dockerignored, refused by the commit hook, and skipped by the
PII scanner. Read them to learn how others modelled a problem; do not copy code
from them.

| Project | Upstream | Licence | May we borrow code? |
|---|---|---|---|
| cookcli | github.com/cooklang/cookcli | MIT | Yes, with attribution and the MIT notice preserved. The parser is written in-house (`07`, 3B); only the canonical test suite is vendored, see below. |
| grocy | github.com/grocy/grocy | MIT | Yes, with attribution. It is PHP, so little is directly reusable. |
| paprika-recipes | github.com/coddingtonbear/paprika-recipes | MIT | Yes, with attribution. |
| kitchenowl | github.com/TomBursch/kitchenowl | AGPL-3.0 | **No.** Ideas only. Any code, however small, would require relicensing this project. |
| mealie | github.com/mealie-recipes/mealie | AGPL-3.0 | **No.** Ideas only. This includes its ingredient parser, its unit and food tables, and its seed data files. |

"Ideas only" means: describe the approach in your own words and implement it
independently. Do not open an AGPL file and translate it line by line; that is a
derivative work. If a specific algorithm from an AGPL project is needed, look for
the paper or standard it implements and work from that.

## Third-party data and services

| Data or service | Licence or terms | Obligation |
|---|---|---|
| OpenStreetMap data (Overpass results, adopted locations, opening hours) | ODbL 1.0 | Attribute "© OpenStreetMap contributors" wherever map data or OSM-derived fields are displayed. Storing adopted attributes in the household's own database is a produced work, not a redistribution, so share-alike does not reach the database. Do not redistribute an OSM-derived dataset without ODbL. |
| Protomaps / PMTiles basemap extract | ODbL for the data; Protomaps basemap tiles require attribution per their terms | Show OSM and Protomaps attribution on the map. The extract is downloaded locally and never committed. |
| Noto Sans map label glyphs, as PBF ranges from Protomaps `basemaps-assets` (pinned commit, fetched when the `web` image is built) | SIL Open Font License 1.1 | `OFL.txt` ships beside the glyphs at `/fonts/OFL.txt` in the web image. The fonts may be redistributed with the licence, and must not be sold on their own. Only the fonts are used: the sprites in the same repository carry no stated licence, so the map's POI and town labels are drawn without icons. |
| The public `kitchen-erp-vendors` dataset (03, 1F) | ODbL 1.0 | A public vendor export is written under the ODbL, because it may carry OSM-derived fields. Each field names its source, so contributions can be checked: facts from OSM, from the vendor's own site or signage, or observed in person are welcome; facts copied from services whose terms forbid reuse (commercial map listings, for example) are not. The household's own database and household exports are not a redistribution and stay the household's. |
| Python `pmtiles` (reads the extract for place search) | BSD-3-Clause | Notice preserved. Permissive. |
| Overpass API (optional, off by default) | Public instance fair-use policy | Rate-limit, cache, identify the application in the `User-Agent`, send only public place queries. |
| Nominatim (optional, off by default) | Public usage policy: at most one request per second, a valid `User-Agent`, no bulk geocoding | Same as Overpass. Never send household data in a query beyond the address being geocoded. |
| US Bureau of Labor Statistics public data API, version 1 (optional, off by default) | US government work, public domain; the API terms of service | Show the source, the date retrieved and the statement that BLS.gov cannot vouch for the data after retrieval, wherever a figure shows. Don't use the BLS logo. At most one request a day, holding only series codes and years. |
| USDA FoodData Central | Public domain (CC0) | None. Cite the source in the ingredient suggestion UI as a courtesy. |
| Cultivar and seafood market names in `backend/app/catalog/product_facts.py` and `attributes.py` (03, 1H, 2026-10-27) | Facts, not copyrightable: common trade names of produce varieties and seafood species | Written by hand from general trade usage. Nothing is copied from the IFPS PLU database (no codes, no descriptions) or from the FDA Seafood List's tables; the FDA list (a US government work) is only the model for the `species` / `species_detail` split. |
| PostgreSQL and its official image (the base of `docker/db/Dockerfile`) | PostgreSQL Licence; the image's own scripts are MIT | Notices preserved in the image. |
| PostGIS, installed in the `db` image from the PostgreSQL project's package archive | GPL-2.0-or-later | A separate program that the database server loads; Kitchen ERP talks to it in SQL, so the GPL does not reach this project. The image is built on each host and not distributed: publishing it would mean offering PostGIS's source too. |
| Tesseract OCR | Apache-2.0 | Notice preserved in the worker image. |
| `pypdfium2` (renders the first page of a PDF receipt) | Apache-2.0 / BSD-3-Clause; bundles PDFium, BSD-3-Clause | Notice preserved. Permissive, so nothing reaches this project's licence. |
| `pillow-heif` (decodes HEIC photographs) | Apache-2.0; the wheels bundle **libheif**, LGPL-3.0 | Notice preserved. LGPL reaches the library, not the program that calls it: Kitchen ERP stays MIT because it uses libheif as a separately installed shared library, not by copying its source. Do not vendor libheif source into this repository, and do not statically link it into a redistributed binary, either of which would change that. HEIC decoding is not optional — it is the iPhone camera default — and there is no permissive decoder. |
| `zxing-cpp` (reads retail barcodes in product photos, 2L; tests also draw barcodes with it) | Apache-2.0 | Notice preserved. Permissive. It runs locally in the worker; nothing is sent anywhere. |
| Ollama and default text model `qwen2.5:14b` | MIT (Ollama), Apache-2.0 (Qwen2.5-14B, per the licence the Ollama registry carries) | Notices preserved. Model weights are downloaded locally, never committed. |
| `gpt-oss:20b` (the earlier default text model, still usable) | Apache-2.0 | Same as above. |
| `glm-ocr` (the vision transcriber, optional, off by default; 04, 2O) | MIT (model weights), Apache-2.0 (code), per the upstream repository `zai-org/GLM-OCR`; the Ollama registry carries no licence text for it | Notices preserved. Weights are downloaded by the operator onto their own model server, never committed or shipped with this project. Only the model is used, through Ollama: not the upstream pipeline, which adds PP-DocLayoutV3 (Apache-2.0). |
| Cooklang specification and its canonical test suite (vendored under `backend/tests/fixtures/cooklang/` with its licence file; `07`, 3B, Phase 3 review 2026-10-09) | MIT | Notice preserved beside the vendored suite. The parser itself is written in-house; no `cooklang` crate, binding or PyPI package is a dependency. |
| `dulwich` (reads the recipe repository's `HEAD` tree, blobs and rename history; `07`, 3A) | Apache-2.0 or GPL-2.0-or-later, dual licensed; used under Apache-2.0 | Notice preserved. Permissive under the chosen licence; the GPL option is not taken. It only reads: nothing takes a git lock or writes to the mount. |
| Example recipes under `examples/recipes/` (`07`, prerequisites) | MIT, CC0 or Apache-2.0, per file | Each file names its source and licence when it is added, in a row here. Nothing from the household's own repository is ever added. |
| The fifteen example recipes added with Phase 3 package 10 (2026-10-10), from three public Cooklang repositories: `cooklang/cookcli` (its `seed/` directory), `LiHRaM/cooklang-recipes` and `Gunde/recipes` | MIT, all three | Their licence texts are kept under `examples/LICENSES/`, and `examples/recipes/README.md` names each file's source repository and the commit it was taken at. Only files the upstream sourced to cooklang.org or wrote itself were taken; where a file transcribed a commercial recipe, the instruction prose was rewritten in our own words and the third-party URL dropped, since a bare ingredient list is not copyrightable but its wording is. Files naming a person as author were left out. |
| Two example recipes written for this repository (2026-11-19, #526): `basics/simple-syrup` and `drinks/lemonade` | This repository's own licence | Written here to show a recipe reference and a `yield:`; nothing is taken from another source. |
| `opening-hours-py` (OSM opening_hours parser) | MIT or Apache-2.0 | Notice preserved. Avoid `pyopening-hours`, which wraps `opening_hours.js` and is GPL-3.0. |
| OSRM (`osrm-backend`, the routing engine behind the `routing` Compose profile; `17`, 4B) | BSD-2-Clause (`LICENSE.TXT` in `Project-OSRM/osrm-backend`, verified 2026-10-12) | Notice preserved. Run as a separate container from the pinned upstream image, never vendored or linked; the application talks to it over HTTP and plans without it. The regional extract it is prepared from is OpenStreetMap data under the ODbL (see above): downloaded by the operator into `data/routing/`, clipped to a bounding box that is household geography, and never committed. |
| osmium-tool (`osmium extract`, clips the extract in `make routing-prepare`; `17`, 4B) | GPL-3.0 (`LICENSE` in `osmcode/osmium-tool`, verified 2026-10-12) | Used only as a host command-line tool invoked by a Makefile target, like any other GPL tool on the operator's machine. It is never a dependency of the application, never linked, never vendored and never shipped in an image, so its licence does not reach this project. If that ever changes, replace it with a permissive clipper first. |

## Recipes

Recipes live in a separate repository, `cooklang-recipes`, and are content rather
than code. That repository is **MIT**, the same as this one: a single licence
across both is simpler to reason about than a split, and MIT covers whatever
copyright actually subsists in a recipe. Creative Commons BY is the more
conventional choice for prose and remains a reasonable alternative, but it was
not taken.

What matters more than the licence is what goes in. That repository holds the
household's **real** recipes, published deliberately. The line it draws is not
between real and invented but between whose information it is: the household's
own cooking is published, other people's names, contact details and addresses are
not, and anything the household would rather keep goes in a gitignored `private/`
directory that Kitchen ERP still indexes exactly like a published recipe. Its
scanner carries a names denylist for precisely this, since a name is not a
pattern any rule can find.

On borrowing recipes: in the US an ingredient list and a bare procedure are not
copyrightable, but the expression around them is — headnotes, prose, the
particular wording of the steps, photographs, and the selection and arrangement
of a collection. A recipe taken from a book is rewritten in the contributor's own
words and the original credited in a required `source` field, which that
repository's checker enforces. Attribution is not a licence; rewriting is what
makes it lawful.

This repository must never embed the household's recipe files; it indexes them by
path and commit from a mounted read-only checkout. The only recipes tracked here
are the public, MIT-licensed examples under `examples/recipes/`, credited above.

## Dependencies

Python and JavaScript dependencies are pulled in through `uv` and `pnpm` and are
not vendored. Before adding one, check that its licence is MIT, BSD, Apache-2.0,
ISC, MPL-2.0, or similarly permissive. GPL and AGPL libraries are not acceptable
in the application; LGPL is acceptable only as a dynamically linked dependency
that is not modified.
