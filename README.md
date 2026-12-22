# UMake

`umake` is a simple command line tool to convert files from one format to another.

It is best illustrated with an example: if you have a file called `file.docx`
and you want to convert it to `file.pdf`, you can use `umake` to do it.

```bash
umake file.pdf
```

This will call `libreoffice` on the command line to convert the file to `pdf`.

Currently supported transformations:

- `SVG` to `PNG`/`PDF`: `umake file.png` or `umake file.pdf` (uses [inkscape](https://inkscape.org/) on the command line)
- `DOCX`/`DOC`/`ODT`/`RTF`/`PPTX`/`PPT` to `PDF`: `umake file.pdf` (uses `libreoffice` on the command line)
- `XLSX`/`XLS`/`ODS` to `CSV`: `umake file.csv` (uses `libreoffice` on the command line)
- `TEX` to `PDF`: `umake file.pdf` (uses `xelatex` on the command line)
- `MD` to `DOCX`/`PDF`/`HTML`: `umake file.docx`, `umake file.pdf`, or `umake file.html` (uses [pandoc](https://pandoc.org/) on the command line)
- `DOCX` to `MD`: `umake file.md` (uses `pandoc` on the command line). Images are extracted to `file_media/`
- `HTML` to `MD`/`DOCX`: `umake file.md` or `umake file.docx` (uses `pandoc` on the command line)
- `HEIC` to `JPEG`/`JPG`/`PNG`: `umake file.jpeg` or `umake file.png` (uses `heif-convert` on the command line)
- `PNG` to `JPG`/`JPEG` and `JPG`/`JPEG` to `PNG`: `umake file.jpg` or `umake file.png` (uses `magick` from ImageMagick, or `convert` if `magick` is not available)

Several targets can be given at once. If one fails, `umake` still attempts the others
and exits with a non-zero status at the end:

```bash
umake report.pdf figure.png
```

If several source files match (e.g., both `file.docx` and `file.md` exist),
`umake` asks which one to use. Use `--from` to choose without being asked:

```bash
umake --from docx file.pdf
```

If a spreadsheet has several sheets, `umake` asks which one to export to `CSV`. Use
`--sheet` to choose by name or number (starting at 1):

```bash
umake --sheet Results file.csv
```

The sheets in `XLS` files cannot be listed, so `umake` prints a warning and exports the
first one unless `--sheet` is given with a number.

Use `--force` to overwrite an existing target without being asked, and `--dry-run` to
print the commands without running them.

Output is written to a temporary directory next to the target and only moved into
place if the conversion succeeds, so a failed conversion does not damage an existing
file. (`--dry-run` shows the final target instead of the temporary path.)

Run `umake --list` to print all conversions supported by your installed version.


