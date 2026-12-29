import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "fetch_tiles.py"
spec = importlib.util.spec_from_file_location("fetch_tiles", SCRIPT)
fetch_tiles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_tiles)


@pytest.fixture
def server():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen[self.path] = self.headers.get("Authorization")
            if self.path == "/start":
                self.send_response(303)
                self.send_header("Location", "/file")
                self.end_headers()
                return
            body = b"II*\0data" if self.path == "/file" else b"<html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", seen
    httpd.shutdown()
    httpd.server_close()


def test_token_is_not_sent_after_a_redirect(server, tmp_path):
    url, seen = server
    fetch_tiles.download(f"{url}/start", tmp_path / "a.tif", "secret")
    assert (tmp_path / "a.tif").read_bytes() == b"II*\0data"
    assert seen == {"/start": "Bearer secret", "/file": None}


def test_sign_in_page_is_not_saved_as_a_tile(server, tmp_path):
    with pytest.raises(fetch_tiles.DownloadError):
        fetch_tiles.download(f"{server[0]}/login", tmp_path / "a.tif", "secret")
    assert list(tmp_path.iterdir()) == []
