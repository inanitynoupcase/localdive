"""The shortcuts of the system that runs the tests, with real key events."""

from __future__ import annotations

import contextlib
import os
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from localdive import hotkeys
from localdive.hotkeys import GlobalHotkeys

pytestmark = pytest.mark.skipif(
    os.environ.get("LOCALDIVE_DESKTOP") != "1", reason="presses keys on this desktop"
)


class XTestKeyboard:
    """Real key presses on X11. pynput sends letters to the window in front only."""

    _names = {"ctrl": "Control_L", "alt": "Alt_L", "shift": "Shift_L"}
    _names |= {"enter": "Return", "esc": "Escape"}

    def __init__(self) -> None:
        from Xlib.display import Display

        self._display = Display()

    def _send(self, kind: int, key: str) -> None:
        from Xlib import XK
        from Xlib.ext import xtest

        symbol = XK.string_to_keysym(self._names.get(key, key))
        xtest.fake_input(self._display, kind, self._display.keysym_to_keycode(symbol))
        self._display.sync()

    def key_down(self, key: str) -> None:
        self._send(2, key)

    def key_up(self, key: str) -> None:
        self._send(3, key)


class User:
    """Presses keys like a person, one after the other, while the overlay keeps running."""

    def __init__(self, application: object) -> None:
        from localdive.actions.input import PynputActuator

        self._application = application
        self._keyboard = XTestKeyboard() if sys.platform == "linux" else PynputActuator().backend
        self.events: queue.SimpleQueue[str] = queue.SimpleQueue()

    def hears(self, event: str) -> Callable[[], None]:
        return lambda: self.events.put(event)

    def press(self, shortcut: str, seconds: float = 0.08, times: int = 1) -> list[str]:
        """Returns what localdive got until one second after the last release."""

        def press() -> None:
            keys = shortcut.split("+")
            for _ in range(times):
                for key in keys:
                    self._keyboard.key_down(key)
                    time.sleep(0.02)
                time.sleep(seconds)
                self.events.put("released")
                for key in reversed(keys):
                    self._keyboard.key_up(key)
                    time.sleep(0.02)
                time.sleep(0.1)

        user = threading.Thread(target=press)
        user.start()
        got: list[str] = []
        end = float("inf")
        while time.monotonic() < end:
            if end == float("inf") and not user.is_alive():
                end = time.monotonic() + 1
            self._application.processEvents()  # type: ignore[attr-defined]
            with contextlib.suppress(queue.Empty):
                got.append(self.events.get(timeout=0.01))
        user.join()
        return got

    def until(self, condition: Callable[[], bool], seconds: float = 3.0) -> bool:
        """Lets the overlay run until the condition holds."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self._application.processEvents()  # type: ignore[attr-defined]
            if condition():
                return True
            time.sleep(0.01)
        return condition()


class IdleBackend:
    """The agent without a model: every request is answered with the same words."""

    def preload(self, on_model: Callable[[dict[str, object]], None]) -> None:
        pass

    def route(self, text: str, turns: Sequence[dict[str, str]]) -> str:
        return "answer"

    def run(self, text: str, *rest: object) -> dict[str, Any]:
        return {"ok": True, "summary": "Done", "code": "done"}

    def answer(self, text: str, *rest: object) -> Iterator[str]:
        return iter(("Nothing to do.",))

    def cancel(self) -> None:
        pass


class SilentVoice:
    """Voice that needs no model and hears nothing."""

    def missing(self, parts: Sequence[str]) -> list[object]:
        return []

    def require(self, parts: Sequence[str]) -> None:
        pass

    def download(self, parts: Sequence[str], on_model: object) -> None:
        pass

    def listener(self, on_event: object, on_model: object, hands_free: bool) -> Any:
        return SimpleNamespace(hold=lambda down: None, mute=lambda muted: None, close=lambda: None)

    def speaker(self, on_model: object) -> Any:
        return SimpleNamespace(speak=lambda sentences: None, stop=lambda: None)


@pytest.fixture
def user(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[User]:
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(hotkeys, "user_data_dir", lambda name: str(tmp_path / name))
    yield User(QApplication.instance() or QApplication([]))


def test_the_default_shortcuts_work_also_for_a_second_program(user: User) -> None:
    """The second one finds them taken, moves to the next free ones and says so."""

    def shortcuts(name: str) -> GlobalHotkeys:
        return GlobalHotkeys(
            on_ptt_press=user.hears(f"{name} talk"),
            on_ptt_release=user.hears(f"{name} silent"),
            on_textbox=user.hears(f"{name} bar"),
        )

    first, second = shortcuts("first"), shortcuts("second")
    first.start()
    news = second.start()
    print("first", first.active, "second", second.active)
    assert set(first.active) == set(second.active) == {"push_to_talk", "text_box"}
    assert len({*first.active.values(), *second.active.values()}) == 4
    assert [problem.code for problem in news] == ["hotkey_replaced"] * 2
    for name, keys in (("first", first), ("second", second)):
        # Long enough for a key that repeats.
        talk = user.press(keys.active["push_to_talk"], seconds=1)
        assert talk == [f"{name} talk", "released", f"{name} silent"]
        assert user.press(keys.active["text_box"]) == [f"{name} bar", "released"]
    freed = first.active["text_box"]
    had = dict(first.active)
    first.stop()
    assert user.press(freed) == ["released"]
    third = shortcuts("third")
    assert third.start() == []  # what a stopped program had is free again
    assert third.active == had
    assert user.press(freed) == ["third bar", "released"]
    third.stop()
    second.stop()


def test_escape_stops_only_when_it_is_pressed_twice(user: User) -> None:
    keys = GlobalHotkeys(on_stop=user.hears("stop"))
    assert keys.start() == []
    assert user.press("esc") == ["released"]
    assert user.press("esc", seconds=1) == ["released"]  # repeats
    assert user.press("esc", times=2) == ["released", "stop", "released"]
    keys.stop()
    assert user.press("esc", times=2) == ["released", "released"]


class Events:
    """What the session published so far, by kind."""

    def __init__(self, session: Any) -> None:
        from localdive.session.events import Event

        self._queue: queue.SimpleQueue[Event] = session.bus.subscribe()
        self._got: list[Event] = []

    def of(self, kind: str) -> list[dict[str, Any]]:
        with contextlib.suppress(queue.Empty):
            while True:
                self._got.append(self._queue.get_nowait())
        return [event.data for event in self._got if event.type == kind]


def another_program(user: User) -> GlobalHotkeys:
    """Holds the two default shortcuts, like any other program could."""
    other = GlobalHotkeys(on_ptt_press=user.hears("first"), on_textbox=user.hears("first"))
    assert other.start() == []
    return other


MOVED = {
    "push_to_talk": "ctrl+alt+shift+space",
    "text_box": "ctrl+shift+space",
    "stop": "escape",
}


def test_the_session_tells_which_keys_work_once_the_defaults_are_taken(user: User) -> None:
    """The tray shows what the session publishes: the keys that work and what was replaced."""
    from localdive.session.duplex import DuplexSession

    first = another_program(user)
    session = DuplexSession(
        backend=IdleBackend(), voice=SilentVoice(), listen_mode="push_to_talk", reply_voice=False
    )
    keys = GlobalHotkeys(
        on_ptt_press=session.press,
        on_ptt_release=session.release,
        on_textbox=user.hears("bar"),
        on_stop=user.hears("stop"),
    )
    seen = Events(session)
    session.start()
    session.set_shortcuts(keys.active, keys.start())  # the bar does this after start()

    def settled() -> bool:
        return bool(seen.of("shortcuts")) and seen.of("session.state")[-1]["voice"] == "ready"

    def listened() -> bool:
        return [state["listening"] for state in seen.of("session.state")][-2:] == [True, False]

    try:
        assert user.until(settled)
        assert seen.of("shortcuts") == [MOVED]
        assert [(notice["code"], notice["values"]["new"]) for notice in seen.of("notice")] == [
            ("hotkey_replaced", "ctrl+alt+shift+space"),
            ("hotkey_replaced", "ctrl+shift+space"),
        ]
        # The keys that took the place of the taken ones reach the session.
        assert user.press("ctrl+alt+space") == ["first", "released"]  # still the first program's
        assert user.press(MOVED["push_to_talk"]) == ["released"]
        assert user.until(listened)
        assert user.press(MOVED["text_box"]) == ["bar", "released"]
        assert user.press("esc", times=2) == ["released", "stop", "released"]
    finally:
        keys.stop()
        session.stop()
        first.stop()


def test_localdive_up_opens_its_bar_with_the_key_it_moved_to(user: User) -> None:
    """The real bar of localdive up: another program has both default keys."""
    from localdive.actions.input import PynputActuator
    from localdive.config import load_config
    from localdive.overlay import app as overlay_app
    from localdive.session import duplex

    first = another_program(user)
    session = duplex.create_local_session(
        load_config(), listen_mode="off", reply_voice=False, can_ask=False
    )
    seen = Events(session)
    bar = overlay_app.OverlayApp(session, hotkey_settings={})
    try:
        bar.start()
        assert user.until(lambda: seen.of("shortcuts") == [MOVED])
        replaced = [notice for notice in seen.of("notice") if notice["code"] == "hotkey_replaced"]
        defaults = GlobalHotkeys.defaults()  # macOS names the Alt key Option
        assert [(notice["values"]["key"], notice["values"]["new"]) for notice in replaced] == [
            (defaults["ptt"], "ctrl+alt+shift+space"),
            (defaults["textbox"], "ctrl+shift+space"),
        ]
        assert user.until(lambda: bar.pill.is_collapsed)  # nobody used it yet
        # The key that another program has does not open this bar.
        assert user.press("ctrl+alt+l") == ["first", "released"]
        assert bar.pill.is_collapsed
        assert user.press(MOVED["text_box"]) == ["released"]
        assert bar.pill.isVisible() and not bar.pill.is_collapsed
        keyboard = PynputActuator()
        keyboard.type_text("hello")
        keyboard.press_keys(["enter"])
        assert user.until(lambda: [text["text"] for text in seen.of("input_text")] == ["hello"])
    finally:
        bar.close()
        first.stop()
