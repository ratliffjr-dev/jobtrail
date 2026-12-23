"""Render a tailored resume as an ATS-friendly PDF, fitted to one page when it can be.

ATS parsers read PDFs best when they're simple, so the layout is deliberately plain: one
column, standard section headings, real selectable text (no images, tables or text boxes),
and a built-in font. Bullets are real text characters, so a parser can see where each one
starts. The built-in fonts only cover Latin-1, so typographic characters are swapped for
plain ones (– becomes -, “ ” become ").

One page: if the resume runs over, the text gets a little smaller first; then, in order,
extra skills (never the ones the posting asks for), second project bullets, the 4th bullet of
each role, and the least relevant project are left out. Each step taken is reported.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

from fpdf import FPDF

from jobtrail.builder import Section, Tailored
from jobtrail.packet import slug

MARGIN = 15.0          # mm (~0.6 in)
FONT = "Helvetica"
BULLET = "\u00b7"      # a middle dot: in Latin-1, so the built-in font can write it as real text
_PLAIN = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "•": "-",
                        "…": "...", "\u00a0": " ", "→": "->"})


def plain(text: str) -> str:
    """Text the built-in PDF fonts can draw. Anything left over shows as '?', so you can spot it."""
    return (text or "").translate(_PLAIN).encode("latin-1", "replace").decode("latin-1")


def periods(lines: list[str]) -> bool:
    """Do most of these bullets end with a period? Then all of them will; otherwise none will."""
    return sum(t.rstrip().endswith(".") for t in lines) * 2 > len(lines) if lines else False


def ending(text: str, period: bool) -> str:
    text = text.rstrip()
    if period:
        return text if text.endswith((".", "!", "?")) else text + "."
    return text[:-1] if text.endswith(".") and not text.endswith("..") else text


class _Resume(FPDF):
    scale = 1.0
    period = False          # one rule for the whole page: every bullet ends with a period, or none do

    def font(self, style: str, size: float) -> None:
        self.set_font(FONT, style, size * self.scale)

    @property
    def lh(self) -> float:
        return 4.8 * self.scale

    def heading(self, title: str) -> None:
        self.ln(2.6 * self.scale)
        self.font("B", 11)
        self.cell(0, 5.6 * self.scale, plain(title.upper()), new_x="LMARGIN", new_y="NEXT")
        y = self.get_y()
        self.set_draw_color(120, 120, 120)
        self.line(self.l_margin, y, self.w - self.r_margin, y)
        self.ln(1.4 * self.scale)

    def para(self, text: str, size: float = 10) -> None:
        self.font("", size)
        self.multi_cell(0, self.lh, plain(text), align="L", new_x="LMARGIN", new_y="NEXT")

    def bullet(self, text: str) -> None:
        self.font("B", 13)
        self.cell(4.5, self.lh, BULLET)
        self.font("", 10)
        self.multi_cell(0, self.lh, plain(text), align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(0.3 * self.scale)

    def role(self, section: Section, project: bool = False) -> None:
        r = section.role
        self.ln(1.2 * self.scale)
        self.font("B", 10.5)
        left = r.title if project else " | ".join(x for x in (r.title, r.company) if x)
        h = 5.3 * self.scale
        if r.dates:
            self.font("", 10)
            date_w = self.get_string_width(plain(r.dates)) + 2
            self.font("B", 10.5)
            self.cell(self.epw - date_w, h, plain(left))
            self.font("", 10)
            self.cell(date_w, h, plain(r.dates), align="R", new_x="LMARGIN", new_y="NEXT")
        else:
            self.cell(0, h, plain(left), new_x="LMARGIN", new_y="NEXT")
        if r.location and not project:
            self.font("I", 9.5)
            self.cell(0, 4.4 * self.scale, plain(r.location), new_x="LMARGIN", new_y="NEXT")
        for line in section.lines:
            self.bullet(ending(line.text, self.period))


def _draw(t: Tailored, scale: float) -> _Resume:
    r = t.resume
    pdf = _Resume(format="Letter")
    pdf.scale = scale
    pdf.period = periods([ln.text for s in t.experience + t.projects for ln in s.lines])
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    pdf.set_auto_page_break(True, MARGIN)
    pdf.set_title(plain(f"{r.name} - Resume"))
    pdf.set_author(plain(r.name))
    pdf.set_creator("jobtrail")
    pdf.add_page()

    pdf.font("B", 18)
    pdf.cell(0, 9 * scale, plain(r.name), new_x="LMARGIN", new_y="NEXT")
    contact = " | ".join(x for x in (r.location, r.email, r.phone, *r.links) if x)
    if contact:
        pdf.font("", 9.5)
        pdf.multi_cell(0, 4.6 * scale, plain(contact), align="L", new_x="LMARGIN", new_y="NEXT")
    if r.summary:
        pdf.heading("Summary")
        pdf.para(r.summary)
    if t.skills:
        pdf.heading("Skills")
        pdf.para(", ".join(t.skills))
    shown = [s for s in t.experience if s.lines or s.role.title]
    if shown:
        pdf.heading("Experience")
        for s in shown:
            pdf.role(s)
    projects = [s for s in t.projects if s.lines]
    if projects:
        pdf.heading("Projects")
        for s in projects:
            pdf.role(s, project=True)
    if r.education:
        pdf.heading("Education")
        for line in r.education:
            pdf.para(line)
    if r.certifications:
        pdf.heading("Certifications")
        for line in r.certifications:
            pdf.para(line)
    return pdf


@dataclass
class Rendered:
    data: bytes
    pages: int
    notes: list[str]


def _trims(t: Tailored):
    """Ways to make room, gentlest first. Each one edits a copy and returns a note, or None."""
    def skills(c: Tailored, keep: int = 18):
        if len(c.skills) <= max(keep, c.skills_asked):
            return None
        dropped = len(c.skills) - max(keep, c.skills_asked)
        c.skills = c.skills[: max(keep, c.skills_asked)]
        return f"left out {dropped} skill(s) the posting doesn't ask for"

    def project_bullets(c: Tailored):
        cut = sum(len(s.lines) - 1 for s in c.projects if len(s.lines) > 1)
        for s in c.projects:
            s.lines = s.lines[:1]
        return f"kept 1 bullet per project ({cut} left out)" if cut else None

    def role_bullets(c: Tailored):
        cut = sum(len(s.lines) - 3 for s in c.experience if len(s.lines) > 3)
        for s in c.experience:
            s.lines = s.lines[:3]
        return f"kept 3 bullets per role ({cut} left out)" if cut else None

    def projects(c: Tailored):
        shown = [s for s in c.projects if s.lines]
        if len(shown) <= 1:
            return None
        c.projects = shown[:-1]
        return f"left out the least relevant project ({shown[-1].role.title})"

    return [skills, project_bullets, role_bullets, projects]


def render(t: Tailored, one_page: bool = True) -> Rendered:
    for scale in (1.0, 0.95, 0.9):
        pdf = _draw(t, scale)
        if pdf.page_no() == 1 or not one_page:
            note = [] if scale == 1.0 else [f"text set at {round(scale * 100)}% size to fit one page"]
            return Rendered(bytes(pdf.output()), pdf.page_no(), note)
    trimmed, notes = copy.deepcopy(t), ["text set at 90% size to fit one page"]
    for trim in _trims(trimmed):
        note = trim(trimmed)
        if not note:
            continue
        notes.append(note)
        pdf = _draw(trimmed, 0.9)
        if pdf.page_no() == 1:
            return Rendered(bytes(pdf.output()), 1, notes)
    notes.append(f"still {pdf.page_no()} pages after trimming; consider fewer or shorter bullets")
    return Rendered(bytes(pdf.output()), pdf.page_no(), notes)


def filename(t: Tailored) -> str:
    j = t.job
    return f"{j['ref']}-{slug(j['company'])}-{slug(j['title'])}.pdf"


def write(t: Tailored, folder: Path) -> Path:
    """Write the PDF and record how it was fitted on t.fit_notes."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename(t)
    out = render(t)
    path.write_bytes(out.data)
    t.fit_notes = out.notes
    t.pages = out.pages
    return path
