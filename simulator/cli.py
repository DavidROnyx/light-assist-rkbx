"""Command-line entry point for Light Assist RKBX."""

from __future__ import annotations

from pathlib import Path

import typer
import uvicorn

from simulator.backend.app import create_app

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Light Assist RKBX command-line interface."""


@app.command()
def run(
    scenes: Path = typer.Argument(
        Path("data"), help="Directory containing lighting scene folders."
    ),
    host: str = typer.Option("127.0.0.1", help="HTTP listening address."),
    port: int = typer.Option(8000, min=1, max=65535, help="HTTP listening port."),
    open_browser: bool = typer.Option(True, "--open/--no-open"),
) -> None:
    """Start the local simulator server."""

    if open_browser:
        import threading
        import webbrowser

        threading.Timer(0.8, webbrowser.open, args=(f"http://{host}:{port}",)).start()
    uvicorn.run(create_app(scene_root=scenes), host=host, port=port)


if __name__ == "__main__":
    app()

