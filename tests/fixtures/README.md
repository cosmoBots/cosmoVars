# Test fixtures

Files saved by real tools, to test readers against what users actually produce.

Both spreadsheets start from the same store, the `sample` of `tests/unit/test_sheets.py`
(table `geom` with `ancho`, `alto` and `nombre`), exported with
`cosmovars export <store> <file>.ods`. Saved with **LibreOffice 26.8.3.1** (Windows).

| File | Content (expected by `tests/unit/test_sheets.py`) |
|---|---|
| `libreoffice-basic.ods` | The export opened and saved by LibreOffice without changes: `soffice --headless --convert-to ods --outdir <dir> <export>.ods` (with a throwaway profile, `-env:UserInstallation=file:///<dir>`). |
| `libreoffice-edited.ods` | The export edited by hand in LibreOffice Calc, steps below. |

## Editing `libreoffice-edited.ods`

On sheet `geom`:

1. `expression` of `ancho`: `150[mm]`.
2. `description` of `alto`: `dos  espacios` (two spaces), then Ctrl+Enter (a line break
   inside the cell), then `segunda línea`. Check that autocorrect kept both spaces.
3. Select the three `status` cells (`ok`) and paste them over the three `notices` cells:
   equal neighbouring cells, which LibreOffice stores as repeated cells.
4. `expression` of `nombre`: `=1+1` (a formula; the cell shows `2`).
5. Save with Ctrl+S and choose *Use ODF Format*.

Update the version above when the fixtures are regenerated with another release.
