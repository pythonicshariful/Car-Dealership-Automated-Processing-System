from __future__ import annotations

import os
import json
from datetime import datetime
from pathlib import Path
from typing import List, Tuple

import redis
from rq import Queue
from rq.job import Job
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
    jsonify,
)
from werkzeug.utils import secure_filename

from extractor import (
    DEFAULT_IMAGE_MODE,
    OUTPUT_DIR,
    ImageMode,
    ensure_directories,
    process_pdf_file,
)
from social_publish import upload_to_facebook, upload_to_instagram

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_PATH = Path(OUTPUT_DIR)
ALLOWED_EXTENSIONS = {".pdf"}

ensure_directories(UPLOAD_DIR, OUTPUT_PATH)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "dev-secret")
app.config["UPLOAD_FOLDER"] = str(UPLOAD_DIR)

# Redis and RQ setup
redis_url = os.environ.get("REDIS_URL", "redis://localhost:6379")
try:
    redis_conn = redis.from_url(redis_url)
    redis_conn.ping()  # Test connection
    queue = Queue(connection=redis_conn)
    print("✓ Redis connected successfully")
except redis.exceptions.ConnectionError as e:
    print("=" * 70)
    print("ERROR: Redis connection failed!")
    print(f"Attempted to connect to: {redis_url}")
    print("=" * 70)
    print("SOLUTION: Set the REDIS_URL environment variable")
    print("See REDIS_SETUP.md for step-by-step instructions")
    print("=" * 70)
    redis_conn = None
    queue = None


def allowed_file(filename: str) -> bool:
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def build_file_links(run_dir: Path) -> List[dict]:
    links: List[dict] = []
    for artifact in sorted(run_dir.glob("*")):
        if artifact.is_file():
            rel_path = artifact.relative_to(OUTPUT_PATH)
            links.append(
                {
                    "name": artifact.name,
                    "url": url_for("download_file", subpath=rel_path.as_posix()),
                    "is_image": artifact.suffix.lower() in {".jpg", ".jpeg", ".png"},
                    "folder": run_dir.name,
                    "relative_path": rel_path.as_posix(),
                }
            )
    return links


def load_json_text(run_dir: Path) -> str | None:
    json_path = run_dir / "vehicle_info.json"
    if not json_path.exists():
        return None
    try:
        with open(json_path, "r", encoding="utf-8") as json_file:
            data = json.load(json_file)
        return json.dumps(data, ensure_ascii=False, indent=2)
    except Exception:
        return None


def load_vehicle_record(run_dir: Path) -> dict | None:
    json_path = run_dir / "vehicle_info.json"
    if not json_path.exists():
        return None
    try:
        with open(json_path, "r", encoding="utf-8") as json_file:
            return json.load(json_file)
    except Exception:
        return None


def recent_runs(limit: int = 5) -> List[dict]:
    runs = sorted(
        [d for d in OUTPUT_PATH.glob("*") if d.is_dir()],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )[:limit]
    data = []
    for run_dir in runs:
        files = build_file_links(run_dir)
        data.append(
            {
                "name": run_dir.name,
                "files": files,
                "images": [link for link in files if link["is_image"]],
                "json_text": load_json_text(run_dir),
            }
        )
    return data


@app.route("/", methods=["GET", "POST"])
def index():
    result = None
    job_id = request.args.get("job_id")
    
    # Check if we're displaying results from a completed job
    if job_id:
        try:
            job = Job.fetch(job_id, connection=redis_conn)
            if job.is_finished and job.result:
                run_dir = Path(job.result)
                if run_dir.exists():
                    files = build_file_links(run_dir)
                    result = {
                        "folder": run_dir.name,
                        "files": files,
                        "images": [link for link in files if link["is_image"]],
                        "json_text": load_json_text(run_dir),
                    }
                    flash("Verarbeitung abgeschlossen!")
        except Exception:
            pass
    
    if request.method == "POST":
        pdf = request.files.get("pdf")
        image_mode = request.form.get("image_mode", DEFAULT_IMAGE_MODE)
        if not pdf or pdf.filename == "":
            flash("Bitte wählen Sie eine PDF-Datei aus.")
            return redirect(request.url)
        if not allowed_file(pdf.filename):
            flash("Nur PDF-Dateien werden unterstützt.")
            return redirect(request.url)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{timestamp}_{secure_filename(pdf.filename)}"
        target_path = UPLOAD_DIR / filename
        pdf.save(target_path)

        # Check if Redis is available - REQUIRED for background processing
        if queue is None or redis_conn is None:
            flash(
                "FEHLER: Redis ist nicht konfiguriert. "
                "Bitte REDIS_URL Umgebungsvariable setzen. "
                "Siehe REDIS_SETUP.md für Anleitung.",
                "error"
            )
            return redirect(request.url)

        # Enqueue the job for background processing
        job = queue.enqueue(
            process_pdf_file,
            str(target_path),
            image_mode=image_mode,
            job_timeout="10m"
        )
        
        flash("PDF wird verarbeitet... Die Seite wird automatisch aktualisiert.", "info")
        return render_template(
            "index.html",
            result=None,
            recent_runs=recent_runs(),
            default_mode=DEFAULT_IMAGE_MODE,
            job_id=job.id,
            processing=True,
        )

    return render_template(
        "index.html",
        result=result,
        recent_runs=recent_runs(),
        default_mode=DEFAULT_IMAGE_MODE,
    )


@app.route("/job_status/<job_id>")
def job_status(job_id: str):
    try:
        job = Job.fetch(job_id, connection=redis_conn)
        
        if job.is_finished:
            run_dir = Path(job.result) if job.result else None
            if run_dir and run_dir.exists():
                files = build_file_links(run_dir)
                return jsonify({
                    "status": "finished",
                    "result": {
                        "folder": run_dir.name,
                        "files": files,
                        "images": [link for link in files if link["is_image"]],
                    }
                })
            else:
                return jsonify({"status": "finished", "result": None, "error": "No output generated"})
        elif job.is_failed:
            return jsonify({"status": "failed", "error": str(job.exc_info)})
        else:
            return jsonify({"status": "processing"})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)})


@app.route("/download/<path:subpath>")
def download_file(subpath: str):
    return send_from_directory(OUTPUT_PATH, subpath, as_attachment=True)


@app.post("/share/<platform>")
def share(platform: str):
    run_folder = request.form.get("run_folder")
    image_name = request.form.get("image_name")
    if not run_folder or not image_name:
        flash("Ungültige Anforderung.", "error")
        return redirect(url_for("index"))

    image_path = OUTPUT_PATH / run_folder / image_name
    if not image_path.exists():
        flash("Bild nicht gefunden.", "error")
        return redirect(url_for("index"))

    try:
        if platform == "facebook":
            vehicle_record = load_vehicle_record(OUTPUT_PATH / run_folder)
            fb_result = upload_to_facebook(image_path, vehicle_record)
            fb_payload = fb_result.get("response", {})
            post_identifier = fb_payload.get("post_id") or fb_payload.get("id")
            caption_preview = fb_result.get("caption", "")[:200]
            flash(
                f"Facebook Upload erfolgreich."
                f"{f' Beitrag-ID: {post_identifier}.' if post_identifier else ''}"
                f"{f' Caption: {caption_preview}' if caption_preview else ''}",
                "success",
            )
        elif platform == "instagram":
            vehicle_record = load_vehicle_record(OUTPUT_PATH / run_folder)
            # Pass the local file path - upload_to_instagram will handle getting a public URL
            ig_result = upload_to_instagram(image_path, vehicle_record)
            caption_preview = ig_result.get("caption", "")[:200]
            flash(
                f"Instagram Upload erfolgreich."
                f"{f' Caption: {caption_preview}' if caption_preview else ''}",
                "success",
            )
        else:
            flash("Unbekannte Plattform.", "error")
    except Exception as exc:
        flash(f"Upload fehlgeschlagen: {exc}", "error")

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))

