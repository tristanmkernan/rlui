# rlui

A terminal UI for visualizing and verifying rate limiting implementations. Fire requests at a target URL at a configured rate and watch pass/fail results in real time as a stacked bar chart.

## Screenshots

**Race condition** — the limiter allows bursts above the configured limit, causing erratic pass/fail patterns:

![Race condition in rate limiter](screenshots/throttle1.png)

**Strict enforcement** — the limiter holds passes to a consistent band and rejects the rest:

![Strict rate limiter](screenshots/throttle2.png)

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)

## Usage

```sh
uv run rlui --url <url> --limit <rate>
```

### Options

| Flag | Description | Default |
|------|-------------|---------|
| `--url` | Target URL | required |
| `--limit` | Request rate as `N/s` (e.g. `10/s`) | required |
| `--method` | HTTP method | `get` |
| `--headers` | Extra headers as `KEY=VALUE`, repeatable | none |
| `--status` | Expected HTTP status code for a passing request | `200` |
| `--workers` | Number of concurrent request workers | `8` |

### Examples

```sh
# Basic usage
uv run rlui --url https://example.com/api --limit 10/s

# With auth header and custom success status
uv run rlui --url https://example.com/api --limit 10/s \
    --headers "Authorization=Bearer yourtoken" \
    --status 200

# POST with multiple headers
uv run rlui --url https://example.com/api --limit 5/s \
    --method post \
    --headers "Authorization=Bearer yourtoken" \
    --headers "X-Custom-Header=value"
```

### Keybindings

| Key | Action |
|-----|--------|
| `p` | Pause |
| `r` | Resume |
| `q` | Quit |
