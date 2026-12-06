# Moodle quiz -> Aoroa converter

`python moodle2bs.py <moodle-xml-export(s) or folder> -o out/ --image-base /content/enforced/<course>/images`

Reads Moodle XML question exports and writes Brightspace Question Library import CSVs (one per Moodle
category), an `images/` folder, `report.csv`, `needs_human_check.csv` and `summary.json`.
Status per question: OK, CHECK (converted, a person must confirm the named thing) or MANUAL (not converted).

It only reads and writes local files. **Never commit exports or output: they are assessment content.**

## Whole-bank import (no file picking per quiz)

`python cc_package.py <moodle-export.xml> -o bank.zip --unit "Unit name"` builds one IMS Common Cartridge
package: one quiz per Moodle category, images included (multiple choice, multi-select, true/false).

`aoroa-package-import.html` is an Aoroa widget: add it as an HTML topic in any paper you edit, open it,
choose the paper and the .zip, and it sends the package to Brightspace's documented course-import API
(`POST /d2l/api/le/{v}/import/{ou}/imports/`) in your own session, then follows the job until it ends.
Always import into a practice paper first.
