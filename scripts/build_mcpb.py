"""Build dist/india-data.mcpb: a one-click install of the India Data MCP server for Claude Desktop.

    python -m etl.build              # first, so data/aid.duckdb exists
    python scripts/build_mcpb.py     # -> dist/india-data.mcpb

An .mcpb file is a zip with a manifest.json. People double-click it (or drag it into Claude Desktop >
Settings > Extensions) and click Install: no JSON config, no paths. It uses Claude Desktop's "uv" runtime,
which installs Python and the two packages it needs (mcp, duckdb) by itself.

The bundle holds only what the server needs: mcp_server/, a few app/ and etl/ modules, the knowledge
base and the built database (about 3 MB). Nothing in it can write to the database.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DIST = ROOT / "dist"
REPO = "https://github.com/elijaharasavilli/Ask-Indias-Data"
FILES = ["app/__init__.py", "app/db.py", "app/catalog.py", "app/knowledge.py", "app/clientip.py", "app/usage.py",
         "etl/__init__.py", "etl/states.py", "LICENSE"]  # LICENSE is added once the repo has one
DIRS = ["mcp_server", "knowledge"]

PYPROJECT = """[project]
name = "india-data-mcp"
version = "{version}"
description = "Official Indian government statistics as safe, read-only MCP tools"
requires-python = ">=3.11"
dependencies = ["mcp>=2.3,<3", "duckdb>=2.0.1"]
"""


def manifest(version: str, tools: list[dict], prompts: list[dict]) -> dict:
    return {
        "manifest_version": "0.4",
        "name": "india-data",
        "display_name": "India Data (AID)",
        "version": version,
        "description": "Official Indian government statistics (RBI, UDISE+, NFHS-5, Census 2011, NCRB, IMD) "
                       "with sources, trends, fact-checks and interactive charts.",
        "long_description": (
            "Ask Claude about Indian states and get real government numbers instead of guesses. "
            "Compare states (rice, rainfall, schools, teachers, hospital beds per lakh, vaccination, literacy...), "
            "see how a number changed over the years, fact-check a WhatsApp forward, or run your own safe SQL. "
            "Every answer carries its unit, period and source. Read-only: nothing can be changed. "
            "State names work in English, Hindi, Telugu and Tamil."),
        "author": {"name": "Elijah Arasavilli", "url": "https://github.com/elijaharasavilli"},
        "repository": {"type": "git", "url": REPO},
        "homepage": REPO,
        "documentation": f"{REPO}/blob/main/docs/MCP.md",
        "support": f"{REPO}/issues",
        "icon": "icon.png",
        "server": {
            "type": "uv",
            "entry_point": "mcp_server/__main__.py",
            "mcp_config": {"command": "uv", "args": ["run", "--directory", "${__dirname}", "mcp_server/__main__.py"],
                           "env": {"AID_DB": "${__dirname}/data/aid.duckdb"}},
        },
        "tools": tools,
        "prompts": prompts,
        "keywords": ["india", "statistics", "government data", "census", "education", "health", "agriculture",
                     "fact-check", "charts"],
        "compatibility": {"platforms": ["darwin", "win32", "linux"], "runtimes": {"python": ">=3.11"}},
    }


def build() -> Path:
    import anyio
    from mcp import Client

    from mcp_server.server import VERSION, mcp

    db = ROOT / "data" / "aid.duckdb"
    if not db.exists():
        raise SystemExit("data/aid.duckdb not found. Run: python -m etl.build")

    async def listing():
        async with Client(mcp) as c:
            return (await c.list_tools()).tools, (await c.list_prompts()).prompts

    tools, prompts = anyio.run(listing)
    first_line = lambda s: (s or "").strip().split("\n")[0].strip()  # noqa: E731
    man = manifest(VERSION, [{"name": t.name, "description": first_line(t.description)} for t in tools],
                   [{"name": p.name, "description": first_line(p.description),
                     "arguments": [a.name for a in (p.arguments or [])],
                     "text": f"Use the india-data tools for the {p.name.replace('_', ' ')} task."} for p in prompts])
    DIST.mkdir(exist_ok=True)
    icon = ROOT / "mcp_server" / "ui" / "icon.png"
    out = DIST / "india-data.mcpb"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(man, indent=2, ensure_ascii=False))
        z.writestr("pyproject.toml", PYPROJECT.format(version=VERSION))
        z.write(icon, "icon.png")
        z.write(db, "data/aid.duckdb")
        for f in FILES:
            if (ROOT / f).exists():
                z.write(ROOT / f, f)
        for d in DIRS:
            for p in sorted((ROOT / d).rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                    z.write(p, p.relative_to(ROOT).as_posix())
    print(f"Built {out} ({out.stat().st_size / 1e6:.1f} MB): {len(tools)} tools, {len(prompts)} prompts")
    return out


if __name__ == "__main__":
    build()
