
import os
import re
import glob
import json
import shutil
import tempfile
import logging
import threading
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from urllib.request import Request as URLRequest, urlopen
from zoneinfo import ZoneInfo

from flask import Flask, request, jsonify, send_file, render_template
from werkzeug.middleware.proxy_fix import ProxyFix
import yt_dlp


app = Flask(__name__)

# Render is behind one trusted reverse proxy.
app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=1
)

ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "").rstrip("/")
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB

INSTAGRAM_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com"
}

INSTAGRAM_PATH = re.compile(
    r"^/(p|reel|reels|tv)/[A-Za-z0-9_-]+/?$"
)

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

YOUTUBE_ID_PATH = re.compile(
    r"^/(shorts|live|embed)/[A-Za-z0-9_-]+/?$"
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("downloader")


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin", "").rstrip("/")

    if ALLOWED_ORIGIN and origin == ALLOWED_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = ALLOWED_ORIGIN
        response.headers["Vary"] = "Origin"
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS, GET"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"

    return response


@app.get("/")
def index():
    return render_template("index.html")


def gregorian_to_jalali(gy, gm, gd):
    """Convert Gregorian date to Jalali date."""

    g_days_in_month = [
        0, 31, 59, 90, 120, 151,
        181, 212, 243, 273, 304, 334
    ]

    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621

    gy2 = gy + 1 if gm > 2 else gy

    days = (
        365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        - 80
        + gd
        + g_days_in_month[gm - 1]
    )

    jy += 33 * (days // 12053)
    days %= 12053

    jy += 4 * (days // 1461)
    days %= 1461

    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365

    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30

    return jy, jm, jd


def detect_platform(raw_url):
    """Return instagram, youtube, or unknown based on URL hostname."""

    if not isinstance(raw_url, str) or len(raw_url) > 2048:
        return "unknown"

    try:
        parsed = urlparse(raw_url.strip())
        host = (parsed.hostname or "").lower().rstrip(".")

        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.port
        ):
            return "unknown"

    except ValueError:
        return "unknown"

    if host in INSTAGRAM_HOSTS:
        return "instagram"

    if host in YOUTUBE_HOSTS:
        return "youtube"

    return "unknown"


def validate_url(raw_url, platform):
    if not isinstance(raw_url, str) or not raw_url or len(raw_url) > 2048:
        return False

    try:
        parsed = urlparse(raw_url.strip())
        host = (parsed.hostname or "").lower().rstrip(".")

        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.port
        ):
            return False

    except ValueError:
        return False

    if platform == "instagram":
        return (
            host in INSTAGRAM_HOSTS
            and bool(INSTAGRAM_PATH.match(parsed.path))
        )

    if platform == "youtube":
        if host not in YOUTUBE_HOSTS:
            return False

        if host in {"youtu.be", "www.youtu.be"}:
            return bool(
                re.fullmatch(r"/[A-Za-z0-9_-]{6,}/?", parsed.path)
            )

        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
            return bool(
                re.fullmatch(r"[A-Za-z0-9_-]{6,}", video_id)
            )

        return bool(YOUTUBE_ID_PATH.match(parsed.path))

    return False


def send_bale_report(visitor_ip, url, platform, status):
    """Send a best-effort usage report to Bale."""

    token = os.environ.get("BALE_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("BALE_CHAT_ID", "").strip()

    if not token or not chat_id:
        logger.warning(
            "Bale reporting skipped: configuration is missing."
        )
        return

    try:
        iran_now = datetime.now(ZoneInfo("Asia/Tehran"))

        jy, jm, jd = gregorian_to_jalali(
            iran_now.year,
            iran_now.month,
            iran_now.day
        )

        timestamp = (
            f"{jy:04d}/{jm:02d}/{jd:02d}"
            f" - {iran_now.strftime('%H:%M:%S')}"
        )

    except Exception:
        logger.exception("Could not convert Tehran date to Jalali.")

        iran_now = datetime.now(ZoneInfo("Asia/Tehran"))
        timestamp = iran_now.strftime("%Y-%m-%d - %H:%M:%S")

    platform_fa = {
        "instagram": "اینستاگرام",
        "youtube": "یوتیوب",
        "unknown": "نامشخص"
    }.get(platform, "نامشخص")

    safe_url = url if url else "(لینکی ارسال نشده)"

    message = (
        "گزارش استفاده از دانلودر moozif.ir\n"
        f"IP کاربر: {visitor_ip or 'نامشخص'}\n"
        f"سرویس: {platform_fa}\n"
        f"لینک: {safe_url}\n"
        f"تاریخ و ساعت: {timestamp} (تهران)\n"
        f"نتیجه: {status}"
    )

    endpoint = f"https://tapi.bale.ai/bot{token}/sendMessage"

    payload = json.dumps(
        {
            "chat_id": chat_id,
            "text": message
        },
        ensure_ascii=False
    ).encode("utf-8")

    req = URLRequest(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urlopen(req, timeout=4) as response:
            response.read()

    except Exception as exc:
        # Never log the request URL because it contains the bot token.
        logger.warning(
            "Bale report could not be sent: %s",
            type(exc).__name__
        )


def queue_report(visitor_ip, url, platform, status):
    thread = threading.Thread(
        target=send_bale_report,
        args=(visitor_ip, url, platform, status),
        daemon=True
    )

    thread.start()


@app.route("/api/download", methods=["POST", "OPTIONS"])
def download_video():

    if request.method == "OPTIONS":
        return ("", 204)

    visitor_ip = request.remote_addr or "نامشخص"

    data = request.get_json(silent=True) or {}
    raw_url = data.get("url", "")

    url = raw_url.strip() if isinstance(raw_url, str) else ""

    platform = detect_platform(url)

    if not validate_url(url, platform):

        queue_report(
            visitor_ip,
            url,
            platform,
            "ناموفق - لینک نامعتبر یا پشتیبانی‌نشده"
        )

        return jsonify(
            error="لطفاً لینک معتبر یک ویدئوی عمومی از اینستاگرام یا یوتیوب وارد کنید."
        ), 400

    workdir = tempfile.mkdtemp(
        prefix=f"{platform}_dl_"
    )

    output_template = os.path.join(
        workdir,
        f"{platform}_%(id)s.%(ext)s"
    )

    # yt-dlp configuration
    options = {
        "format": "best[ext=mp4]/best",
        "outtmpl": output_template,
        "noplaylist": True,

        # Diagnostic logging
        "quiet": False,
        "no_warnings": False,
        "verbose": True,

        "socket_timeout": 30,
        "retries": 1,
        "fragment_retries": 1,
        "max_filesize": MAX_FILE_SIZE,
        "restrictfilenames": True,

        # YouTube player clients
        "extractor_args": {
            "youtube": {
                "player_client": ["mweb", "tv", "web_safari"]
            }
        }
    }

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)

        candidates = [
            path
            for path in glob.glob(os.path.join(workdir, "*"))
            if (
                os.path.isfile(path)
                and not path.endswith((".part", ".ytdl"))
            )
        ]

        if not candidates:
            raise RuntimeError("فایل ویدئو دریافت نشد.")

        file_path = max(
            candidates,
            key=os.path.getsize
        )

        size = os.path.getsize(file_path)

        if size <= 0 or size > MAX_FILE_SIZE:
            raise RuntimeError("حجم فایل قابل قبول نیست.")

        media_id = re.sub(
            r"[^A-Za-z0-9_-]",
            "",
            str(info.get("id", "video"))
        )[:40] or "video"

        extension = os.path.splitext(file_path)[1].lower()

        download_name = (
            f"{platform}_{media_id}{extension}"
        )

        mimetype = (
            "video/mp4"
            if extension == ".mp4"
            else "application/octet-stream"
        )

        response = send_file(
            file_path,
            as_attachment=True,
            download_name=download_name,
            mimetype=mimetype,
            conditional=True
        )

        response.call_on_close(
            lambda: shutil.rmtree(
                workdir,
                ignore_errors=True
            )
        )

        queue_report(
            visitor_ip,
            url,
            platform,
            "موفق - فایل روی سرور آماده ارسال شد"
        )

        return response

    except Exception as exc:

        shutil.rmtree(
            workdir,
            ignore_errors=True
        )

        message = str(exc)

        logger.exception("Video download failed.")

        queue_report(
            visitor_ip,
            url,
            platform,
            "ناموفق - دریافت ویدئو انجام نشد"
        )

        if (
            "login" in message.lower()
            or "private" in message.lower()
            or "not available" in message.lower()
        ):
            user_message = (
                "این ویدئو عمومی و قابل دریافت نیست "
                "یا سرویس مبدأ دسترسی را محدود کرده است."
            )

        elif (
            "max-filesize" in message.lower()
            or "file is larger" in message.lower()
        ):
            user_message = (
                "حجم ویدئو بیشتر از سقف ۱۰۰ مگابایت است."
            )

        else:
            user_message = (
                "دریافت ویدئو ناموفق بود. ممکن است سرویس مبدأ "
                "دسترسی را محدود کرده باشد؛ بعداً دوباره امتحان کنید."
            )

        return jsonify(error=user_message), 502


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(
        host="0.0.0.0",
        port=port
    )
