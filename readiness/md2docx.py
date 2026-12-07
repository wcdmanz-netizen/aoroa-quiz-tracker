#!/usr/bin/env python3
"""Turn a paper doc (data/docs/<code>.md, from paper_doc.py) into a Word file for sharing outside Claude.

    python md2docx.py data/docs/2027d2_CVS.md      # writes data/docs/2027d2_CVS.docx

Handles what paper_doc.py writes: headings, paragraphs, bullets, nested bullets, check boxes, **bold**,
*italic*, `code`, [links](url) and simple pipe tables.
"""
import datetime, re, sys
from pathlib import Path
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

INLINE = re.compile(r"\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`|\[([^\]]+)\]\(([^)]+)\)")


def link(par, text, url):
    rel = par.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    h = OxmlElement("w:hyperlink"); h.set(qn("r:id"), rel)
    r = OxmlElement("w:r"); rp = OxmlElement("w:rPr")
    c = OxmlElement("w:color"); c.set(qn("w:val"), "1F5FA8"); rp.append(c)
    u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rp.append(u)
    r.append(rp); t = OxmlElement("w:t"); t.text = text; t.set(qn("xml:space"), "preserve"); r.append(t)
    h.append(r); par._p.append(h)


def inline(par, text):
    pos = 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            par.add_run(text[pos:m.start()])
        b, i, code, ltext, url = m.groups()
        if b is not None:
            # bold may itself hold a link
            sub = INLINE.search(b)
            if sub and sub.group(4):
                link(par, sub.group(4), sub.group(5))
            else:
                par.add_run(b).bold = True
        elif i is not None:
            par.add_run(i).italic = True
        elif code is not None:
            r = par.add_run(code); r.font.name = "Consolas"
        else:
            link(par, ltext, url)
        pos = m.end()
    if pos < len(text):
        par.add_run(text[pos:])


def convert(md_path, out_path):
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(11)
    lines = md_path.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1; continue
        if line.startswith("<?claude"):
            doc.add_paragraph(datetime.date.today().strftime("%-d %B %Y") if sys.platform != "win32" else datetime.date.today().strftime("%#d %B %Y"))
            i += 1; continue
        m = re.match(r"^(#{1,3}) (.*)", line)
        if m:
            h = doc.add_heading(level=len(m.group(1)) - 1 if len(m.group(1)) > 1 else 0)
            inline(h, m.group(2)); i += 1; continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            t = doc.add_table(rows=len(rows), cols=len(rows[0])); t.style = "Table Grid"
            for r, cells in enumerate(rows):
                for c, txt in enumerate(cells):
                    p = t.cell(r, c).paragraphs[0]; inline(p, txt)
                    if r == 0:
                        for run in p.runs: run.bold = True
                    if r > 0 and not txt:
                        p.add_run(" ")
            doc.add_paragraph(); continue
        m = re.match(r"^(\s*)- (\[ \] |\[x\] )?(.*)", line)
        if m:
            nested = len(m.group(1)) >= 2
            style = "List Bullet 2" if nested else "List Bullet"
            text = m.group(3)
            if m.group(2):
                p = doc.add_paragraph(); p.paragraph_format.left_indent = Pt(18); p.paragraph_format.first_line_indent = Pt(-18)
                p.add_run("☐  " if "[ ]" in m.group(2) else "☒  ")
            else:
                p = doc.add_paragraph(style=style)
            inline(p, text); i += 1; continue
        m = re.match(r"^\d+\. (.*)", line)
        if m:
            inline(doc.add_paragraph(style="List Number"), m.group(1)); i += 1; continue
        inline(doc.add_paragraph(), line); i += 1
    doc.save(out_path)


if __name__ == "__main__":
    for a in sys.argv[1:]:
        p = Path(a); out = p.with_suffix(".docx"); convert(p, out); print(out)
