"""Screen capture and mouse/keyboard input for one macOS window, over MCP or a CLI."""


def main() -> None:
    from .cli import main as cli_main

    raise SystemExit(cli_main())
