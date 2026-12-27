"""jobtrail's local web app (Flask). Browse jobs, tailor, build packets, move statuses.

Safety, because a local app can still be reached by other websites in your browser:
  - it binds to 127.0.0.1 only, so nothing on your network can connect
  - it answers only requests addressed to 127.0.0.1 or localhost (blocks DNS rebinding)
  - every form carries a secret token made at startup (blocks cross-site form posts)
It never submits applications: the packet links to the real posting, and you apply there.
"""
from __future__ import annotations

import hmac
import secrets
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, flash, redirect, render_template, request, send_file, url_for

from jobtrail import ai, ats, config, manual, packet, tracker
from jobtrail.bullets import BulletError, load_bullets
from jobtrail.profiles import ProfileError, list_profiles, load_profile
from jobtrail.store import Store

HOST = "127.0.0.1"
LOCAL_NAMES = {"127.0.0.1", "localhost"}


MAX_UPLOAD = 6 * 1024 * 1024      # Flask refuses bigger request bodies outright (413)


def create_app(bullets_path: str | None = None, resume_path: str | None = None) -> Flask:
    from jobtrail.web import resume_pages

    app = Flask(__name__, template_folder=str(Path(__file__).parent / "templates"))
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
    app.secret_key = secrets.token_urlsafe(32)
    app.config["CSRF_TOKEN"] = secrets.token_urlsafe(32)
    packets: dict[int, packet.Packet] = {}       # latest packet per job, for this session

    @contextmanager
    def store():
        s = Store(config.data_dir() / "jobtrail.db")
        try:
            yield s
        finally:
            s.close()

    @app.before_request
    def local_only():
        hostname = request.host.rsplit(":", 1)[0].strip("[]")
        if hostname not in LOCAL_NAMES:
            abort(400, "jobtrail only answers on 127.0.0.1 or localhost.")
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not hmac.compare_digest(sent, app.config["CSRF_TOKEN"]):
                abort(400, "Missing or wrong form token. Reload the page and try again.")

    @app.template_filter("local")
    def local_time(iso: str) -> str:
        """Stored times are UTC; show this computer's local time, like the CLI does."""
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")

    @app.context_processor
    def helpers():
        return {"csrf": app.config["CSRF_TOKEN"], "icons": tracker.ICONS, "statuses": tracker.STATUSES,
                "levels": ats.LEVELS, "title_mark": packet.TITLE_MARK, "covers_text": packet.covers_text}

    def job_or_404(s: Store, ref: int):
        job = s.by_ref(ref)
        if job is None:
            abort(404, f"No job #{ref}.")
        return job

    def bank():
        try:
            return load_bullets(bullets_path), ""
        except BulletError as exc:
            return [], str(exc)

    @app.get("/")
    def jobs():
        status = request.args.get("status") or None
        profile = request.args.get("profile") or None
        q = (request.args.get("q") or "").strip().lower()
        if status and status not in tracker.STATUSES:
            status = None
        with store() as s:
            rows = s.tracked(profile, status)
            counts = s.counts(profile)
            profiles = sorted({r["profile"] for r in s.tracked()})
        if q:
            rows = [r for r in rows if q in f"{r['title']} {r['company']} {r['location'] or ''}".lower()]
        return render_template("jobs.html", rows=rows[:300], total=len(rows), counts=counts,
                               status=status, profile=profile, q=q, profiles=profiles)

    @app.route("/add", methods=["GET", "POST"])
    def add():
        form = request.form if request.method == "POST" else {}
        if request.method == "POST":
            try:
                job = manual.make_job(form.get("title", ""), form.get("company", ""), form.get("url", ""),
                                      form.get("description", ""), form.get("location", ""),
                                      True if form.get("remote") == "on" else None)
                with store() as s:
                    ref, new = manual.add(s, form.get("profile", ""), job)
            except manual.ManualError as exc:
                flash(str(exc), "error")
            else:
                flash(f"Added #{ref} {job.title} at {job.company}." if new
                      else f"Already stored as #{ref} (same link).", "ok")
                return redirect(url_for("job", ref=ref))
        return render_template("add.html", form=form, profiles=list_profiles())

    @app.get("/job/<int:ref>")
    def job(ref: int):
        with store() as s:
            row = job_or_404(s, ref)
            history = s.history(row["id"])
        bullets, bank_error = bank()
        try:
            preview = packet.build(row, load_profile(row["profile"]), bullets) if bullets else None
        except ProfileError as exc:
            preview, bank_error = None, str(exc)
        return render_template("job.html", job=row, history=history, preview=preview,
                               bank_error=bank_error, allowed=tracker.allowed(row["status"]),
                               has_packet=ref in packets)

    @app.post("/job/<int:ref>/move")
    def move(ref: int):
        with store() as s:
            try:
                form = request.form
                _, old, new, _ = tracker.move(s, ref, form.get("status", ""), form.get("note", ""))
                flash(f"#{ref}: {old} → {tracker.ICONS[new]} {new}", "ok")
            except tracker.TrackerError as exc:
                flash(str(exc), "error")
        return redirect(url_for("job", ref=ref))

    @app.post("/job/<int:ref>/packet")
    def make_packet(ref: int):
        bullets, bank_error = bank()
        if bank_error:
            flash(bank_error, "error")
            return redirect(url_for("job", ref=ref))
        rephrase, note = ai.rephraser(request.form.get("ai") == "on")
        if note:
            flash(note, "error")
        with store() as s:
            row = job_or_404(s, ref)
            p = packet.build(row, load_profile(row["profile"]), bullets, rephrase=rephrase)
            packet.write(p, config.data_dir() / "packets")
            for step in packet.to_ready(s, ref):
                flash(f"#{ref}: {step}", "ok")
        packets[ref] = p
        return redirect(url_for("show_packet", ref=ref))

    @app.get("/job/<int:ref>/packet")
    def show_packet(ref: int):
        p = packets.get(ref)
        if p is None:
            flash("No packet yet in this session. Build one below.", "error")
            return redirect(url_for("job", ref=ref))
        return render_template("packet.html", p=p, checklist=packet.CHECKLIST)

    @app.get("/job/<int:ref>/packet.md")
    def download_packet(ref: int):
        p = packets.get(ref)
        if p is None or p.path is None or not p.path.is_file():
            abort(404, "No packet file yet.")
        return send_file(p.path, as_attachment=True, download_name=p.path.name, mimetype="text/markdown")

    resume_pages.register(app, bullets_path, resume_path, store)
    return app
