"""First look at a real desktop: permissions, capture, accessibility, input, then both planners."""

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(os.environ.get("E2E_OUT", "desktop-results"))


def title(text: str) -> None:
    print(f"\n===== {text}", flush=True)


def run(args: list[str], timeout: float = 240) -> None:
    print("$", " ".join(args[2:]), flush=True)
    started = time.monotonic()
    try:
        done = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        output, ending = done.stdout, f"exit {done.returncode}"
    except subprocess.TimeoutExpired as exc:
        output, ending = exc.stdout or b"", "TIMEOUT"
    print(output.decode("utf-8", "replace")[-6000:])
    print(f"{ending} after {time.monotonic() - started:.1f}s", flush=True)


def attempt(name: str, call: Callable[[], object]) -> None:
    try:
        print(f"{name}: {call()}", flush=True)
    except Exception:
        print(f"{name}: FAILED\n{traceback.format_exc()}", flush=True)


def screenshot(name: str) -> str:
    from localdive.perception.screen import MSSScreen

    MSSScreen().capture().image.save(OUT / f"{name}.png")
    return f"{name}.png"


def elements() -> str:
    from localdive.a11y import make_source
    from localdive.perception.screen import MSSScreen

    started = time.monotonic()
    found = make_source().elements(MSSScreen().capture())
    lines = [repr(element)[:220] for element in found[:40]]
    return f"{len(found)} in {time.monotonic() - started:.2f}s\n  " + "\n  ".join(lines)


def move_pointer() -> str:
    from localdive.actions.input import PynputActuator

    actuator = PynputActuator()
    actuator.move(300, 300)
    return str(actuator.backend.position())


def main() -> None:
    from platformdirs import user_data_dir

    from localdive.config import profile_config, save_config
    from localdive.perception.screen import MSSScreen, active_window

    OUT.mkdir(parents=True, exist_ok=True)
    save_config(profile_config(os.environ.get("E2E_PROFILE", "balanced")))
    actions = Path(user_data_dir("localdive")) / "actions.jsonl"
    state = Path(tempfile.gettempdir()) / "practice-state.json"
    localdive = [sys.executable, "-m", "localdive"]

    def lines() -> list[str]:
        return actions.read_text(encoding="utf-8").splitlines() if actions.exists() else []

    def practice_state() -> dict[str, object]:
        data = json.loads(state.read_text(encoding="utf-8"))
        return {key: data[key] for key in ("page", "dark", "compact", "events", "window")}

    title(f"platform {sys.platform} python {sys.version.split()[0]}")
    run([*localdive, "doctor"])
    app = subprocess.Popen(
        [sys.executable, str(HERE / "practice_app.py"), str(state), "--screen", "appearance"]
    )
    try:
        time.sleep(8)
        title("perception")
        attempt("active window", active_window)
        attempt("monitors", lambda: MSSScreen().backend.monitors)
        attempt("practice app", practice_state)
        attempt("screenshot", lambda: screenshot("start"))
        attempt("elements", elements)
        attempt("pointer", move_pointer)
        title("point")
        run([*localdive, "point", "Dark mode checkbox"])
        for planner in ("llm", "decision"):
            for goal in ("Turn on dark mode", "Click the Back button"):
                title(f"planner={planner} goal={goal}")
                before = len(lines())
                run([*localdive, "do", "--planner", planner, goal])
                print("\n".join(line[:600] for line in lines()[before:]))
                attempt("practice app", practice_state)
                name = f"{planner}-{goal.split()[0].lower()}"
                attempt("screenshot", lambda n=name: screenshot(n))
    finally:
        app.terminate()


if __name__ == "__main__":
    main()
