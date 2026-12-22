"""A small local server, needed for uploading a CSV and saving decisions.

    python3 -m ledgermind.server

It listens on this computer only. Nothing is sent over the internet.
"""

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from ledgermind.database import DATABASE_FILE, PROJECT_FOLDER
from ledgermind.decisions import DecisionError, save_decision
from ledgermind.load import AlreadyLoaded, LoadError, load_source
from ledgermind.review import review_source
from ledgermind.sources.base import SourceError
from ledgermind.sources.csv_source import CsvSource
from ledgermind.sources.demo_source import DemoSource

# The only files the server will hand out.
PAGE_FILES = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/memo.js": ("memo.js", "text/javascript"),
    "/demo-results.js": ("demo-results.js", "text/javascript"),
}
LARGEST_UPLOAD = 10_000_000  # bytes
PORTS_TO_TRY = range(8000, 8010)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        page_file = PAGE_FILES.get(urlsplit(self.path).path)
        if page_file is None:
            self._send(404, "text/plain", b"Not found")
            return
        name, content_type = page_file
        self._send(200, content_type, (PROJECT_FOLDER / name).read_bytes())

    def do_POST(self):
        address = urlsplit(self.path)
        # Browsers do not let other websites send these two content types here, so
        # checking them stops a website you visit from changing LedgerMind's data.
        actions = {
            ("/upload", "text/csv"): self._review_upload,
            ("/demo", "application/json"): self._review_demo,
            ("/decision", "application/json"): self._save_decision,
        }
        action = actions.get((address.path, self.headers.get("Content-Type")))
        if action is None:
            self._send_json(404, {"error": "Not found"})
            return
        size = int(self.headers.get("Content-Length", 0))
        if size > LARGEST_UPLOAD:
            self.close_connection = True
            self._send_json(413, {"error": "The file is larger than 10 MB."})
            return
        content = self.rfile.read(size)
        try:
            answer = action(content, parse_qs(address.query))
        except (SourceError, LoadError, DecisionError) as problem:
            self._send_json(400, {"error": str(problem)})
        else:
            self._send_json(200, answer)

    def _review_upload(self, content, query):
        file_name = query.get("name", ["Uploaded CSV"])[0]
        return review_source(CsvSource(file_name, content), self.server.database_file)

    def _review_demo(self, content, query):
        return review_source(DemoSource(), self.server.database_file)

    def _save_decision(self, content, query):
        try:
            sent = json.loads(content)
            exception_id, decision, note = sent["id"], sent["decision"], sent["note"]
        except (ValueError, KeyError, TypeError):
            raise DecisionError("The decision was not in the expected format.") from None
        return save_decision(exception_id, decision, note, self.server.database_file)

    def _send_json(self, status, data):
        self._send(status, "application/json", json.dumps(data).encode("utf-8"))

    def _send(self, status, content_type, content):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format, *args):
        """Keep the Terminal window quiet."""


def make_server(port, database_file=DATABASE_FILE):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.database_file = database_file
    return server


def main():
    try:
        # Uploads are checked against the demo's vendors, POs and past invoices.
        load_source(DemoSource())
    except AlreadyLoaded:
        pass
    for port in PORTS_TO_TRY:
        try:
            server = make_server(port)
            break
        except OSError:
            continue  # another program is using this port
    else:
        raise SystemExit("LedgerMind could not start. Close other LedgerMind windows and try again.")

    address = f"http://127.0.0.1:{port}"
    print(f"LedgerMind is running at {address}")
    print("Leave this window open while you use it. Press Control+C to stop.")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLedgerMind stopped.")


if __name__ == "__main__":
    main()
