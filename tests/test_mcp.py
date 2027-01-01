"""Runs the real mcp.py against the stand-in linkding, over a real Unix socket."""
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

import pytest

from fake_linkding import Fake

MCP = pathlib.Path(__file__).parent.parent / "mcp.py"


class Client:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(20)
        self.s.connect(path)
        self.f, self.n = self.s.makefile("rw", encoding="utf-8"), 0

    def request(self, method, **params):
        self.n += 1
        self.f.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.f.flush()
        return json.loads(self.f.readline())

    def call(self, tool, **args):
        r = self.request("tools/call", name=tool, arguments=args)["result"]
        text = r["content"][0]["text"]
        assert not r["isError"], text
        return json.loads(text)

    def refused(self, tool, **args):
        r = self.request("tools/call", name=tool, arguments=args)["result"]
        assert r["isError"], r
        return r["content"][0]["text"]


@pytest.fixture
def ld():
    fake = Fake()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def mcp(ld):
    with tempfile.TemporaryDirectory(dir="/tmp") as d:      # a socket path must be short
        path = f"{d}/mcp.sock"
        p = subprocess.Popen([sys.executable, str(MCP)], stderr=subprocess.DEVNULL,
                             env={**os.environ, "LINKDING_URL": ld.url, "LINKDING_TOKEN": "test", "MCP_SOCKET": path})
        for _ in range(100):
            if os.path.exists(path):
                break
            time.sleep(0.05)
        yield Client(path)
        p.terminate()
        p.wait()


def test_handshake_and_tools(mcp):
    assert mcp.request("initialize", protocolVersion="2025-06-18")["result"]["serverInfo"]["name"] == "linkding"
    names = {t["name"] for t in mcp.request("tools/list")["result"]["tools"]}
    assert {"search-bookmarks", "get-bookmark", "get-tags", "add-tags", "set-tags"} <= names     # scripts rely on these names
    assert not [n for n in names if "delete" in n or "remove" in n]
    assert "error" in mcp.request("no/such/method")


def test_title_and_url_are_fixed(ld, mcp):
    i = ld.add(url="https://a.example/x", title="Old")
    assert "unknown argument" in mcp.refused("update-bookmark", id=i, title="New")
    assert "unknown argument" in mcp.refused("update-bookmark", id=i, url="https://b.example")
    r = mcp.call("add-bookmark", url="https://A.example/x/", title="New", tags=["t"])
    assert r["added"] is False
    assert ld.bookmarks[i]["title"] == "Old" and ld.bookmarks[i]["tag_names"] == []


def test_add_bookmark(ld, mcp):
    r = mcp.call("add-bookmark", url="https://new.example", title="N", tags=["Two Words"], unread=True)
    b = ld.bookmarks[r["bookmark"]["id"]]
    assert (b["title"], b["tag_names"], b["unread"]) == ("N", ["two-words"], True)
    assert "can't be undone" in mcp.refused("undo-change", change=1)
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "http://a b", ""):
        mcp.refused("add-bookmark", url=bad)


def test_update_bookmark_and_undo(ld, mcp):
    i = ld.add(url="https://a.example", description="old", notes="n")
    n = mcp.call("update-bookmark", id=i, description="new", unread=True)["change"]
    assert (ld.bookmarks[i]["description"], ld.bookmarks[i]["notes"], ld.bookmarks[i]["unread"]) == ("new", "n", True)
    assert mcp.call("undo-change", change=n)["restored"] == 1
    assert (ld.bookmarks[i]["description"], ld.bookmarks[i]["unread"]) == ("old", False)


def test_set_tags(ld, mcp):
    a, b = ld.add(url="https://a.example", tag_names=["x"]), ld.add(url="https://b.example")
    items = [{"id": a, "tags": ["news", "c#", "日本語"]}, {"id": b, "tags": ["y"]}]
    assert mcp.call("set-tags", items=items, dry_run=True)["dry_run"] is True
    assert ld.bookmarks[a]["tag_names"] == ["x"]
    n = mcp.call("set-tags", items=items)["change"]
    assert ld.bookmarks[a]["tag_names"] == ["news", "c#", "日本語"]
    mcp.call("add-tags", id=b, tags=["z"])
    r = mcp.call("undo-change", change=n)
    assert r["restored"] == 1 and r["skipped"][0]["id"] == b         # b changed again, so it stays
    assert ld.bookmarks[a]["tag_names"] == ["x"] and ld.bookmarks[b]["tag_names"] == ["y", "z"]
    mcp.call("set-tags", items=[{"id": a, "tags": []}])
    assert ld.bookmarks[a]["tag_names"] == []


def test_a_bad_item_changes_nothing(ld, mcp):
    a = ld.add(url="https://a.example", tag_names=["x"])
    for bad in ({"id": 99, "tags": ["y"]}, {"id": a, "tags": ["y"]}, {"id": 99, "tags": ["a,b"]}):
        mcp.refused("set-tags", items=[{"id": a, "tags": ["y"]}, bad])
    mcp.refused("archive-bookmarks", ids=[a, 99])
    assert ld.bookmarks[a]["tag_names"] == ["x"] and not ld.bookmarks[a]["is_archived"]
    assert mcp.call("get-changes") == []


def test_archive_both_ways(ld, mcp):
    a, b = ld.add(url="https://a.example"), ld.add(url="https://b.example", is_archived=True)
    n = mcp.call("archive-bookmarks", ids=[a, b])["change"]
    assert mcp.call("search-bookmarks", archived=True)["total"] == 2
    mcp.call("undo-change", change=n)
    assert (ld.bookmarks[a]["is_archived"], ld.bookmarks[b]["is_archived"]) == (False, True)
    mcp.call("unarchive-bookmarks", ids=[b])
    assert ld.bookmarks[b]["is_archived"] is False


def test_bundles(ld, mcp):
    i = mcp.call("create-bundle", name="One", any_tags=["linux"])["id"]
    assert "exists" in mcp.refused("create-bundle", name="one")
    n = mcp.call("update-bundle", id=i, name="Uno", any_tags=["linux", "cli"])["change"]
    assert mcp.call("get-bundles")[0]["any_tags"] == "linux cli"
    mcp.call("undo-change", change=n)
    assert ld.bundles[i]["name"] == "One"


def test_search_pages_are_whole(ld, mcp):
    for i in range(130):
        ld.add(url=f"https://e.example/{i}/" + "p" * 80, title="T " * 40, description="d" * 900, tag_names=["big"])
    for compact in (True, False):
        seen, offset = [], 0
        while offset is not None:
            r = mcp.call("search-bookmarks", compact=compact, offset=offset, limit=100)
            seen += [b["id"] for b in r["bookmarks"]]
            offset = r["next_offset"]
        assert len(seen) == len(set(seen)) == 130
    assert mcp.call("get-tags") == {"big": 130}


def test_search_filters(ld, mcp):
    a = ld.add(url="https://a.example", tag_names=["linux"], date_added="2026-12-01T00:00:00Z")
    b = ld.add(url="https://b.example", date_added="2026-12-30T12:00:00Z", date_modified="2027-01-02T00:00:00Z")
    bundle = mcp.call("create-bundle", name="L", any_tags=["linux"])["id"]

    def ids(**args):
        return [x["id"] for x in mcp.call("search-bookmarks", **args)["bookmarks"]]
    assert ids() == [a, b]
    assert ids(bundle=bundle) == [a]
    assert ids(added_since="2026-12-30") == ids(added_since="2026-12-30T13:00:00+01:00") == ids(modified_since="2027-01-02") == [b]
    assert ids(added_since="2026-12-30T12:00:01Z") == []
    assert "bundle 99: not found" in mcp.refused("search-bookmarks", bundle=99)
    for bad in ("yesterday", "", 5, "2026-13-01"):
        assert "added_since" in mcp.refused("search-bookmarks", added_since=bad)


def test_check_url(ld, mcp):
    i, ld.auto_tags = ld.add(url="https://a.example/x", title="Old"), ["auto"]
    before = json.dumps(ld.bookmarks)
    r = mcp.call("check-url", url="https://A.example/x/")
    assert (r["saved"], r["bookmark"]["id"]) == (True, i)
    assert mcp.call("check-url", url="https://b.example") == {"saved": False, "bookmark": None, "auto_tags": ["auto"]}
    mcp.refused("check-url", url="file:///etc/passwd")
    mcp.refused("check-url")
    assert json.dumps(ld.bookmarks) == before and mcp.call("get-changes") == []


def test_get_assets(ld, mcp):
    i = ld.add(url="https://a.example")
    assert mcp.call("get-assets", id=i) == []
    row = {"id": 7, "asset_type": "snapshot", "display_name": "Page", "content_type": "text/html", "status": "complete",
           "date_created": "2027-01-01T00:00:00Z"}
    ld.assets[i] = [{**row, "bookmark": i}]
    assert mcp.call("get-assets", id=i) == [row]
    assert "not found" in mcp.refused("get-assets", id=99)


def test_merge_tags(ld, mcp):
    many = [ld.add(url=f"https://e.example/{i}", tag_names=["a", "JS", "b"]) for i in range(55)]
    both = ld.add(url="https://both.example", tag_names=["js", "JavaScript"])
    kept = ld.add(url="https://kept.example", tag_names=["json"], is_archived=True)
    hidden = ld.add(url="https://hidden.example", tag_names=["js"], is_archived=True)
    bundle = mcp.call("create-bundle", name="B", any_tags=["js", "css"], all_tags=["json"])["id"]
    for bad in ({"old": "js", "new": "#JS"}, {"old": "js"}, {"old": "js", "new": "a,b"}, {"old": "", "new": "x"}):
        mcp.refused("merge-tags", **bad)

    r = mcp.call("merge-tags", old="js", new="javascript", dry_run=True)
    assert (r["bookmarks"], r["bundles"], len(r["first_call_would_change"])) == (57, 1, 50)
    assert ld.bookmarks[many[0]]["tag_names"] == ["a", "JS", "b"]

    runs = [mcp.call("merge-tags", old="js", new="javascript") for _ in range(4)]
    assert [(r["changed"], r["remaining"]) for r in runs] == [(50, 8), (7, 1), (1, 0), (0, 0)]
    assert [r.get("kind") for r in runs] == ["bookmarks", "bookmarks", "bundles", None]
    assert all(ld.bookmarks[i]["tag_names"] == ["a", "javascript", "b"] for i in many)
    assert ld.bookmarks[both]["tag_names"] == ["javascript"] and ld.bookmarks[hidden]["tag_names"] == ["javascript"]
    assert ld.bookmarks[kept]["tag_names"] == ["json"]
    assert (ld.bundles[bundle]["any_tags"], ld.bundles[bundle]["all_tags"]) == ("javascript css", "json")

    assert [mcp.call("undo-change", change=r["change"])["restored"] for r in runs[:3]] == [50, 7, 1]
    assert ld.bookmarks[many[0]]["tag_names"] == ["a", "JS", "b"] and ld.bookmarks[both]["tag_names"] == ["js", "JavaScript"]
    assert ld.bundles[bundle]["any_tags"] == "js css"


VERSION, CAN = "io.modelcontextprotocol/protocolVersion", "io.modelcontextprotocol/clientCapabilities"
NEW = {VERSION: "2026-07-28", CAN: {}}


def test_new_style(ld, mcp):
    i = ld.add(url="https://a.example")
    found = mcp.request("server/discover", _meta=NEW)["result"]
    assert found["supportedVersions"] == ["2026-07-28"] and found["capabilities"] == {"tools": {}}
    listed = mcp.request("tools/list", _meta=NEW)["result"]
    called = mcp.request("tools/call", _meta=NEW, name="get-bookmark", arguments={"id": i})["result"]
    assert json.loads(called["content"][0]["text"])["id"] == i and "ttlMs" not in called
    for r in (found, listed, called):
        assert r["resultType"] == "complete" and r["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "linkding"
    for r in (found, listed):
        assert r["ttlMs"] > 0 and r["cacheScope"] == "public"
    refused = mcp.request("tools/call", _meta=NEW, name="get-bookmark", arguments={"id": 99})["result"]
    assert refused["isError"] and refused["resultType"] == "complete"


def test_new_style_errors(mcp):
    def error(method, meta, **params):
        return mcp.request(method, _meta=meta, **params)["error"]
    for meta in ({}, None, [], {VERSION: "2026-07-28"}, {CAN: {}}, {VERSION: 1, CAN: {}}, {VERSION: "2026-07-28", CAN: []}):
        assert error("server/discover", meta)["code"] == -32602
    for meta in ({VERSION: "2026-07-28"}, {CAN: {}}):
        assert error("tools/list", meta)["code"] == -32602
    e = error("tools/list", {VERSION: "1900-01-01", CAN: {}})
    assert e["code"] == -32022 and e["data"] == {"supported": ["2026-07-28"], "requested": "1900-01-01"}
    assert error("tools/call", NEW, name="nope")["code"] == error("tools/call", NEW, name=["x"])["code"] == -32602
    for method in ("ping", "subscriptions/listen", "no/such/method"):
        assert error(method, NEW)["code"] == -32601


def test_old_style_is_unchanged(mcp):
    """Simple scripts send tools/call at once, without initialize and without _meta."""
    assert set(mcp.request("tools/call", name="get-changes", arguments={})["result"]) == {"content", "isError"}
    assert set(mcp.request("tools/list", _meta={"progressToken": 1})["result"]) == {"tools"}
    assert mcp.request("ping")["result"] == {}
    assert "no such tool" in mcp.refused("nope")
    for want, got in (("2024-11-05", "2024-11-05"), ("2025-11-25", "2025-11-25"), ("2026-07-28", "2025-11-25"), (["x"], "2025-11-25")):
        assert mcp.request("initialize", protocolVersion=want)["result"]["protocolVersion"] == got


def test_stdio_servers_share_one_change_log(ld, tmp_path):
    """Two servers at once, as with two clients: every change gets its own number, and stdout holds only answers."""
    ids = [ld.add(url=f"https://e.example/{i}") for i in range(20)]
    env = {**os.environ, "LINKDING_URL": ld.url, "LINKDING_TOKEN": "test", "MCP_SOCKET": str(tmp_path / "mcp.sock")}
    servers = []
    for half in (ids[:10], ids[10:]):
        p = subprocess.Popen([sys.executable, str(MCP), "stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        for i in half:
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                      "params": {"name": "add-tags", "arguments": {"id": i, "tags": ["t"]}}}).encode() + b"\n")
        p.stdin.flush()
        servers.append((p, half))
    for p, half in servers:
        out, _ = p.communicate(timeout=30)
        assert [json.loads(line)["id"] for line in out.splitlines()] == half and p.returncode == 0
    changes = [json.loads(line)["change"] for line in (tmp_path / "changes.jsonl").read_text().splitlines()]
    assert changes == list(range(1, 21))


def test_start_needs_settings(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("LINKDING_")}
    r = subprocess.run([sys.executable, str(MCP), "stdio"], env={**env, "MCP_SOCKET": str(tmp_path / "s")}, capture_output=True, text=True, timeout=20)
    assert r.returncode == 1 and r.stderr.strip() == "set LINKDING_URL and LINKDING_TOKEN"
