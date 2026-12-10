"""
Build static Firebase Hosting bundle (`firebase_public/`) from Flask Jinja templates.
Connects frontend on Firebase Hosting to the Python Flask backend (Render or HTTPS tunnel).
"""
import argparse
import os
import shutil

from app import app

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "firebase_public")

ROUTES = {
    "/": "index.html",
    "/currency": os.path.join("currency", "index.html"),
    "/objects": os.path.join("objects", "index.html"),
    "/bills": os.path.join("bills", "index.html"),
    "/pay": os.path.join("pay", "index.html"),
    "/payment": os.path.join("payment", "index.html"),
    "/emergency": os.path.join("emergency", "index.html"),
    "/emergency/map": os.path.join("emergency", "map", "index.html"),
}


def build(backend_url: str):
    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    os.makedirs(OUT_DIR, exist_ok=True)

    # Render all Flask routes cleanly using Flask test client
    client = app.test_client()
    for route_path, rel_out in ROUTES.items():
        resp = client.get(route_path)
        if resp.status_code != 200:
            raise RuntimeError(f"Route {route_path} returned {resp.status_code}")
        dest_file = os.path.join(OUT_DIR, rel_out)
        os.makedirs(os.path.dirname(dest_file), exist_ok=True)
        with open(dest_file, "wb") as f:
            f.write(resp.data)

    # Write 404 fallback page (clone of Home so deep links recover cleanly)
    shutil.copyfile(os.path.join(OUT_DIR, "index.html"), os.path.join(OUT_DIR, "404.html"))

    # Copy static assets (exclude local audio_cache to keep deploy fast; TTS runs via backend /api/tts)
    src_static = os.path.join(BASE_DIR, "static")
    dst_static = os.path.join(OUT_DIR, "static")
    shutil.copytree(
        src_static,
        dst_static,
        ignore=shutil.ignore_patterns("audio_cache", "__pycache__"),
    )

    # Configure backend API URL for Firebase Hosting frontend
    clean_backend = backend_url.strip().rstrip("/")
    cfg_path = os.path.join(OUT_DIR, "backend_config.js")
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write(
            "// Point Firebase Hosting frontend to Python Flask Backend (Render / Cloud Tunnel)\n"
            f'window.SMART_ASSIST_API_BASE = "{clean_backend}";\n'
        )

    print(f"[Firebase Export] Built {len(ROUTES)} pages into {OUT_DIR}")
    print(f"[Firebase Export] Backend API base set to: {clean_backend or '(same-origin)'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--backend-url",
        default="https://grams-prepared-demanding-carlos.trycloudflare.com",
        help="Live HTTPS Python Flask backend URL (e.g. https://smart-assist-backend.onrender.com)",
    )
    args = parser.parse_args()
    build(args.backend_url)
