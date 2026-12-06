# Moodle quiz -> Aoroa converter

`python moodle2bs.py <moodle-xml-export(s) or folder> -o out/ --image-base /content/enforced/<course>/images`

Reads Moodle XML question exports and writes Brightspace Question Library import CSVs (one per Moodle
category), an `images/` folder, `report.csv`, `needs_human_check.csv` and `summary.json`.
Status per question: OK, CHECK (converted, a person must confirm the named thing) or MANUAL (not converted).

It only reads and writes local files. **Never commit exports or output: they are assessment content.**
