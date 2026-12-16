"""Capture real screens with the true boxes of their controls. Runs on a test machine, never on vps-de.

Usage: python collect.py OUT_DIR [scene ...]
"""
import json, subprocess, sys, time, dataclasses, shutil
from pathlib import Path

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
only = set(sys.argv[2:])

WIN = {
    "settings-display": "start ms-settings:display",
    "settings-personalization": "start ms-settings:personalization",
    "settings-sound": "start ms-settings:sound",
    "explorer": "start explorer C:\\Windows",
    "notepad": "start notepad C:\\Windows\\win.ini",
    "control-panel": "start control",
    "taskmgr": "start taskmgr",
    "mspaint": "start mspaint",
    "regedit-like-mmc": "start services.msc",
    "edge-wiki": "start msedge --force-renderer-accessibility --no-first-run https://en.wikipedia.org/wiki/Screen_reader",
    "edge-github": "start msedge --force-renderer-accessibility --no-first-run https://github.com/ollama/ollama",
}
MAC = {
    "settings-appearance": "open 'x-apple.systempreferences:com.apple.Appearance-Settings.extension'",
    "settings-general": "open 'x-apple.systempreferences:com.apple.systempreferences.GeneralSettings'",
    "settings-dock": "open 'x-apple.systempreferences:com.apple.Desktop-Settings.extension'",
    "finder-apps": "open /Applications",
    "finder-home": "open /System/Library",
    "textedit": "echo 'Shopping list: milk, bread, eggs' > /tmp/list.txt; open -a TextEdit /tmp/list.txt",
    "calculator": "open -a Calculator",
    "activity": "open -a 'Activity Monitor'",
    "diskutil": "open -a 'Disk Utility'",
    "notes-calendar": "open -a Calendar",
    "safari-wiki": "open -a Safari https://en.wikipedia.org/wiki/Screen_reader",
    "safari-github": "open -a Safari https://github.com/ollama/ollama",
}
LIN = {
    "mousepad": "printf 'Shopping list\\nmilk\\nbread\\neggs\\n' > /tmp/list.txt; mousepad /tmp/list.txt",
    "mousepad-prefs": "mousepad --preferences",
    "calculator": "gnome-calculator",
    "galculator": "galculator",
    "files": "pcmanfm /usr/share",
    "practice-home": "python practice_app.py /tmp/s1.json --screen home",
    "practice-settings": "python practice_app.py /tmp/s2.json --screen settings",
    "practice-appearance": "python practice_app.py /tmp/s3.json --screen appearance",
    "practice-todo": "python practice_app.py /tmp/s4.json --screen todo",
    "practice-list": "python practice_app.py /tmp/s5.json --screen list",
    "chrome-wiki": "google-chrome --no-sandbox --no-first-run --force-renderer-accessibility --user-data-dir=/tmp/c1 --window-size=1500,950 https://en.wikipedia.org/wiki/Screen_reader",
    "chrome-github": "google-chrome --no-sandbox --no-first-run --force-renderer-accessibility --user-data-dir=/tmp/c2 --window-size=1500,950 https://github.com/ollama/ollama",
    "chrome-settings": "google-chrome --no-sandbox --no-first-run --force-renderer-accessibility --user-data-dir=/tmp/c3 --window-size=1500,950 chrome://settings/appearance",
}
platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
scenes = {"windows": WIN, "macos": MAC, "linux": LIN}[platform]

from localdive.perception.screen import MSSScreen

def source():
    if platform == "windows":
        from comtypes import client
        import localdive.a11y.uia as uia
        d = client.GetModule("UIAutomationCore.dll")
        a = client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=d.IUIAutomation)
        return uia.UiaSource(a, d)
    from localdive.a11y import make_source
    return make_source()

src = source(); screen = MSSScreen()
for name, command in scenes.items():
    if only and name not in only:
        continue
    try:
        subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(14 if any(w in name for w in ("wiki", "github", "chrome", "edge", "safari")) else 7)
        snap = src.snapshot(max_elements=6000, timeout_s=45)
        shot = screen.capture(1)
        shot.image.save(out / f"{platform}-{name}.png")
        (out / f"{platform}-{name}.json").write_text(json.dumps({
            "platform": platform, "scene": name, "app": snap.app, "window": snap.window, "note": snap.note,
            "scale": shot.scale, "origin": shot.origin, "size": shot.image.size,
            "elements": [dataclasses.asdict(e) for e in snap.elements]}, ensure_ascii=False), encoding="utf-8")
        print(platform, name, "|", snap.app, "|", snap.window, "|", len(snap.elements), snap.note, shot.image.size, shot.scale, flush=True)
    except Exception as exc:
        print("FAILED", name, repr(exc)[:300], flush=True)
