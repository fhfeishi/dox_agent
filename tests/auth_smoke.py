"""Optional real-browser check: crawl4ai reuses a saved login state on a cookie-protected page.

Not collected by pytest (no ``test_`` functions, needs a real browser). Run it explicitly:

    .venv/bin/python tests/auth_smoke.py

Prerequisites: ``crawl4ai`` installed and Playwright's Chromium available
(``python -m playwright install chromium``). It starts its own local fixture server on a random
port and never touches a real site or real credentials. When the browser cannot start, the run
fails with crawl4ai's own message; that is an environment gap, not a product regression.
"""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from src.parsers import crawl4ai_page


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        signed_in = "fixture=allowed" in self.headers.get("Cookie", "")
        text = "PRIVATE_FIXTURE_CONTENT" if signed_in else "LOGIN_REQUIRED"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        paragraphs = "<p>This local fixture checks browser session reuse for document extraction.</p>" * 8
        self.wfile.write(
            f"<!doctype html><html><head><title>Fixture</title></head><body><main><h1>{text}</h1>{paragraphs}</main></body></html>".encode()
        )

    def log_message(self, *args):
        pass


async def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        _, public = await crawl4ai_page(url, {})
        state = {
            "cookies": [
                {
                    "name": "fixture",
                    "value": "allowed",
                    "domain": "127.0.0.1",
                    "path": "/",
                    "expires": -1,
                    "httpOnly": True,
                    "secure": False,
                    "sameSite": "Lax",
                }
            ],
            "origins": [],
        }
        _, private = await crawl4ai_page(url, {"storage_state": state})
        assert "LOGIN_REQUIRED" in public
        assert "PRIVATE_FIXTURE_CONTENT" in private
        assert "LOGIN_REQUIRED" not in private
        print("Crawl4AI storage-state reuse passed on cookie-protected local fixture")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    asyncio.run(main())
