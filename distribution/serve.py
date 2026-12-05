#!/usr/bin/env python3
"""Build the distribution site and serve it locally for a browser preview."""

from __future__ import annotations

import argparse
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "dist" / "site"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    subprocess.run([sys.executable, str(ROOT / "distribution" / "build.py")], cwd=ROOT, check=True)
    handler = partial(SimpleHTTPRequestHandler, directory=str(SITE))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"NCC site ready at http://127.0.0.1:{args.port}/ (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local preview.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
