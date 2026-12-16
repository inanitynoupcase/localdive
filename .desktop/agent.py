"""Runs on a real macOS or Windows test machine and works through the job queue, one job at a time."""

import http.client
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import mss
import mss.tools

HUB = urlsplit(os.environ["HUB_URL"])
KEY = os.environ["E2E_KEY"]
NAME = os.environ["DESK"]
IDLE_MINUTES = float(os.environ.get("IDLE_MINUTES", "60"))
WINDOWS = sys.platform == "win32"
BASH = r"C:\Program Files\Git\bin\bash.exe" if WINDOWS else "/bin/bash"
HERE = Path(__file__).resolve().parent
LANES = Path.home() / "lanes"
SECRET = {"E2E_KEY", "HUB_URL", "GITHUB_TOKEN", "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN"}
forwarder: subprocess.Popen | None = None
forward_url = ""


def call(method: str, path: str, body: object = None, *, timeout: float = 120) -> bytes:
    """Send one request to the queue and retry while the network is down."""
    for attempt in range(6):
        connection = http.client.HTTPSConnection(HUB.netloc, timeout=timeout)
        try:
            headers = {"X-E2E-Key": KEY}
            if isinstance(body, Path):
                headers["Content-Length"] = str(body.stat().st_size)
                with body.open("rb") as stream:
                    connection.request(method, path, body=stream, headers=headers)
                    response = connection.getresponse()
            else:
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                connection.request(method, path, body=data if body is not None else None, headers=headers)
                response = connection.getresponse()
            result = response.read()
            if response.status == 409:
                raise LookupError
            if response.status < 500 and response.status != 404:
                return result
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        time.sleep(2 * (attempt + 1))
    raise ConnectionError(path.split("/")[1])


def start_forwarder(url: str) -> None:
    """Make Ollama answer on 127.0.0.1:11434, as on a user's machine."""
    global forwarder, forward_url
    if not url or (url == forward_url and forwarder and forwarder.poll() is None):
        return
    if forwarder and forwarder.poll() is None:
        forwarder.kill()
        forwarder.wait()
    forwarder = subprocess.Popen(
        [sys.executable, str(HERE / "forward.py"), "11434"],
        env={**os.environ, "E2E_URL": url},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    forward_url = url
    for _ in range(40):
        connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=20)
        try:
            connection.request("GET", "/api/version")
            if connection.getresponse().status == 200:
                return
        except OSError:
            pass
        finally:
            connection.close()
        time.sleep(0.5)


def stop(process: subprocess.Popen) -> None:
    if WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def shell(job: dict, command: str, folder: Path) -> int:
    """Run a command in bash and stream what it prints."""
    venv = folder / ".venv" / ("Scripts" if WINDOWS else "bin")
    env = {key: value for key, value in os.environ.items() if key not in SECRET}
    env.pop("VIRTUAL_ENV", None)
    env.update(PATH=f"{venv}{os.pathsep}{env['PATH']}", PYTHONUTF8="1", PYTHONUNBUFFERED="1", LANE=job["lane"])
    process = subprocess.Popen(
        [BASH, "-c", command],
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=not WINDOWS,
    )
    chunks: list[bytes] = []
    lock = threading.Lock()

    def read() -> None:
        while data := os.read(process.stdout.fileno(), 65536):
            with lock:
                chunks.append(data)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    until = time.monotonic() + job["timeout"]
    note = ""
    while True:
        ended = process.poll() is not None
        if ended:
            # A program left open by the command keeps the pipe open, so do not wait for its end.
            reader.join(1.5)
        with lock:
            data, chunks[:] = b"".join(chunks), []
        answer = json.loads(call("POST", f"/jobs/{job['id']}/output", data))
        if ended:
            break
        if answer.get("cancel") or time.monotonic() > until:
            note = "cancelled" if answer.get("cancel") else f"stopped after {job['timeout']:.0f} seconds"
            stop(process)
            process.wait()
        else:
            time.sleep(0.4)
    if note:
        call("POST", f"/jobs/{job['id']}/output", f"\n[{note}]\n".encode())
        return 124
    return process.returncode


def push(job: dict) -> int:
    """Replace the lane's working copy, keep its virtual environment, and install it."""
    folder = LANES / job["lane"]
    folder.mkdir(parents=True, exist_ok=True)
    for entry in folder.iterdir():
        if entry.name == ".venv":
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
    archive = LANES / f"{job['id']}.tgz"
    archive.write_bytes(call("GET", f"/files/{job['data']}"))
    with tarfile.open(archive) as tar:
        tar.extractall(folder, filter="data")
    archive.unlink()
    install = "uv sync -q --all-extras --no-extra voxcpm --python 3.12 && python -c 'import localdive; print(\"localdive\", localdive.__version__, \"installed\")'"
    return shell(job, install, folder)


def place(job: dict) -> Path:
    path = Path(job["path"]).expanduser()
    return path if path.is_absolute() else LANES / job["lane"] / path


def work(job: dict) -> int:
    start_forwarder(job["model_url"])
    folder = LANES / job["lane"]
    if job["kind"] == "push":
        return push(job)
    if job["kind"] == "run":
        folder.mkdir(parents=True, exist_ok=True)
        return shell(job, job["command"], folder)
    if job["kind"] == "shot":
        target = HERE / "shot.png"
        with mss.mss() as screen:
            picture = screen.grab(screen.monitors[0])
            mss.tools.to_png(picture.rgb, picture.size, output=str(target))
        call("PUT", f"/files/{job['id']}", target)
        return 0
    if job["kind"] == "put":
        target = place(job)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(call("GET", f"/files/{job['data']}"))
        return 0
    if job["kind"] == "get":
        source = place(job)
        if source.is_dir():
            packed = HERE / "folder.tgz"
            with tarfile.open(packed, "w:gz") as tar:
                tar.add(source, arcname=source.name)
            call("POST", f"/jobs/{job['id']}/output", b"folder")
            source = packed
        if not source.is_file():
            call("POST", f"/jobs/{job['id']}/output", f"no such file: {source}\n".encode())
            return 1
        call("PUT", f"/files/{job['id']}", source)
        return 0
    raise ValueError(job["kind"])


def tidy() -> None:
    """Get the machine's own console out of the way and use a normal screen size."""
    if WINDOWS:
        script = "Set-DisplayResolution -Width 1920 -Height 1080 -Force; (New-Object -ComObject Shell.Application).MinimizeAll()"
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=120)


def hello() -> None:
    with mss.mss() as screen:
        size = screen.monitors[0]
    info = f"{platform.platform()} {platform.machine()} {size['width']}x{size['height']}"
    call("POST", f"/desks/{NAME}/hello", info)


def main() -> None:
    tidy()
    hello()
    print(f"{NAME} is up", flush=True)
    last = time.monotonic()
    while True:
        try:
            job = json.loads(call("GET", f"/desks/{NAME}/next"))
        except LookupError:
            hello()
            continue
        if not job["id"]:
            if time.monotonic() - last > IDLE_MINUTES * 60:
                print("idle, stopping", flush=True)
                return
            continue
        if job["kind"] == "stop":
            call("POST", f"/jobs/{job['id']}/done", {"code": 0})
            return
        print(f"{job['lane']}: {job['kind']}", flush=True)
        try:
            code = work(job)
        except Exception as exc:
            call("POST", f"/jobs/{job['id']}/output", f"{type(exc).__name__}: {exc}\n".encode())
            code = 1
        call("POST", f"/jobs/{job['id']}/done", {"code": code})
        last = time.monotonic()


main()
