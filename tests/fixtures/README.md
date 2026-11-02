# Test fixtures

Files saved by real tools, to test readers against what users actually produce.

| File | Tool | Content (expected by `tests/unit/test_sheets.py`) |
|---|---|---|
| `libreoffice-basic.ods` | LibreOffice Calc | Exported with `cosmovars export --format ods`, then opened and saved in LibreOffice without changes. |
| `libreoffice-edited.ods` | LibreOffice Calc | Same export with edits: `geom.ancho` expression `150[mm]`; description of `geom.alto` with two consecutive spaces and a line break; a copied block that LibreOffice stores as repeated cells; `geom.nombre` expression replaced by the formula `=1+1`. |

Add them in M2 (REQ-IO-011) and note the LibreOffice version here.
