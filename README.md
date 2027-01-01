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

## Install with Docker
You need a recent linkding and an API token from linkding's settings. Add this to your MCP client's configuration; the client starts the container itself:

```json
{
  "mcpServers": {
    "linkding": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "-e", "LINKDING_URL", "-e", "LINKDING_TOKEN",
               "-v", "linkding-mcp:/data", "ghcr.io/mlnchlc/linkding-mcp:latest"],
      "env": {
        "LINKDING_URL": "https://linkding.example.com",
        "LINKDING_TOKEN": "your-api-token"
      }
    }
  }
}
```

The `linkding-mcp` volume keeps the change log, so `undo-change` still works after a restart. Inside the container, `localhost` is the container itself: use an address of linkding that other machines can reach too.

To build the image yourself: `docker build -t linkding-mcp .`

### Keep the token away from the agent (Linux)
Above, the API token is in the client's configuration, where an agent that can read your files may find it. With the token, it could delete bookmarks through linkding directly. To prevent that, run one server in the background and let clients connect to its socket.

Save this as `compose.yaml` in a new folder:

```yaml
services:
  linkding-mcp:
    image: ghcr.io/mlnchlc/linkding-mcp:latest
    command: socket
    env_file: .env
    user: "1000:1000"          # your own user and group, so that only you can open the socket
    volumes:
      - ./data:/data
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 128m
    restart: unless-stopped
```

Save this next to it as `.env`:

```sh
LINKDING_URL=https://linkding.example.com
LINKDING_TOKEN=your-api-token
```

Then start it from that folder:

```sh
chmod 600 .env
mkdir -m 700 data
docker compose up -d
```

If `id -u` and `id -g` don't show 1000, change `user` to your numbers. All of this only helps if the agent can neither read `.env` nor use Docker.

Clients then connect with `socat`, which links their input and output to the socket:

```json
{
  "mcpServers": {
    "linkding": {
      "command": "socat",
      "args": ["-t30", "STDIO", "UNIX-CONNECT:/path/to/linkding-mcp/data/mcp.sock"]
    }
  }
}
```

Whoever can open the socket can use every tool, so keep that folder private.

## Run without Docker
With Python 3.11 or newer, on Linux or macOS:

```sh
mkdir -p -m 700 ~/.local/state/linkding-mcp
export LINKDING_URL=https://linkding.example.com
export LINKDING_TOKEN=your-api-token
export MCP_SOCKET=~/.local/state/linkding-mcp/mcp.sock
python3 mcp.py            # on the socket; "python3 mcp.py stdio" for a client that starts it itself
```

| Setting | Meaning |
|---|---|
| `LINKDING_URL`, `LINKDING_TOKEN` | Your linkding and its API token. Required |
| `MCP_SOCKET` | Path of the socket. The change log, `changes.jsonl`, is kept in the same folder, in stdio mode too |

The server speaks MCP revision 2026-07-28 and the older revisions that start with `initialize`.

## Tests
```sh
python3 -m pytest tests
```

They run the real server against a small stand-in for linkding, never against your bookmarks.

## License
[MIT](LICENSE)
