# Third-party software

Direct Panel itself is MIT licensed (see `LICENSE`). It uses the following software, unmodified, under their own licences.
All are compatible with distributing this project under MIT. Full licence texts ship inside each package
(Python: `site-packages/*/LICENSE*`, Node: `node_modules/*/LICENSE*`) and are linked below.

## Bundled in this repository
| Component | Where | Licence |
|---|---|---|
| Vazirmatn font | `static/fonts/Vazirmatn.woff2` | SIL Open Font License 1.1 (`static/fonts/OFL.txt`) |
| Konva 10 (built into `static/js/studio/`) | browser image maker | MIT |
| Mediabunny, @mediabunny/aac-encoder (built into `static/js/studio/`) | browser video editor | MPL-2.0 (file-level copyleft: their source files stay MPL; source at https://github.com/Vanilagy/mediabunny) |

## Python (installed in the web image, `requirements.txt`)
| Package | Licence |
|---|---|
| Django, asgiref, sqlparse, idna, pycparser | BSD-3-Clause |
| psycopg, psycopg-binary | LGPL-3.0 (used as an unmodified dynamic library) |
| jalali_core | LGPL-2.1-or-later (unmodified library) |
| cryptography | Apache-2.0 OR BSD-3-Clause |
| requests | Apache-2.0 |
| packaging | Apache-2.0 OR BSD-2-Clause |
| certifi | MPL-2.0 |
| gunicorn, urllib3, charset-normalizer | MIT |
| cffi | MIT-0 |
| jdatetime, typing_extensions | PSF-2.0 |

## Node (WhatsApp sidecar `wa/`, installed from `wa/package-lock.json`)
Baileys, qrcode, pino, libsignal and most dependencies are MIT; others are BSD-3-Clause, ISC, Apache-2.0 (`long`),
BlueOak-1.0.0 (`lru-cache`) and 0BSD (`tslib`).

## Container images
postgres (PostgreSQL License), caddy (Apache-2.0), python and node official images (their respective licences).

## Services
Instagram is reached through Zernio (https://zernio.com), a paid third-party API under its own terms. WhatsApp Web
automation (Baileys) is unofficial and not affiliated with or endorsed by WhatsApp/Meta.
