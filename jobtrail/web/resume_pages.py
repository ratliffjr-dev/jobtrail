"""Web pages for importing and editing your resume details (part 1 of the resume builder, #14).

Upload (PDF/.docx) -> a draft -> you review and fix it in a form -> saved to your private
profiles/local/resume.yml, with bullets merged into profiles/local/bullets.yml.
The uploaded file is read in memory and never stored.
"""
from __future__ import annotations

from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for

from jobtrail import ai, builder, config, importer
from jobtrail import resume as res
from jobtrail.bullets import DEFAULT_PATH as BULLETS_PATH
from jobtrail.bullets import Bullet, BulletError, load_bullets
from jobtrail.profiles import ProfileError, load_profile


def _lines(text: str | None) -> list[str]:
    return [" ".join(ln.split()) for ln in (text or "").splitlines() if ln.strip()]


def _roles_from_form(form, prefix: str) -> list[tuple[res.Role, list[str]]]:
    out = []
    for i in range(int(form.get(f"{prefix}_count", "0") or 0) + 1):     # +1: the blank "add another" block
        role = res.Role(*(" ".join(form.get(f"{prefix}{i}_{k}", "").split())
                          for k in ("title", "company", "location", "dates")))
        bullets = _lines(form.get(f"{prefix}{i}_bullets"))
        if role.title or role.company or bullets:
            out.append((role, bullets))
    return out


def draft_from_saved(resume: res.Resume, bank: list[Bullet]) -> importer.Draft:
    """Rebuild a review draft from what's saved, so editing uses the same form as importing."""
    by_key: dict[str, list[str]] = {}
    for b in bank:
        by_key.setdefault(b.context, []).append(b.text)
    draft = importer.Draft(resume, method="saved")
    draft.bullets = [by_key.pop(r.key, []) for r in resume.experience]
    draft.project_bullets = [by_key.pop(r.key, []) for r in resume.projects]
    draft.loose = [t for texts in by_key.values() for t in texts]
    return draft


def register(app: Flask, bullets_path: str | None, resume_path: str | None, store) -> None:
    bullets_file = Path(bullets_path) if bullets_path else BULLETS_PATH
    resume_file = Path(resume_path) if resume_path else res.DEFAULT_PATH
    state: dict[str, importer.Draft] = {}         # the draft being reviewed (this is a one-person app)

    def saved():
        try:
            resume = res.load_resume(resume_file)
        except res.ResumeError:
            resume = None
        try:
            bank = load_bullets(bullets_file)
        except BulletError:
            bank = []
        return resume, bank

    @app.get("/resume")
    def resume_home():
        resume, bank = saved()
        return render_template("resume.html", resume=resume, bank=bank, resume_file=resume_file,
                               bullets_file=bullets_file, max_mb=importer.MAX_BYTES // 1024 // 1024)

    @app.post("/resume/upload")
    def resume_upload():
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            flash("Choose a PDF or Word .docx file first.", "error")
            return redirect(url_for("resume_home"))
        ask = None
        if request.form.get("ai") == "on":
            url, model = ai.settings()
            if url:
                ask = importer.ollama_json(url, model)
            else:
                flash("AI sorting needs OLLAMA_URL in .env; sorted by rules only.", "error")
        try:
            draft = importer.import_resume(upload.filename, upload.read(), ask)
        except importer.ImportError_ as exc:
            flash(str(exc), "error")
            return redirect(url_for("resume_home"))
        state["draft"], state["mode"] = draft, "import"
        return redirect(url_for("resume_review"))

    @app.get("/resume/edit")
    def resume_edit():
        resume, bank = saved()
        state["draft"], state["mode"] = draft_from_saved(resume or res.Resume(), bank), "edit"
        return redirect(url_for("resume_review"))

    @app.get("/resume/review")
    def resume_review():
        draft = state.get("draft")
        if draft is None:
            return redirect(url_for("resume_home"))
        mode = state.get("mode", "import")
        return render_template("resume_review.html", d=draft, r=draft.resume, mode=mode,
                               confirm_empty=state.get("confirm_empty", False))

    @app.post("/resume/save")
    def resume_save():
        form = request.form
        experience = _roles_from_form(form, "exp")
        projects = _roles_from_form(form, "proj")
        resume = res.Resume(
            name=" ".join(form.get("name", "").split()), email=form.get("email", "").strip(),
            phone=form.get("phone", "").strip(), location=" ".join(form.get("location", "").split()),
            links=_lines(form.get("links")), summary=" ".join(form.get("summary", "").split()),
            skills=importer.split_skills(form.get("skills", "").replace("\n", ",")),
            experience=[r for r, _ in experience], projects=[r for r, _ in projects],
            education=_lines(form.get("education")), certifications=_lines(form.get("certifications")))
        before, _ = saved()
        losing = before and (before.experience or before.projects) and not (experience or projects)
        if losing and form.get("confirm_empty") != "on":
            # a form with no roles at all would wipe the saved ones: never do that silently
            count = len(before.experience) + len(before.projects)
            flash(f"Not saved: this would remove all {count} roles and projects you have saved. "
                  "If that's really what you want, tick the box at the bottom and save again.", "error")
            state["confirm_empty"] = True
            return redirect(url_for("resume_review"))
        new = [Bullet(t, r.key) for r, texts in experience + projects for t in texts]
        new += [Bullet(t) for t in _lines(form.get("loose"))]
        _, bank = saved()
        if form.get("mode") == "edit":
            # editing: the form is the whole truth for the roles it shows and for unassigned bullets;
            # bullets tied to anything else (e.g. a project not listed) are kept as they are
            role_keys = {r.key for r, _ in experience + projects}
            kept = [b for b in bank if b.context and b.context not in role_keys]
            merged, added, dup = res.merge_bullets(kept, new)
            summary = f"Saved. Your bank now has {len(merged)} bullets."
        else:
            merged, added, dup = res.merge_bullets(bank, new)
            summary = f"Saved. {added} new bullet(s) added to your bank, {dup} were already there."
        res.save_resume(resume, resume_file)
        res.save_bullets(merged, bullets_file)
        state.clear()
        flash(summary + " Previous versions were kept as .bak files.", "ok")
        return redirect(url_for("resume_home"))

    # ---- part 2: build a tailored resume for one job ------------------------------------------
    built: dict[int, tuple[builder.Tailored, Path]] = {}

    @app.post("/job/<int:ref>/resume")
    def build_resume(ref: int):
        resume, bank = saved()
        if resume is None:
            flash("Add your resume details first: My resume → Import a resume.", "error")
            return redirect(url_for("job", ref=ref))
        with store() as s:
            job = s.by_ref(ref)
        if job is None:
            abort(404, f"No job #{ref}.")
        try:
            profile = load_profile(job["profile"])
        except ProfileError as exc:
            flash(str(exc), "error")
            return redirect(url_for("job", ref=ref))
        rephrase, note = ai.rephraser(request.form.get("ai") == "on")
        if note:
            flash(note, "error")
        t = builder.build(job, profile, resume, bank, rephrase=rephrase)
        from jobtrail import pdf  # fpdf2 loads only when a PDF is made
        built[ref] = (t, pdf.write(t, config.data_dir() / "resumes"))
        return redirect(url_for("show_resume", ref=ref))

    @app.get("/job/<int:ref>/resume")
    def show_resume(ref: int):
        if ref not in built:
            flash("No tailored resume yet in this session. Build one below.", "error")
            return redirect(url_for("job", ref=ref))
        t, path = built[ref]
        return render_template("tailored.html", t=t, r=t.resume, path=path)

    @app.get("/job/<int:ref>/resume.pdf")
    def download_resume(ref: int):
        if ref not in built or not built[ref][1].is_file():
            abort(404, "No resume PDF yet.")
        path = built[ref][1]
        return send_file(path, as_attachment=True, download_name=path.name, mimetype="application/pdf")
