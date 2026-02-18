import asyncio
import time
from dataclasses import dataclass

import httpx
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Footer, Header, Static
from textual.worker import Worker, WorkerState


@dataclass
class Config:
    url: str
    method: str
    rps: float
    status: int
    headers: dict[str, str]
    workers: int


class RequestResult(Message):
    def __init__(self, timestamp: float, passed: bool, status_code: int, response_time: float) -> None:
        super().__init__()
        self.timestamp = timestamp
        self.passed = passed
        self.status_code = status_code
        self.response_time = response_time


class Chart(Widget):
    DEFAULT_CSS = """
    Chart {
        height: 1fr;
        background: $surface;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        self._buckets: dict[int, tuple[int, int]] = {}

    def on_mount(self) -> None:
        # Refresh every second so the time axis advances even without new data
        self.set_interval(1, self.refresh)

    def add_result(self, passed: bool, timestamp: float) -> None:
        second = int(timestamp)
        passes, fails = self._buckets.get(second, (0, 0))
        if passed:
            self._buckets[second] = (passes + 1, fails)
        else:
            self._buckets[second] = (passes, fails + 1)
        self.refresh()

    # Characters reserved for axes
    Y_AXIS_WIDTH = 5  # e.g. "  10│"
    X_AXIS_HEIGHT = 2  # separator line + time labels

    def render(self) -> Text:
        width = self.size.width
        height = self.size.height

        chart_w = width - self.Y_AXIS_WIDTH
        chart_h = height - self.X_AXIS_HEIGHT

        if chart_w <= 0 or chart_h <= 0:
            return Text()

        now = int(time.time())
        text = Text()

        # Y-axis tick interval: aim for ~5 ticks across the chart height
        tick = max(1, chart_h // 5)

        # --- Chart rows + Y-axis ---
        for row in range(chart_h):
            level = chart_h - 1 - row  # 0 = bottom, chart_h-1 = top

            if level % tick == 0:
                label = str(level).rjust(self.Y_AXIS_WIDTH - 1) + "│"
            else:
                label = " " * (self.Y_AXIS_WIDTH - 1) + "│"
            text.append(label, style="dim")

            for col in range(chart_w):
                second = now - (chart_w - 1 - col)
                passes, fails = self._buckets.get(second, (0, 0))
                if level < passes:
                    text.append("█", style="green")
                elif level < passes + fails:
                    text.append("█", style="red")
                else:
                    text.append(" ")
            text.append("\n")

        # --- X-axis separator ---
        text.append(
            " " * (self.Y_AXIS_WIDTH - 1) + "└" + "─" * chart_w + "\n", style="dim"
        )

        # --- X-axis time labels ---
        # Place an HH:MM:SS label every 10 columns, left-aligned at that column
        label_interval = 10
        x_line = [" "] * chart_w
        for col in range(0, chart_w, label_interval):
            second = now - (chart_w - 1 - col)
            label = time.strftime("%H:%M:%S", time.localtime(second))
            for i, ch in enumerate(label):
                if col + i < chart_w:
                    x_line[col + i] = ch
        text.append(" " * self.Y_AXIS_WIDTH + "".join(x_line), style="dim")

        return text


class StatusBar(Static):
    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        background: $panel;
        color: $text-muted;
        padding: 0 1;
        text-align: center;
    }
    """


class RluiApp(App):
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("p", "pause", "Pause"),
        Binding("r", "resume", "Resume"),
    ]

    num_active_workers: reactive[int] = reactive(0)

    def __init__(self, config: Config) -> None:
        super().__init__()
        self._config = config
        self.active_workers: list[Worker] = []
        self.paused = False
        self.total_pass = 0
        self.total_fail = 0
        self.peak_pass_rps = 0
        self._pass_by_second: dict[int, int] = {}
        self._start_time = time.time()
        self._total_response_time = 0.0
        self._total_requests = 0
        self.title = "Rate Limit Visualizer"
        self.sub_title = (
            f"{config.method.upper()} {config.url}  "
            f"limit: {config.rps}/s  "
            f"workers: {config.workers}  "
            f"expect: {config.status}"
        )

    def compose(self) -> ComposeResult:
        yield Header()
        yield Chart()
        yield StatusBar()
        yield Footer()

    def on_mount(self) -> None:
        self.start_workers()

    @work(exclusive=False, name="request-worker")
    async def _run_worker(self) -> None:
        interval = self._config.workers / self._config.rps
        async with httpx.AsyncClient() as client:
            while True:
                ts = time.time()
                try:
                    response = await client.request(
                        method=self._config.method.upper(),
                        url=self._config.url,
                        headers=self._config.headers,
                    )
                    elapsed = time.time() - ts
                    passed = response.status_code == self._config.status
                    self.post_message(RequestResult(ts, passed, response.status_code, elapsed))
                except Exception:
                    elapsed = time.time() - ts
                    self.post_message(RequestResult(ts, passed=False, status_code=0, response_time=elapsed))
                await asyncio.sleep(max(0.0, interval - elapsed))

    def on_request_result(self, event: RequestResult) -> None:
        self.query_one(Chart).add_result(event.passed, event.timestamp)
        self._total_response_time += event.response_time
        self._total_requests += 1
        if event.passed:
            self.total_pass += 1
            second = int(event.timestamp)
            self._pass_by_second[second] = self._pass_by_second.get(second, 0) + 1
            self.peak_pass_rps = max(self.peak_pass_rps, self._pass_by_second[second])
        else:
            self.total_fail += 1
        self._update_status_bar()

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name != "request-worker":
            return
        if event.state == WorkerState.RUNNING:
            self.num_active_workers += 1
        elif event.state in (
            WorkerState.CANCELLED,
            WorkerState.ERROR,
            WorkerState.SUCCESS,
        ):
            self.num_active_workers -= 1

    def watch_num_active_workers(self, count: int) -> None:
        self._update_status_bar()

    def _update_status_bar(self) -> None:
        elapsed = time.time() - self._start_time
        avg = self.total_pass / elapsed if elapsed > 0 else 0.0
        avg_rt = self._total_response_time / self._total_requests if self._total_requests > 0 else 0.0
        self.query_one(StatusBar).update(
            f"workers: {self.num_active_workers}/{self._config.workers}  "
            f"peak: {self.peak_pass_rps}/s  "
            f"avg: {avg:.1f}/s  "
            f"rt: {avg_rt * 1000:.0f}ms  "
            f"ok: {self.total_pass}  "
            f"fail: {self.total_fail}"
        )

    def action_pause(self) -> None:
        for worker in self.active_workers:
            worker.cancel()
        self.paused = True

    def action_resume(self) -> None:
        if self.paused:
            self.start_workers()
        self.paused = False

    def start_workers(self) -> None:
        for _ in range(self._config.workers):
            self.active_workers.append(self._run_worker())
