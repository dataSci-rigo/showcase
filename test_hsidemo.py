"""run_hsidemo.py in a temporary site folder (no real files touched): page, MP4 byte ranges, path confinement, no
write methods. Run: conda run -n p312 python test_hsidemo.py"""
import argparse
import sys
import tempfile
from pathlib import Path

from run_hsidemo import create_app


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    fails = []

    def check(name, ok, info=""):
        print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))
        if not ok:
            fails.append(name)

    with tempfile.TemporaryDirectory() as d:
        site = Path(d) / "site"
        (site / "videos").mkdir(parents=True)
        (site / "index.html").write_text("<html><title>HSI demo</title></html>")
        (site / "videos" / "c1.mp4").write_bytes(bytes(range(256)) * 40)
        (Path(d) / "secret.txt").write_text("outside")
        (site / "downloads").mkdir()
        (site / "downloads" / "code.zip").write_bytes(b"zip")
        trk = Path(d) / "tracker"
        trk.mkdir()
        (trk / "index.html").write_text("<html><title>Star Tracker</title></html>")
        (trk / "fig.png").write_bytes(b"png")
        c = create_app(site, trk).test_client()
        r = c.get("/")
        check("index served", r.status_code == 200 and b"HSI demo" in r.data)
        r = c.get("/videos/c1.mp4", headers={"Range": "bytes=100-199"})
        check("byte range 206", r.status_code == 206 and len(r.data) == 100 and r.data[0] == 100,
              f"{r.status_code} {len(r.data)}")
        check("accept-ranges", r.headers.get("Accept-Ranges") == "bytes")
        check("content type mp4", r.headers.get("Content-Type", "").startswith("video/mp4"))
        r = c.get("/../secret.txt")
        check("no escape (..)", r.status_code == 404, str(r.status_code))
        r = c.get("/%2e%2e/secret.txt")
        check("no escape (encoded)", r.status_code == 404, str(r.status_code))
        r = c.post("/videos/c1.mp4")
        check("POST refused", r.status_code == 405, str(r.status_code))
        r = c.head("/videos/c1.mp4")
        check("HEAD works", r.status_code == 200 and r.data == b"")
        check("missing file 404", c.get("/videos/none.mp4").status_code == 404)
        check("downloads refused", c.get("/downloads/code.zip").status_code == 404)
        check("downloads refused (./)", c.get("/./downloads/code.zip").status_code == 404)
        r = c.get("/star-tracker/")
        check("star tracker page", r.status_code == 200 and b"Star Tracker" in r.data, str(r.status_code))
        check("star tracker asset", c.get("/star-tracker/fig.png").status_code == 200)
        r = c.get("/star-tracker")
        check("star tracker slash redirect", r.status_code == 301 and r.headers["Location"].endswith("star-tracker/"),
              f"{r.status_code} {r.headers.get('Location')}")
        check("star tracker no escape", c.get("/star-tracker/../secret.txt").status_code == 404)
        check("star tracker POST refused", c.post("/star-tracker/").status_code == 405)
        empty = create_app(Path(d) / "nothing").test_client()
        check("no index yet: 404", empty.get("/").status_code == 404)
    print(f"{'ALL PASS' if not fails else f'{len(fails)} FAILED'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
