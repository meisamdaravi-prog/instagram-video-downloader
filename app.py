import os
import re
import glob
import shutil
import tempfile
from urllib.parse import urlparse

from flask import Flask, request, jsonify, send_file, render_template
import yt_dlp

app = Flask(__name__)
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "").rstrip("/")

@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin", "").rstrip("/")
    if ALLOWED_ORIGIN and origin == ALLOWED_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = ALLOWED_ORIGIN
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS, GET"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response

MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB
ALLOWED_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
ALLOWED_PATH = re.compile(r"^/(p|reel|reels|tv)/[A-Za-z0-9_-]+/?$")

@app.get("/")
def index():
    return render_template("index.html")

def validate_instagram_url(raw_url):
    if not isinstance(raw_url, str) or len(raw_url) > 2048:
        return False
    parsed = urlparse(raw_url.strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        return False
    if parsed.username or parsed.password or parsed.port:
        return False
    return bool(ALLOWED_PATH.match(parsed.path))

@app.route("/api/download", methods=["POST", "OPTIONS"])
def download_video():
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()

    if not validate_instagram_url(url):
        return jsonify(error="لطفاً لینک معتبر یک پست یا ریلز عمومی اینستاگرام وارد کنید."), 400

    workdir = tempfile.mkdtemp(prefix="igdl_")
    output_template = os.path.join(workdir, "instagram_%(id)s.%(ext)s")

    options = {
        "format": "best[ext=mp4]/best",
        "outtmpl": output_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 20,
        "retries": 1,
        "fragment_retries": 1,
        "max_filesize": MAX_FILE_SIZE,
        "restrictfilenames": True,
    }

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)

        candidates = [
            p for p in glob.glob(os.path.join(workdir, "*"))
            if os.path.isfile(p) and not p.endswith((".part", ".ytdl"))
        ]
        if not candidates:
            raise RuntimeError("فایل ویدئو دریافت نشد.")

        file_path = max(candidates, key=os.path.getsize)
        size = os.path.getsize(file_path)
        if size <= 0 or size > MAX_FILE_SIZE:
            raise RuntimeError("حجم فایل قابل قبول نیست.")

        media_id = re.sub(r"[^A-Za-z0-9_-]", "", str(info.get("id", "video")))[:40] or "video"
        response = send_file(
            file_path,
            as_attachment=True,
            download_name=f"instagram_{media_id}.mp4" if file_path.lower().endswith(".mp4") else os.path.basename(file_path),
            mimetype="video/mp4" if file_path.lower().endswith(".mp4") else "application/octet-stream",
            conditional=True,
        )
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        return response

    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        message = str(exc)
        # Do not expose server paths or internal exception details.
        if "login" in message.lower() or "private" in message.lower() or "not available" in message.lower():
            user_message = "این پست عمومی و قابل دریافت نیست یا اینستاگرام دسترسی را محدود کرده است."
        elif "max-filesize" in message.lower() or "file is larger" in message.lower():
            user_message = "حجم ویدئو بیشتر از سقف ۱۰۰ مگابایت است."
        else:
            user_message = "دریافت ویدئو ناموفق بود. ممکن است اینستاگرام دسترسی را محدود کرده باشد؛ بعداً دوباره امتحان کنید."
        return jsonify(error=user_message), 502

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
