"""A tiny in-memory stand-in for linkding's REST API: only what mcp.py uses. It never opens a URL.

Like the real one, POST /api/bookmarks/ with a URL that is already saved OVERWRITES that bookmark's title.
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BOOKMARK = {"url": "", "title": "", "description": "", "notes": "", "tag_names": [], "unread": False, "shared": False,
            "is_archived": False, "date_added": "2027-01-01T00:00:00Z", "date_modified": "2027-01-01T00:00:00Z"}
BUNDLE = {"name": "", "search": "", "any_tags": "", "all_tags": "", "excluded_tags": ""}


def norm(url):
    return url.rstrip("/").lower()


class Fake:
    def __init__(self):
        self.bookmarks, self.bundles, self.tags, self.assets, self.auto_tags = {}, {}, set(), {}, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def handle_any(self):
                u = urlparse(self.path)
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                code, out = fake.answer(self.command, u.path.removeprefix("/api/"), {k: v[0] for k, v in parse_qs(u.query).items()}, body)
                self.send_response(code)
                self.end_headers()
                if code != 204:
                    self.wfile.write(json.dumps(out).encode())

            do_GET = do_POST = do_PATCH = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, **fields):
        bid = len(self.bookmarks) + 1
        self.bookmarks[bid] = {**BOOKMARK, "id": bid, **fields}
        self.tags |= set(self.bookmarks[bid]["tag_names"])
        return bid

    def answer(self, method, path, q, body):
        if path == "bookmarks/check/":
            return 200, {"bookmark": self.find(q["url"]), "metadata": {}, "auto_tags": self.auto_tags}
        m = re.fullmatch(r"(bookmarks|bundles)/(\d+)/(archive/|unarchive/)?", path)
        if m:
            item = getattr(self, m[1]).get(int(m[2]))
            if not item:
                return 404, {}
            if m[3]:
                item["is_archived"] = m[3] == "archive/"
                return 204, None
            if method == "PATCH":
                item.update(body)
                self.tags |= set(item.get("tag_names", []))
            return 200, item
        if method == "POST" and path == "bookmarks/":
            old = self.find(body["url"])
            if old:
                old.update(body)
                return 201, old
            return 201, self.bookmarks[self.add(**body)]
        if method == "POST" and path == "bundles/":
            bid = len(self.bundles) + 1
            self.bundles[bid] = {**BUNDLE, "id": bid, **body}
            return 201, self.bundles[bid]
        m = re.fullmatch(r"bookmarks/(\d+)/assets/", path)
        if m and int(m[1]) not in self.bookmarks:
            return 404, {}
        if m:
            rows = self.assets.get(int(m[1]), [])
        elif path == "tags/":
            rows = [{"id": i, "name": t} for i, t in enumerate(sorted(self.tags), 1)]
        elif path == "bundles/":
            rows = list(self.bundles.values())
        elif path in ("bookmarks/", "bookmarks/archived/"):
            rows = [b for b in self.bookmarks.values() if b["is_archived"] == (path != "bookmarks/") and self.matches(b, q.get("q", ""))
                    and b["date_added"] >= q.get("added_since", "") and b["date_modified"] >= q.get("modified_since", "")
                    and self.in_bundle(b, self.bundles.get(int(q.get("bundle", 0))))]
        else:
            return 404, {}
        start, n = int(q.get("offset", 0)), int(q.get("limit", 100))
        return 200, {"count": len(rows), "next": "more" if start + n < len(rows) else None, "results": rows[start:start + n]}

    def find(self, url):
        return next((b for b in self.bookmarks.values() if norm(b["url"]) == norm(url)), None)

    def in_bundle(self, b, bundle):
        """No such bundle: no filter, so the tests notice if mcp.py doesn't look for it first."""
        if not bundle:
            return True
        have, lists = set(b["tag_names"]), {k: set(bundle[k].split()) for k in ("any_tags", "all_tags", "excluded_tags")}
        return (self.matches(b, bundle["search"]) and (not lists["any_tags"] or bool(have & lists["any_tags"]))
                and lists["all_tags"] <= have and not have & lists["excluded_tags"])

    @staticmethod
    def matches(b, query):
        """Only !untagged, !unread, #tag and words, all of which must match (the real search also knows and/or/not)."""
        for w in query.lower().split():
            if w == "!untagged":
                ok = not b["tag_names"]
            elif w == "!unread":
                ok = b["unread"]
            elif w.startswith("#"):
                ok = w[1:] in [t.lower() for t in b["tag_names"]]
            else:
                ok = w in (b["title"] + b["url"] + b["description"] + b["notes"]).lower()
            if not ok:
                return False
        return True
