"""Import an existing resume (PDF or Word .docx) into a draft you review before saving.

1. extract_text: read the file in memory. Nothing is stored; nothing is sent anywhere.
2. parse: rules find the headings (Experience, Skills...), roles, dates and bullets.
3. ai_parse (optional): local Ollama sorts messy layouts. Every line it returns must
   appear word for word in your file, or it's dropped. It can organize, never invent.
4. You review and fix the draft in the web app, then it's saved to profiles/local/.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from defusedxml import ElementTree

from jobtrail import http
from jobtrail.resume import Resume, Role

MAX_BYTES = 5 * 1024 * 1024  # 5 MB: resumes are usually under 300 KB
MAX_PAGES = 10
MAX_DOCX_XML = 20 * 1024 * 1024  # uncompressed document.xml limit (zip-bomb guard)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ImportError_(ValueError):
    """The file can't be read. The message says why, in plain words."""


# ---- 1. text out of the file ----------------------------------------------------------------


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader  # imported here so the rest of jobtrail never needs it

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ImportError_("This PDF is password-protected. Export an unprotected copy and try again.")
        if len(reader.pages) > MAX_PAGES:
            raise ImportError_(
                f"This PDF has {len(reader.pages)} pages; resumes over {MAX_PAGES} aren't supported."
            )
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except ImportError_:
        raise
    except Exception as exc:  # malformed PDFs raise many different errors
        raise ImportError_(f"Couldn't read this PDF ({type(exc).__name__}).") from exc


def _docx_text(data: bytes) -> str:
    """Paragraphs from word/document.xml. List paragraphs get a '• ' so bullets survive."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML:
                raise ImportError_("This Word file is unusually large inside; it can't be imported safely.")
            root = ElementTree.fromstring(z.read(info))  # defusedxml: no external entities
    except ImportError_:
        raise
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ImportError_("This doesn't look like a Word .docx file.") from exc
    except Exception as exc:
        raise ImportError_(f"Couldn't read this Word file ({type(exc).__name__}).") from exc
    lines = []
    for p in root.iter(f"{W}p"):
        text = "".join(t.text or "" for t in p.iter(f"{W}t"))
        if not text.strip():
            lines.append("")
            continue
        is_list = p.find(f"{W}pPr/{W}numPr") is not None
        lines.append(("• " if is_list else "") + text.strip())
    return "\n".join(lines)


def extract_text(filename: str, data: bytes) -> str:
    """Text from a PDF or .docx upload, checked by its content, not just its name."""
    if not data:
        raise ImportError_("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ImportError_(
            f"The file is {len(data) // 1024:,} KB; the limit is {MAX_BYTES // 1024 // 1024} MB."
        )
    name = filename.lower()
    if data[:5] == b"%PDF-":
        text = _pdf_text(data)
    elif data[:2] == b"PK" and name.endswith(".docx"):
        text = _docx_text(data)
    elif name.endswith(".doc"):
        raise ImportError_("Old Word .doc files aren't supported. Save it as .docx or PDF and try again.")
    else:
        raise ImportError_("Upload a PDF or a Word .docx file.")
    if len(text.strip()) < 40:
        raise ImportError_(
            "Almost no text came out of this file. If it's a scanned image, export a text PDF."
        )
    return text


# ---- 2. rules --------------------------------------------------------------------------------

HEADINGS = {
    "summary": ("summary", "professional summary", "profile", "objective", "about me", "career summary"),
    "experience": (
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "work history",
        "relevant experience",
    ),
    "projects": ("projects", "personal projects", "selected projects", "portfolio", "technical projects"),
    "education": ("education", "education and training", "academic background"),
    "skills": (
        "skills",
        "technical skills",
        "core skills",
        "core competencies",
        "technologies",
        "tools and technologies",
        "skills and tools",
    ),
    "certifications": (
        "certifications",
        "certificates",
        "licenses and certifications",
        "certifications and licenses",
    ),
}
_HEADING = {alias: section for section, aliases in HEADINGS.items() for alias in aliases}
_BULLET = re.compile(r"^\s*[•\-\*●▪◦–·‣]\s*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|[\w-]+\.(?:dev|io|me|com))/[^\s|,]*", re.IGNORECASE
)
_CITY = re.compile(r"\b[A-Z][A-Za-z .'-]+, [A-Z]{2}\b|\bRemote\b")
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_WHEN = rf"(?:{_MONTH}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
_DATES = re.compile(
    rf"{_WHEN}\s*(?:–|—|-|to)\s*(?:Present|Current|Now|{_WHEN})|{_MONTH}\s+\d{{4}}", re.IGNORECASE
)
_SPLIT = re.compile(r"\s+[|•·]\s+|\s+[–—]\s+|\s+-\s+|\s+at\s+|,\s+(?=[A-Z])")


@dataclass
class Draft:
    resume: Resume
    bullets: list[list[str]] = field(default_factory=list)  # one list per experience role
    project_bullets: list[list[str]] = field(default_factory=list)  # one list per project
    loose: list[str] = field(default_factory=list)  # bullets not under any role
    method: str = "rules"
    notes: list[str] = field(default_factory=list)

    @property
    def bullet_count(self) -> int:
        return sum(map(len, self.bullets)) + sum(map(len, self.project_bullets)) + len(self.loose)


def _heading(line: str) -> str | None:
    key = re.sub(r"[^a-z ]", "", line.lower()).strip()
    key = " ".join(key.split()).replace(" amp ", " and ")
    return _HEADING.get(key) if len(line) < 45 else None


def _role_from(lines: list[str]) -> Role:
    """Best guess at title/company/location/dates from a role's header line(s)."""
    joined = "  |  ".join(lines)
    dates = ", ".join(m.group(0) for m in _DATES.finditer(joined))
    rest = _DATES.sub(" ", joined)
    loc_match = _CITY.search(rest)
    location = loc_match.group(0) if loc_match else ""
    if location:
        rest = rest.replace(location, " ")
    parts = [p.strip(" ,|–—-") for p in _SPLIT.split(rest) if p.strip(" ,|–—-")]
    title = parts[0] if parts else ""
    company = parts[1] if len(parts) > 1 else ""
    return Role(" ".join(title.split()), " ".join(company.split()), location, dates)


_LABEL = re.compile(r"^[^:()]{2,40}:\s*")


def split_skills(line: str) -> list[str]:
    """'Cloud: AWS (EC2, S3), Docker | Langs: Python' -> ['AWS (EC2, S3)', 'Docker', 'Python'].

    Splits on , | ; • only outside parentheses, and drops "Category:" labels wherever they
    appear, since PDFs often run a whole Skills section together on one line.
    """
    items, buf, depth = [], [], 0
    for ch in line:
        depth += (ch in "([") - (ch in ")]")
        if depth <= 0 and ch in ",|;•·":
            items.append("".join(buf))
            buf, depth = [], 0
        else:
            buf.append(ch)
    items.append("".join(buf))
    out = []
    for item in items:
        item = _LABEL.sub("", " ".join(item.split()).strip())
        if item:
            out.append(item)
    return out


def _looks_like_header(line: str) -> bool:
    """'Cloud Engineer' or 'Solecloud | Remote': short, mostly Capitalized words."""
    words = [w for w in re.findall(r"[A-Za-z][\w&/+.-]*", line) if len(w) > 2]
    caps = sum(w[0].isupper() for w in words)
    return len(line) < 60 and bool(words) and caps / len(words) >= 0.6


_MID_PHRASE = re.compile(r"(?:[,;:/-]|\b(?:and|or|the|a|an|to|of|with|for|in|on|by|at|from))$", re.IGNORECASE)


def _is_short_label(line: str) -> bool:
    """'k8s-zero-downtime-app', 'Washington, DC': short, no sentence ending, a few words at most."""
    return len(line) < 40 and not _ends_sentence(line) and len(line.split()) <= 5


def _ends_sentence(text: str) -> bool:
    return text.rstrip().endswith((".", "!", "?"))


def parse(text: str) -> Draft:
    resume = Resume()
    draft = Draft(resume)
    lines = [ln.strip() for ln in text.replace("\r", "").split("\n")]
    section = "header"
    header: list[str] = []
    pending: list[str] = []  # non-bullet lines waiting to become a role header
    current: list[str] | None = None  # bullets of the role being filled
    body: dict[str, list[str]] = {"summary": [], "skills": [], "education": [], "certifications": []}

    def open_role(kind: str) -> list[str]:
        role = (
            _role_from(pending) if kind == "experience" else Role(title=" ".join(" ".join(pending).split()))
        )
        (resume.experience if kind == "experience" else resume.projects).append(role)
        bucket: list[str] = []
        (draft.bullets if kind == "experience" else draft.project_bullets).append(bucket)
        pending.clear()
        return bucket

    # Without bullet characters, a new sentence and a wrapped line look alike, so be stricter.
    has_markers = any(_BULLET.match(ln) for ln in lines)
    for line in lines:
        heading = _heading(line) if line else None
        if heading:
            section, pending, current = heading, [], None
            continue
        if not line:
            continue
        if section == "header":
            header.append(line)
        elif section in body:
            body[section].append(line)
        else:  # experience / projects
            is_bullet = bool(_BULLET.match(line))
            clean = _BULLET.sub("", line)
            header_like = bool(_DATES.search(line)) or _looks_like_header(clean) or _is_short_label(clean)
            single_token = " " not in clean and not _ends_sentence(clean)   # "k8s-zero-downtime-app", "wotd"
            if (
                not is_bullet
                and current
                and current[-1]
                and not _ends_sentence(current[-1])
                and not pending
                and not _DATES.search(line)
                and not single_token
                and (clean[:1].islower() or _MID_PHRASE.search(current[-1])
                     or (has_markers and len(current[-1]) > 60 and not header_like))
            ):
                current[-1] = f"{current[-1]} {clean}"  # a wrapped line of the same bullet
            elif not is_bullet and current == [] and _CITY.fullmatch(clean):
                role = (resume.experience if section == "experience" else resume.projects)[-1]
                role.location = role.location or clean  # "Washington, DC" right under a role header
            elif is_bullet or not header_like:
                # a bullet, or a full sentence with no bullet character (some PDFs draw bullets as shapes)
                if pending:  # header lines just above: a new role starts
                    current = open_role(section)
                elif current is None:  # bullets with no header: keep them, unassigned
                    current = draft.loose
                current.append(clean)
            else:
                pending.append(clean)
                current = None
                if section == "experience" and _DATES.search(line):
                    current = open_role(section)  # the dates line closes a role header
    if pending and section in ("experience", "projects"):
        open_role(section)

    # header: name, contact, links, location
    blob = " | ".join(header)
    resume.name = header[0] if header and not _EMAIL.search(header[0]) else ""
    resume.email = m.group(0) if (m := _EMAIL.search(blob)) else ""
    resume.phone = m.group(0) if (m := _PHONE.search(blob)) else ""
    resume.links = list(
        dict.fromkeys(m.group(0).rstrip("/.") for m in _LINK.finditer(blob) if "@" not in m.group(0))
    )
    loc = _CITY.search(_EMAIL.sub(" ", " | ".join(header[1:])))
    resume.location = loc.group(0) if loc else ""
    resume.summary = " ".join(body["summary"])
    # join wrapped lines first: a skill like "AWS (EC2, S3, ...)" can span a line break
    blob = ""
    for line in (_BULLET.sub("", ln) for ln in body["skills"]):
        if not blob:
            blob = line
        elif blob.rstrip().endswith((",", "(", "|", ";")) or blob.count("(") > blob.count(")"):
            blob += " " + line
        else:
            blob += ", " + line                  # a new line is a new item (or a new "Category:")
    resume.skills = list(dict.fromkeys(split_skills(blob)))
    resume.education = [_BULLET.sub("", ln) for ln in body["education"]]
    resume.certifications = [_BULLET.sub("", ln) for ln in body["certifications"]]
    if not resume.experience and not draft.loose:
        draft.notes.append("No Experience section was found. Add your roles in the form below.")
    return draft


# ---- 3. optional local AI, verbatim-checked --------------------------------------------------

AI_PROMPT = """Sort this resume into JSON. Copy text EXACTLY as written; never add, reword or summarize.
Return only JSON with these keys:
{"name": "", "email": "", "phone": "", "location": "", "links": [], "summary": "",
 "skills": [], "experience": [{"title": "", "company": "", "location": "", "dates": "", "bullets": []}],
 "projects": [{"title": "", "bullets": []}], "education": [], "certifications": []}

Resume:
"""


def _squash(text: str) -> str:
    text = text.replace("’", "'").replace("–", "-").replace("—", "-").replace("•", " ")
    return " ".join(text.lower().split())


def ai_parse(text: str, ask: Callable[[str], dict]) -> Draft:
    """Let local AI sort the resume, keeping only strings found word for word in the file."""
    source = _squash(text)
    dropped = 0

    def keep(value) -> str:
        nonlocal dropped
        value = " ".join(str(value or "").split())
        if value and _squash(value) not in source:
            dropped += 1
            return ""
        return value

    def keep_all(values) -> list[str]:
        return [v for v in (keep(x) for x in (values if isinstance(values, list) else [])) if v]

    data = ask(AI_PROMPT + text[:20000])
    if not isinstance(data, dict):
        raise http.FetchError("the AI didn't return a JSON object")
    resume = Resume(
        name=keep(data.get("name")),
        email=keep(data.get("email")),
        phone=keep(data.get("phone")),
        location=keep(data.get("location")),
        links=keep_all(data.get("links")),
        summary=keep(data.get("summary")),
        skills=keep_all(data.get("skills")),
        education=keep_all(data.get("education")),
        certifications=keep_all(data.get("certifications")),
    )
    draft = Draft(resume, method="ai")
    for kind in ("experience", "projects"):
        for item in data.get(kind) or []:
            if not isinstance(item, dict):
                continue
            role = Role(
                keep(item.get("title")),
                keep(item.get("company")),
                keep(item.get("location")),
                keep(item.get("dates")),
            )
            bullets = keep_all(item.get("bullets"))
            if role.title or bullets:
                (resume.experience if kind == "experience" else resume.projects).append(role)
                (draft.bullets if kind == "experience" else draft.project_bullets).append(bullets)
    note = "Sorted by your local AI."
    if dropped:
        note += f" {dropped} line(s) it returned weren't in your file word for word, so they were dropped."
    draft.notes.append(note)
    return draft


def import_resume(filename: str, data: bytes, ask: Callable[[str], dict] | None = None) -> Draft:
    """File -> draft. With `ask` (local AI), use the AI's sorting when it keeps at least as many bullets."""
    text = extract_text(filename, data)
    draft = parse(text)
    if ask is None:
        return draft
    try:
        ai_draft = ai_parse(text, ask)
    except http.FetchError as exc:
        draft.notes.append(f"Local AI unavailable ({exc}); sorted by rules only.")
        return draft
    if ai_draft.bullet_count >= draft.bullet_count:
        return ai_draft
    draft.notes.append(
        f"The AI found fewer bullets ({ai_draft.bullet_count}) than the rules "
        f"({draft.bullet_count}), so the rules' version is shown."
    )
    return draft


def ollama_json(url: str, model: str, post: Callable | None = None) -> Callable[[str], dict]:
    """An `ask` function for import_resume that calls local Ollama in JSON mode."""
    post = post or http.post_json

    def ask(prompt: str) -> dict:
        reply = post(
            f"{url}/api/generate",
            {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0, "num_ctx": 8192},
            },
        )
        try:
            return json.loads(reply["response"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise http.FetchError("the AI's reply wasn't valid JSON") from exc

    return ask
