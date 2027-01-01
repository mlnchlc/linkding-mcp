# linkding-mcp

An MCP server that lets AI agents search, add, tag and tidy up your [linkding](https://linkding.link) bookmarks, **without being able to delete them**. One Python file, no dependencies. Not affiliated with linkding.

## What agents can't do
- Delete anything.
- Change the title or URL of a saved bookmark. Adding a URL that is already saved changes nothing either.

These abilities are left out of the server, so no prompt can switch them on. Everything else is written to a change log first. `undo-change` takes back edits, tags and archiving; new bookmarks and bundles stay, since undoing those would be deleting.

Page titles and descriptions are written by strangers and may contain text aimed at your agent. The server tells agents to treat them as data, but that is advice, not a guarantee.

## Tools
| Tool | What it does |
|---|---|
| `search-bookmarks` | Search by words, tags, bundle or date, in the archive too |
| `get-bookmark`, `get-assets` | One bookmark with all details; the list of files saved with it |
| `check-url` | Is this URL saved already, and which tags would linkding add by itself? |
| `get-tags`, `get-bundles` | All tags with their counts; all bundles (saved searches) |
| `add-bookmark`, `update-bookmark` | Save a URL; change description, notes, unread or shared |
| `add-tags`, `set-tags` | Add tags to one bookmark; replace the tags of up to 50 |
| `merge-tags` | Rename a tag or merge it into another, everywhere |
| `archive-bookmarks`, `unarchive-bookmarks` | Move up to 50 bookmarks into or out of the archive |
| `create-bundle`, `update-bundle` | Create or change a bundle |
| `get-changes`, `undo-change` | See the latest changes and take one back |

Tools that change several things at once have `dry_run`.

## Run it
You need Python 3.11 or newer, a recent linkding, and an API token from linkding's settings.

```sh
mkdir -p -m 700 ~/.local/state/linkding-mcp
export LINKDING_URL=https://linkding.example.com
export LINKDING_TOKEN=your-api-token
export MCP_SOCKET=~/.local/state/linkding-mcp/mcp.sock
python3 mcp.py
```

The server listens on a Unix socket that only your user can open. Whoever can open it can use every tool, so keep that folder private. The change log, `changes.jsonl`, is written next to the socket.

It also runs well in a locked-down container: it only needs to reach linkding and write to the socket's folder.

## Connect a client
MCP clients start a program and talk to it over standard input and output. `socat` connects that to the socket:

```json
{
  "mcpServers": {
    "linkding": {
      "command": "socat",
      "args": ["-t30", "STDIO", "UNIX-CONNECT:/home/you/.local/state/linkding-mcp/mcp.sock"]
    }
  }
}
```

The server speaks MCP revision 2026-07-28 and the older revisions that start with `initialize`.

## Tests
```sh
python3 -m pytest tests
```

They run the real server against a small stand-in for linkding, never against your bookmarks.
