"""Start the India Data MCP server.

    python -m mcp_server              # stdio: for Claude Desktop, Cursor, VS Code (runs on your laptop)
    python -m mcp_server --http       # HTTP on its own, at http://HOST:PORT/mcp (plus /health and /stats)
    python -m mcp_server --check      # quick self-test: lists the tools and runs one of them

On Render you don't need --http: the AID website already serves the same server at /mcp.
HTTP settings: PORT (default 8001), HOST (default 127.0.0.1), AID_MCP_ALLOWED_HOSTS, AID_MCP_RATE_PER_MIN.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# Works from any folder (Claude Desktop starts it from its own folder): put the repo root on the path.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check() -> int:
    import anyio
    from mcp import Client

    from mcp_server.server import VERSION, mcp

    async def go():
        async with Client(mcp) as c:
            tools = (await c.list_tools()).tools
            r = await c.call_tool("compare_states", {"metric": "rice_production", "top": 3})
            return tools, r

    tools, r = anyio.run(go)
    print(f"India Data MCP server {VERSION}: {len(tools)} tools")
    for t in tools:
        ui = " [chart]" if (t.meta or {}).get("ui") else ""
        print(f"  - {t.name}{ui}")
    if r.is_error:
        print("compare_states FAILED:", r.content)
        return 1
    top = ", ".join(f"{x['state_name']} {x['value']:g}" for x in r.structured_content["rows"])
    print(f"Top rice states ({r.structured_content['rows'][0]['period']}): {top}  [{r.structured_content['unit']}]")
    print("All good.")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(description="India Data MCP server")
    p.add_argument("--http", action="store_true", help="serve over HTTP at /mcp instead of stdio")
    p.add_argument("--check", action="store_true", help="self-test and exit")
    a = p.parse_args()
    if a.check:
        raise SystemExit(check())
    if a.http:
        import uvicorn

        from mcp_server.web import build_app

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        uvicorn.run(build_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8001")))
    else:
        # stdio: stdout is the protocol channel, so logs go to stderr only.
        logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
        from mcp_server.server import mcp

        mcp.run("stdio")


if __name__ == "__main__":
    main()
