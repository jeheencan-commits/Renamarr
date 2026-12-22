"""Start Renamarr: ``renamarr`` opens the page in your web browser."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser

from renamarr import __version__
from renamarr.server import serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="renamarr", description="Rename movies, TV and audiobooks.")
    parser.add_argument("--host", default=os.environ.get("RENAMARR_HOST", "127.0.0.1"),
                        help="Use 0.0.0.0 to open it to other computers (e.g. on a home server).")
    parser.add_argument("--port", type=int, default=int(os.environ.get("RENAMARR_PORT", "8787")))
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser window.")
    parser.add_argument("--version", action="version", version=f"Renamarr {__version__}")
    args = parser.parse_args(argv)

    try:
        server = serve(args.host, args.port)
    except OSError:
        # Already running? Just open the existing page.
        url = f"http://127.0.0.1:{args.port}/"
        print(f"Renamarr seems to be running already. Opening {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    shown = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
    url = f"http://{shown}:{args.port}/"
    print(f"Renamarr {__version__} is running at {url}")
    print("Keep this window open while you use it. Press Ctrl+C here to stop.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
