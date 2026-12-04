"""DistroBridge command-line interface."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from distrobridge import __version__
from distrobridge.detection import detect_file
from distrobridge.diagnostics import run_checks
from distrobridge.system import host_info

app = typer.Typer(
    name="distrobridge",
    help="Inspect Linux application packages and prepare cross-distro compatibility.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


@app.callback()
def main() -> None:
    """DistroBridge CLI."""


@app.command()
def version() -> None:
    """Print the installed DistroBridge version."""
    console.print(f"DistroBridge {__version__}")


@app.command()
def info() -> None:
    """Display host distribution and runtime information."""
    table = Table(title="Host information")
    table.add_column("Property", style="cyan")
    table.add_column("Value")
    for key, value in host_info().items():
        table.add_row(key.replace("_", " ").title(), value)
    console.print(table)


@app.command()
def detect(path: Path = typer.Argument(..., exists=True, readable=True, help="Application file to inspect")) -> None:
    """Identify an application file without executing it."""
    try:
        result = detect_file(path)
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    table = Table(title=f"Detection: {path.name}")
    table.add_column("Field", style="cyan")
    table.add_column("Result")
    table.add_row("Format", result.format)
    table.add_row("Confidence", result.confidence)
    table.add_row("Details", result.details)
    console.print(table)


@app.command()
def doctor() -> None:
    """Check available package managers and compatibility tools."""
    table = Table(title="DistroBridge host diagnostics")
    table.add_column("Component", style="cyan")
    table.add_column("Status")
    table.add_column("Details")
    failures = 0
    for check in run_checks():
        status = "[green]available[/green]" if check.available else "[yellow]missing[/yellow]"
        table.add_row(check.name, status, check.detail)
        failures += not check.available
    console.print(table)
    console.print(
        "\n[dim]Read-only checks only. DistroBridge has not installed or changed anything.[/dim]"
    )
    if failures:
        console.print(f"[yellow]{failures} optional or required component(s) not detected.[/yellow]")


if __name__ == "__main__":
    app()
