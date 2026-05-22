from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import cv2
import os
import shutil
import uuid
import time
import re
from concurrent.futures import ThreadPoolExecutor

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=False)


@app.before_request
def handle_options():
    from flask import request as req
    if req.method == "OPTIONS":
        from flask import make_response
        resp = make_response()
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.status_code = 200
        return resp

UPLOAD_FOLDER = "uploads"
FRAMES_FOLDER = "frames"
MAX_WORKERS = min(16, (os.cpu_count() or 4) * 2)

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(FRAMES_FOLDER, exist_ok=True)

_executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)


# ── Frame writer ──────────────────────────────────────────────────────────────
def _write_frame(args):
    filepath, frame, quality, max_dim = args
    if max_dim:
        h, w = frame.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / max(h, w)
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)),
                               interpolation=cv2.INTER_AREA)
    cv2.imwrite(filepath, frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return filepath


# ── Read + dispatch ───────────────────────────────────────────────────────────
def _read_and_dispatch(cap, frames_dir, frame_step, quality, max_dim):
    fps    = cap.get(cv2.CAP_PROP_FPS)
    width  = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    futures = []
    frame_index = read_index = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if read_index % frame_step == 0:
            filename = f"frame_{frame_index:06d}.jpg"
            filepath = os.path.join(frames_dir, filename)
            fut = _executor.submit(_write_frame, (filepath, frame, quality, max_dim))
            futures.append((frame_index, filename, fut))
            frame_index += 1
        read_index += 1

    return futures, frame_index, fps, width, height


# ── URL downloader via yt-dlp ─────────────────────────────────────────────────
def _download_url(url: str, out_path: str) -> dict:
    """
    Downloads video from URL using yt-dlp.
    Returns info dict with title, duration, thumbnail etc.
    Raises RuntimeError on failure.
    """
    import subprocess, json

    # Get info first
    info_cmd = [
        "yt-dlp", "--dump-json", "--no-playlist",
        "--socket-timeout", "30",
        url
    ]
    info_result = subprocess.run(info_cmd, capture_output=True, text=True, timeout=60)
    if info_result.returncode != 0:
        raise RuntimeError(f"Could not fetch video info: {info_result.stderr.strip()[:200]}")

    info = json.loads(info_result.stdout.split('\n')[0])

    # Download best video (max 1080p, prefer mp4)
    dl_cmd = [
        "yt-dlp",
        "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]/best",
        "--merge-output-format", "mp4",
        "--no-playlist",
        "--socket-timeout", "30",
        "-o", out_path,
        url
    ]
    dl_result = subprocess.run(dl_cmd, capture_output=True, text=True, timeout=600)
    if dl_result.returncode != 0:
        raise RuntimeError(f"Download failed: {dl_result.stderr.strip()[:200]}")

    return {
        "title":     info.get("title", "Unknown"),
        "uploader":  info.get("uploader", ""),
        "duration":  info.get("duration", 0),
        "thumbnail": info.get("thumbnail", ""),
        "platform":  info.get("extractor_key", "Unknown"),
    }


# ── Common extraction logic ────────────────────────────────────────────────────
def _process_video(video_path, frame_step, quality, max_dim):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError("Could not open video file")

    session_id = str(uuid.uuid4())
    frames_dir = os.path.join(FRAMES_FOLDER, session_id)
    os.makedirs(frames_dir, exist_ok=True)

    total_raw = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    futures, frame_count, fps, width, height = _read_and_dispatch(
        cap, frames_dir, frame_step, quality, max_dim
    )
    cap.release()

    frame_paths = [None] * frame_count
    for idx, filename, fut in futures:
        fut.result()
        frame_paths[idx] = f"/frames/{session_id}/{filename}"

    duration = total_raw / fps if fps > 0 else 0
    return session_id, frame_paths, frame_count, fps, width, height, duration


# ── /extract  (file upload) ───────────────────────────────────────────────────
@app.route("/extract", methods=["POST"])
def extract_frames():
    frame_step = int(request.form.get("frame_step", 1))
    quality    = int(request.form.get("quality", 80))
    max_dim    = request.form.get("max_dim")
    max_dim    = int(max_dim) if max_dim else None

    if "video" not in request.files:
        return jsonify({"error": "No video file provided"}), 400
    video_file = request.files["video"]
    if not video_file.filename:
        return jsonify({"error": "Empty filename"}), 400

    tmp_id = str(uuid.uuid4())
    video_path = os.path.join(UPLOAD_FOLDER, f"{tmp_id}.mp4")

    t0 = time.perf_counter()
    with open(video_path, "wb") as f:
        while chunk := video_file.stream.read(1 << 22):
            f.write(chunk)

    try:
        session_id, frame_paths, frame_count, fps, width, height, duration = \
            _process_video(video_path, frame_step, quality, max_dim)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        if os.path.exists(video_path):
            os.remove(video_path)

    return jsonify({
        "session_id":   session_id,
        "source":       "upload",
        "total_frames": frame_count,
        "fps":          round(fps, 2),
        "resolution":   f"{width}x{height}",
        "duration":     round(duration, 2),
        "frame_step":   frame_step,
        "elapsed_sec":  round(time.perf_counter() - t0, 3),
        "frames":       frame_paths,
    })


# ── /extract-url  (YouTube / any URL) ────────────────────────────────────────
@app.route("/extract-url", methods=["POST"])
def extract_url():
    data = request.get_json(silent=True) or {}
    url        = (data.get("url") or "").strip()
    frame_step = int(data.get("frame_step", 1))
    quality    = int(data.get("quality", 80))
    max_dim    = data.get("max_dim")
    max_dim    = int(max_dim) if max_dim else None

    if not url:
        return jsonify({"error": "No URL provided"}), 400

    # Basic URL sanity check
    if not re.match(r'^https?://', url):
        return jsonify({"error": "Invalid URL — must start with http:// or https://"}), 400

    tmp_id = str(uuid.uuid4())
    video_path = os.path.join(UPLOAD_FOLDER, f"{tmp_id}.mp4")

    t0 = time.perf_counter()

    # Download
    try:
        video_info = _download_url(url, video_path)
    except RuntimeError as e:
        if os.path.exists(video_path):
            os.remove(video_path)
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        if os.path.exists(video_path):
            os.remove(video_path)
        return jsonify({"error": f"Unexpected download error: {str(e)[:200]}"}), 500

    # Extract
    try:
        session_id, frame_paths, frame_count, fps, width, height, duration = \
            _process_video(video_path, frame_step, quality, max_dim)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 400
    finally:
        if os.path.exists(video_path):
            os.remove(video_path)

    return jsonify({
        "session_id":   session_id,
        "source":       "url",
        "video_title":  video_info["title"],
        "uploader":     video_info["uploader"],
        "platform":     video_info["platform"],
        "thumbnail":    video_info["thumbnail"],
        "total_frames": frame_count,
        "fps":          round(fps, 2),
        "resolution":   f"{width}x{height}",
        "duration":     round(duration, 2),
        "frame_step":   frame_step,
        "elapsed_sec":  round(time.perf_counter() - t0, 3),
        "frames":       frame_paths,
    })


# ── /video-info  (preview before extracting) ─────────────────────────────────
@app.route("/video-info", methods=["POST"])
def video_info():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "No URL"}), 400

    import subprocess, json
    cmd = ["yt-dlp", "--dump-json", "--no-playlist", "--socket-timeout", "15", url]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            return jsonify({"error": "Could not fetch video info"}), 400
        info = json.loads(result.stdout.split('\n')[0])
        return jsonify({
            "title":     info.get("title", "Unknown"),
            "uploader":  info.get("uploader", ""),
            "duration":  info.get("duration", 0),
            "thumbnail": info.get("thumbnail", ""),
            "platform":  info.get("extractor_key", "Unknown"),
            "view_count": info.get("view_count", 0),
        })
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 500


# ── Serve frames ──────────────────────────────────────────────────────────────
@app.route("/frames/<session_id>/<filename>")
def serve_frame(session_id, filename):
    frames_dir = os.path.join(FRAMES_FOLDER, session_id)
    resp = send_from_directory(frames_dir, filename)
    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


# ── Cleanup ───────────────────────────────────────────────────────────────────
@app.route("/cleanup/<session_id>", methods=["DELETE"])
def cleanup(session_id):
    frames_dir = os.path.join(FRAMES_FOLDER, session_id)
    if os.path.exists(frames_dir):
        shutil.rmtree(frames_dir)
    return jsonify({"message": "Cleaned up"})


@app.route("/info")
def info():
    return jsonify({"workers": MAX_WORKERS, "cpu_cores": os.cpu_count()})


if __name__ == "__main__":
    app.run(debug=False, port=3000, threaded=True)