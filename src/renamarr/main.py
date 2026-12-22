"""Start Renamarr: ``renamarr`` opens the page in your web browser."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.request
import webbrowser

from renamarr import __version__
from renamarr.server import serve


def _local(port: int, path: str, token: str = "", body: bytes | None = None) -> bytes:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
                                     headers={"X-Renamarr": token, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
    with opener.open(request, timeout=3) as response:
        return response.read()


def replace_old_copy(port: int) -> bool:
    """If an older (or different) Renamarr is already running on this port, ask it to quit.

    Returns True when the port is free again, so this version can start. Works with 2.0 too:
    it reads the page's token and calls the same Quit the Quit button uses.
    """
    try:
        page = _local(port, "/").decode("utf-8", "replace")
        found = re.search(r'const TOKEN = "([^"]+)"', page)
        if not found:
            return False
        token = found.group(1)
        info = json.loads(_local(port, "/api/info", token, b"{}"))
        if info.get("version") == __version__:
            return False  # same version: just open it
        print(f"Closing the older Renamarr {info.get('version')} that is still running...")
        _local(port, "/api/quit", token, b"{}")
    except (OSError, ValueError):
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="renamarr", description="Rename movies, TV and audiobooks.")
    parser.add_argument("--host", default=os.environ.get("RENAMARR_HOST", "127.0.0.1"),
                        help="Use 0.0.0.0 to open it to other computers (e.g. on a home server).")
    parser.add_argument("--port", type=int, default=int(os.environ.get("RENAMARR_PORT", "8787")))
    parser.add_argument("--no-browser", action="store_true", help="Don't open a browser window.")
    parser.add_argument("--version", action="version", version=f"Renamarr {__version__}")
    parser.add_argument("--icon-path", action="store_true",
                        help="Print where the app icon is (used by the installers).")
    args = parser.parse_args(argv)
    if args.icon_path:
        from importlib import resources

        print(resources.files("renamarr").joinpath("web/icon-256.png"))
        return 0

    try:
        server = serve(args.host, args.port)
    except OSError:
        server = None
        if replace_old_copy(args.port):
            for _ in range(20):
                time.sleep(0.25)
                try:
                    server = serve(args.host, args.port)
                    break
                except OSError:
                    continue
    if server is None:
        # Already running (the same version)? Just open the existing page.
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
