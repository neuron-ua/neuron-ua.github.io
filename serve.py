"""Локальный просмотр: python serve.py → http://localhost:8777/neuron-ua-site/"""
import http.server
import json
import os
from pathlib import Path

root = Path(__file__).parent
cfg = json.loads((root / "config.json").read_text(encoding="utf-8"))
prefix = "/" + cfg["site_url"].split("://", 1)[1].partition("/")[2].strip("/")
os.chdir(root / "_site")


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        if prefix != "/" and path.startswith(prefix):
            path = path[len(prefix):] or "/"
        return super().translate_path(path)


http.server.ThreadingHTTPServer(("127.0.0.1", 8777), H).serve_forever()
