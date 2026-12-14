"""Serve the design prototype and forward its requests to a loopback VietMusicGraph API."""

from argparse import ArgumentParser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


PROTOTYPE = Path(__file__).resolve().parent
REPOSITORY = PROTOTYPE.parents[2]


class PreviewHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, api_port, cytoscape, **kwargs):
        self.api_port = api_port
        self.cytoscape = cytoscape
        super().__init__(*args, directory=str(PROTOTYPE), **kwargs)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith("/api/v1/"):
            self.forward("GET")
        elif path == "/vendor/cytoscape.js":
            if not self.cytoscape.is_file():
                self.send_error(404, "Build the existing frontend or supply --cytoscape")
                return
            self.respond(200, "text/javascript; charset=utf-8", self.cytoscape.read_bytes())
        else:
            super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path != "/api/v1/chat/query":
            self.send_error(405)
            return
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 4096:
            self.send_error(400)
            return
        self.forward("POST", self.rfile.read(size))

    def forward(self, method, body=None):
        request = Request(
            f"http://127.0.0.1:{self.api_port}{self.path}",
            data=body,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=45) as response:
                self.respond(response.status, response.headers.get_content_type(), response.read())
        except HTTPError as error:
            self.respond(error.code, error.headers.get_content_type(), error.read())
        except (URLError, TimeoutError):
            self.respond(503, "application/json", b'{"detail":"Local VietMusicGraph API is unavailable."}')

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--api-port", type=int, default=8765)
    parser.add_argument(
        "--cytoscape",
        type=Path,
        default=REPOSITORY / "app/frontend/node_modules/cytoscape/dist/cytoscape.min.js",
    )
    args = parser.parse_args()
    handler = partial(PreviewHandler, api_port=args.api_port, cytoscape=args.cytoscape)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Atlas prototype at http://127.0.0.1:{args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
