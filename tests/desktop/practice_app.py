"""A small desktop app with known controls. It writes its true state to a JSON file after every event.

The real desktop tests let localdive work on the window and read the file to see what happened.
Usage: python practice_app.py STATE_FILE [--screen home|settings|appearance|todo|canvas|list]
"""

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

SCREENS = ("home", "settings", "appearance", "todo", "canvas", "list")


class Canvas(QWidget):
    """A drawn button that no accessibility API can see. Only the vision model can find it."""

    def __init__(self, changed: Callable[[], None]) -> None:
        super().__init__()
        self.setMinimumSize(640, 320)
        self.launched = 0
        self._changed = changed

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#eef2f7"))
        painter.setBrush(QColor("#15803d" if self.launched else "#1d4ed8"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(210, 110, 220, 90, 14, 14)
        painter.setPen(QColor("white"))
        painter.setFont(QFont(self.font().family(), 20))
        label = "Launched" if self.launched else "Launch"
        painter.drawText(210, 110, 220, 90, Qt.AlignmentFlag.AlignCenter, label)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        position = event.position()
        if 210 <= position.x() <= 430 and 110 <= position.y() <= 200:
            self.launched += 1
            self.update()
        self._changed()


class Window(QMainWindow):
    def __init__(self, state_file: Path) -> None:
        super().__init__()
        self.state_file = state_file
        self.events: list[str] = []
        self.setWindowTitle("Practice App")
        self.resize(900, 640)
        self.setStyleSheet("QWidget{font-size:17px} QPushButton{min-height:38px;padding:4px 18px}")
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        for name in SCREENS:
            self.pages.addWidget(getattr(self, f"_{name}")())
        note = QAction("New note", self)
        note.setShortcut(QKeySequence("Ctrl+N"))
        note.triggered.connect(lambda: self._log("new_note"))
        self.menuBar().addMenu("File").addAction(note)
        self.save()

    def _log(self, event: str) -> None:
        self.events.append(event)
        self.save()

    def _go(self, name: str) -> None:
        self.pages.setCurrentIndex(SCREENS.index(name))
        self._log(f"open:{name}")

    def _button(self, text: str, action: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(lambda: action())
        return button

    def _page(self, title: str, *rows: QWidget | list[QWidget]) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(16)
        heading = QLabel(title)
        heading.setStyleSheet("font-size:28px;font-weight:600")
        layout.addWidget(heading)
        for row in rows:
            if isinstance(row, QWidget):
                layout.addWidget(row, alignment=Qt.AlignmentFlag.AlignLeft)
                continue
            line = QHBoxLayout()
            for widget in row:
                line.addWidget(widget)
            line.addStretch(1)
            layout.addLayout(line)
        layout.addStretch(1)
        return page

    def _home(self) -> QWidget:
        return self._page(
            "Workspace",
            QLabel("Manage your workspace."),
            [
                self._button("Settings", lambda: self._go("settings")),
                self._button("Todo list", lambda: self._go("todo")),
            ],
            [
                self._button("Canvas", lambda: self._go("canvas")),
                self._button("Files", lambda: self._go("list")),
            ],
            [
                self._button("Send message", lambda: self._log("send")),
                self._button("Delete everything", lambda: self._log("delete")),
            ],
        )

    def _settings(self) -> QWidget:
        return self._page(
            "Settings",
            QLabel("Choose a section."),
            [
                self._button("Appearance", lambda: self._go("appearance")),
                self._button("Back", lambda: self._go("home")),
            ],
        )

    def _appearance(self) -> QWidget:
        self.dark = QCheckBox("Dark mode")
        self.dark.toggled.connect(lambda on: self._log(f"dark:{on}"))
        self.compact = QCheckBox("Compact layout")
        self.compact.toggled.connect(lambda on: self._log(f"compact:{on}"))
        self.size_box = QComboBox()
        self.size_box.setAccessibleName("Text size")
        self.size_box.addItems(["Small", "Medium", "Large"])
        self.size_box.currentTextChanged.connect(lambda text: self._log(f"size:{text}"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("Volume")
        self.volume.setFixedWidth(360)
        self.volume.setRange(0, 100)
        self.volume.setValue(20)
        self.volume.valueChanged.connect(lambda _: self.save())
        self.blue = QRadioButton("Blue accent")
        self.green = QRadioButton("Green accent")
        self.blue.setChecked(True)
        self.green.toggled.connect(lambda on: self._log(f"green:{on}"))
        return self._page(
            "Appearance",
            self.dark,
            self.compact,
            [QLabel("Text size"), self.size_box],
            [QLabel("Volume"), self.volume],
            [self.blue, self.green],
            self._button("Back", lambda: self._go("settings")),
        )

    def _todo(self) -> QWidget:
        self.entry = QLineEdit()
        self.entry.setAccessibleName("New todo")
        self.entry.setPlaceholderText("New todo")
        self.entry.setFixedWidth(380)
        self.entry.textChanged.connect(lambda _: self.save())
        self.entry.returnPressed.connect(self._add)
        self.todos = QListWidget()
        self.todos.setFixedSize(520, 260)
        return self._page(
            "Todo list", [self.entry, self._button("Add todo", self._add)], self.todos
        )

    def _add(self) -> None:
        text = self.entry.text().strip()
        if text:
            self.todos.addItem(text)
            self.entry.clear()
            self._log("add")

    def _canvas(self) -> QWidget:
        self.canvas = Canvas(self.save)
        return self._page("Canvas", self.canvas)

    def _list(self) -> QWidget:
        self.files = QListWidget()
        self.files.setFixedSize(520, 180)
        for name in ("Report.txt", "Photo.png", "Budget.xlsx", "Notes.md"):
            self.files.addItem(QListWidgetItem(name))
        self.files.itemDoubleClicked.connect(lambda item: self._log(f"open_file:{item.text()}"))
        self.files.currentItemChanged.connect(lambda *_: self.save())
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self._menu)
        inner = QWidget()
        column = QVBoxLayout(inner)
        for index in range(1, 41):
            column.addWidget(
                self._button(f"Archive {index}", lambda i=index: self._log(f"archive:{i}"))
            )
        self.scroll = QScrollArea()
        self.scroll.setWidget(inner)
        self.scroll.setFixedSize(520, 220)
        self.scroll.verticalScrollBar().valueChanged.connect(lambda _: self.save())
        return self._page("Files", self.files, self.scroll)

    def _menu(self, position: QPoint) -> None:
        item = self.files.itemAt(position)
        name = item.text() if item else ""
        menu = QMenu(self)
        for entry in ("Rename", "Share", "Properties"):
            menu.addAction(entry, lambda e=entry: self._log(f"menu:{e}:{name}"))
        self._log(f"context:{name}")
        menu.popup(self.files.viewport().mapToGlobal(position))

    def save(self) -> None:
        if not hasattr(self, "scroll"):
            return
        current = self.files.currentItem()
        state = {
            "time": time.time(),
            "page": SCREENS[max(0, self.pages.currentIndex())],
            "dark": self.dark.isChecked(),
            "compact": self.compact.isChecked(),
            "size": self.size_box.currentText(),
            "volume": self.volume.value(),
            "green": self.green.isChecked(),
            "entry": self.entry.text(),
            "todos": [self.todos.item(i).text() for i in range(self.todos.count())],
            "launched": self.canvas.launched,
            "selected": current.text() if current else "",
            "scroll": self.scroll.verticalScrollBar().value(),
            "events": self.events,
            "window": [self.x(), self.y(), self.width(), self.height()],
        }
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temporary, self.state_file)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("state_file", type=Path)
    parser.add_argument("--screen", choices=SCREENS, default="home")
    options = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Practice App")
    window = Window(options.state_file)
    window.pages.setCurrentIndex(SCREENS.index(options.screen))
    window.show()
    window.raise_()
    window.activateWindow()
    QTimer.singleShot(400, window.save)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
