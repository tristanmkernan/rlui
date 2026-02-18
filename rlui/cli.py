import re
from typing import Annotated

import typer

from rlui.tui import Config, RluiApp

app = typer.Typer()


def parse_limit(limit: str) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)/s", limit)
    if not match:
        raise typer.BadParameter("must be in the format '10/s' (requests per second)")
    return float(match.group(1))


def parse_headers(raw: list[str]) -> dict[str, str]:
    headers = {}
    for h in raw:
        if "=" not in h:
            typer.echo(f"Invalid header '{h}': expected KEY=VALUE", err=True)
            raise typer.Exit(1)
        key, _, value = h.partition("=")
        headers[key] = value
    return headers


@app.command()
def main(
    url: Annotated[str, typer.Option("--url", help="Target URL to send requests to")],
    limit: Annotated[
        str, typer.Option("--limit", help="Rate limit as req/s, e.g. '10/s'")
    ],
    method: Annotated[str, typer.Option("--method", help="HTTP method")] = "get",
    headers: Annotated[
        list[str], typer.Option("--headers", help="Extra headers as KEY=VALUE")
    ] = [],
    status: Annotated[
        int,
        typer.Option(
            "--status", help="Expected HTTP status code for a passing request"
        ),
    ] = 200,
    workers: Annotated[
        int, typer.Option("--workers", help="Number of concurrent request workers")
    ] = 8,
):
    rps = parse_limit(limit)
    parsed_headers = parse_headers(headers)

    config = Config(
        url=url,
        method=method,
        rps=rps,
        status=status,
        headers=parsed_headers,
        workers=workers,
    )
    RluiApp(config).run()
