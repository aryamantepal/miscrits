"""Call one screenbridge tool through the MCP protocol and log the call.

This starts `python -m screenbridge serve` as a stdio subprocess, the way Claude Code
does, so a logged run exercises the real MCP path rather than the CLI.

    uv run python scripts/mcp_call.py list
    uv run python scripts/mcp_call.py --run runs/RUN --save before.png screenshot
    uv run python scripts/mcp_call.py --run runs/RUN click '{"x": 640, "y": 400}'
    uv run python scripts/mcp_call.py --run runs/RUN --then-screenshot 03.png --wait-ms 1500 \
        click '{"x": 640, "y": 400}'

With --run, each call is appended to RUN/calls.jsonl, and --save writes any returned
image to RUN/<name>. --then-screenshot takes a screenshot in the same MCP session after
the action (and --wait-ms), so every action is logged next to what it led to.
"""

import argparse
import asyncio
import base64
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from mcp import Client, StdioServerParameters


async def _call_and_log(
    client: Client, args: argparse.Namespace, tool: str, arguments: dict, save: str | None
) -> bool:
    sent_at = datetime.now(UTC).isoformat(timespec="milliseconds")
    result = await client.call_tool(tool, arguments)
    texts: list[str] = []
    saved: str | None = None
    for block in result.content:
        if block.type == "text":
            texts.append(block.text)
            print(block.text)
        elif block.type == "image":
            if save and args.run:
                path = args.run / save
                path.write_bytes(base64.b64decode(block.data))
                saved = str(path)
                print(f"image saved to {saved}")
            else:
                print(f"[image {block.mime_type}, {len(block.data)} base64 chars, not saved]")
    if args.run:
        entry = {
            "sent_at": sent_at,
            "tool": tool,
            "arguments": arguments,
            "is_error": bool(result.is_error),
            "text": texts,
            "image_saved": saved,
        }
        with (args.run / "calls.jsonl").open("a") as log:
            log.write(json.dumps(entry) + "\n")
    return not result.is_error


async def call(args: argparse.Namespace) -> int:
    server = StdioServerParameters(command=sys.executable, args=["-m", "screenbridge", "serve"])
    async with Client(server, read_timeout_seconds=45) as client:
        if args.tool == "list":
            for tool in (await client.list_tools()).tools:
                print(f"{tool.name}: {tool.description.splitlines()[0] if tool.description else ''}")
            return 0
        arguments = json.loads(args.arguments) if args.arguments else {}
        ok = await _call_and_log(client, args, args.tool, arguments, args.save)
        if ok and args.then_screenshot:
            await asyncio.sleep(args.wait_ms / 1000)
            ok = await _call_and_log(client, args, "screenshot", {}, args.then_screenshot)
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", type=Path, help="run folder to log into (created if missing)")
    parser.add_argument("--save", help="file name inside --run for a returned image")
    parser.add_argument("--then-screenshot", metavar="NAME", help="screenshot after the call")
    parser.add_argument("--wait-ms", type=int, default=1000, help="wait before that screenshot")
    parser.add_argument("tool", help="tool name, or 'list'")
    parser.add_argument("arguments", nargs="?", help="tool arguments as a JSON object")
    args = parser.parse_args()
    if args.run:
        args.run.mkdir(parents=True, exist_ok=True)
    return asyncio.run(call(args))


if __name__ == "__main__":
    raise SystemExit(main())
