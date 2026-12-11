"""Serve the web app and case study locally (`make app`).

uv run python -m text_to_sql.serve               # http://localhost:8000/app/
uv run python -m text_to_sql.serve --stand-in    # also start the local stand-in API, no key needed
"""

from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from text_to_sql.config import SITE_DIR
from text_to_sql.mock_api import MockAPI


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--stand-in", action="store_true", help="answer with reference SQL, offline"
    )
    args = parser.parse_args()
    url = f"http://localhost:{args.port}/app/"
    if args.stand_in:
        MockAPI(port=8787).__enter__()
        url += "?api=http://127.0.0.1:8787"
        print(
            "stand-in API on http://127.0.0.1:8787 (reference SQL, no real model, nothing billed)"
        )
    handler = partial(SimpleHTTPRequestHandler, directory=str(SITE_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    print(f"open {url}  (Ctrl+C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
