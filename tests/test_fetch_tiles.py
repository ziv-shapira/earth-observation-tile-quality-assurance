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
def server(monkeypatch):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            body = b"II*\0data" if self.path.startswith("/file") else b"<html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}/"
    monkeypatch.setattr(fetch_tiles, "STORAGE", url)
    yield url, seen
    httpd.shutdown()
    httpd.server_close()


def test_file_is_saved(server, tmp_path):
    url, seen = server
    fetch_tiles.download(f"{url}file", "key=1", tmp_path / "a.tif")
    assert (tmp_path / "a.tif").read_bytes() == b"II*\0data"
    assert seen == ["/file?key=1"]


def test_web_page_is_not_saved_as_a_tile(server, tmp_path):
    with pytest.raises(fetch_tiles.DownloadError, match="not a GeoTIFF"):
        fetch_tiles.download(f"{server[0]}page", "key=1", tmp_path / "a.tif")
    assert list(tmp_path.iterdir()) == []


def test_other_hosts_are_refused(server, tmp_path):
    with pytest.raises(fetch_tiles.DownloadError, match="unexpected address"):
        fetch_tiles.download("http://example.com/file", "key=1", tmp_path / "a.tif")
    assert server[1] == list(tmp_path.iterdir()) == []
