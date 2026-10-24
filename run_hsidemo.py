"""
Serves the hyperspectral tracking demo on 127.0.0.1:8013 for the portal, read-only,
WITHOUT touching that project: the page and the videos live in ~/Documents/unreal/demo/site (index.html, videos/*.mp4,
posters/*.jpg, data/*.json), built by ~/Documents/unreal/demo/hsi_demo_video.py. /star-tracker/ serves the star
tracker page from ~/Documents/rhoman_hsi/docs/slides/star_tracker/site, linked from the demo page.

GET/HEAD only. Video files are served with werkzeug's send_from_directory (conditional=True), which answers HTTP Range
requests with 206, so MP4 seeking works through the proxy. Paths are confined to the site folder,
and downloads/ (the code and data zips) is refused until the user asks for it to be served.

Run:  conda run -n p312 python run_hsidemo.py
"""
import argparse
import os
import posixpath
from pathlib import Path

from flask import Flask, abort, redirect, send_from_directory

SITE_DIR = Path(os.environ.get("HSIDEMO_SITE", Path.home() / "Documents" / "unreal" / "demo" / "site"))
PORT = 8013
# the star tracker page (an aiding sensor for the same project), linked from the demo page as star-tracker/
STARTRACKER_DIR = Path(os.environ.get("STARTRACKER_SITE", Path.home() / "Documents" / "rhoman_hsi" / "docs" / "slides"
                                      / "star_tracker" / "site"))
BLOCKED_DIRS = {"downloads"}    # code/data zips: not served until the user says so (2026-10-19)


def create_app(site_dir: Path = SITE_DIR, tracker_dir: Path = STARTRACKER_DIR) -> Flask:
    app = Flask(__name__, static_folder=None)

    @app.route("/", methods=["GET", "HEAD"])
    def index():
        if not (site_dir / "index.html").is_file():
            abort(404)
        return send_from_directory(site_dir, "index.html", max_age=0)

    @app.route("/star-tracker", methods=["GET", "HEAD"])
    def tracker_slash():
        return redirect("star-tracker/", code=301)

    @app.route("/star-tracker/", methods=["GET", "HEAD"])
    @app.route("/star-tracker/<path:path>", methods=["GET", "HEAD"])
    def tracker(path="index.html"):
        return send_from_directory(tracker_dir, path, conditional=True, max_age=300)    # safe_join inside

    @app.route("/<path:path>", methods=["GET", "HEAD"])
    def files(path):
        parts = [x for x in posixpath.normpath("/" + path).split("/") if x]
        if parts and parts[0].lower() in BLOCKED_DIRS:
            abort(404)
        return send_from_directory(site_dir, path, conditional=True, max_age=300)    # safe_join inside

    return app


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--site", default=str(SITE_DIR), help="folder with index.html (default %(default)s)")
    args = ap.parse_args()
    create_app(Path(args.site)).run(host=os.environ.get("BIND_HOST", "127.0.0.1"), port=args.port,
                                    debug=False, threaded=True)


if __name__ == "__main__":
    main()
