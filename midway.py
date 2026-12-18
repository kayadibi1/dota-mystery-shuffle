"""Windows front end for Mystery Shuffle. Run with Start.cmd."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import json
import logging
import os
import platform
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
import zipfile

import cv2
import numpy as np
from PIL import Image, ImageTk

import overlay
import settings
from settings import DATA
from tracker import Board, Tracker, WAVES, project

VERSION = "0.9.2"
HERE = Path(__file__).resolve().parent
CALIBRATION = DATA / "corners.json"
STARTED = time.time()
BG, CARD, TEXT, MUTED = "#10161f", "#1e2937", "#f1f6fa", "#adbfce"
MINT, GOLD = "#59e3c2", "#ffc76e"
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
log = logging.getLogger("midway")
_is_game = {}
cv2.setNumThreads(2)


class Screen:
    """Capture only the primary monitor, switching to the board crop after setup."""
    def __enter__(self):
        self.camera = self.gdi = None
        try:
            import dxcam
            self.camera = dxcam.create(output_color="BGRA")
            self.initial = self.grab()
            self.source = "DXGI"
        except Exception as exc:
            log.info("DirectX unavailable (%s). Trying GDI.", exc)
            if self.camera is not None:
                self.camera.release()
                self.camera = None
            import mss
            self.gdi = mss.MSS()
            try:
                self.initial = self.grab()
            except Exception as exc:
                log.info("GDI unavailable (%s)", exc)
                self.gdi.close()
                raise RuntimeError("Screen unavailable. Use a visible borderless window.") from None
            self.source = "GDI"
        return self

    def grab(self, region=None):
        if self.camera is not None:
            until = time.monotonic()+.7
            while True:
                frame = self.camera.grab(region, copy=False)
                if frame is not None:
                    return frame
                if time.monotonic() >= until:
                    # A paused video may be completely stationary.
                    frame = self.camera.grab(region, copy=False, new_frame_only=False)
                    if frame is None:
                        raise RuntimeError("No frame received. Try borderless mode.")
                    return frame
                time.sleep(.002)
        return np.asarray(self.gdi.grab(region or self.gdi.monitors[1]))

    def __exit__(self, *args):
        if self.camera is not None:
            self.camera.release()
        if self.gdi is not None:
            self.gdi.close()


def follow_camera(device, region, reference, events, stop, away=10., limit=120.):
    """After a complete round, report whether the view still matches the last tracked frame."""
    try:
        shown = True
        start = since = time.monotonic()
        while not stop.wait(.25):
            now = time.monotonic()
            still = overlay.camera_still(reference, overlay.thumbnail(device.grab(region)))
            if still != shown:
                shown, since = still, now
                events.put(("camera", still))
                log.info("Camera %s", "back" if still else "moved")
            if now-start > limit or (not shown and now-since > away):
                break
    except Exception as exc:
        log.info("Camera check stopped: %s", exc)
    if not stop.is_set():
        events.put(("expire", None))


def capture(events, stop, learn, corners, save, screen=Screen, watch=False):
    """Worker owns the capture device. No Tk calls are made from this thread."""
    log.info("F8 start, grid=%s, recording=%s", "auto" if corners is None else "manual", save)
    try:
        with screen() as device:
            frame = cv2.cvtColor(device.initial, cv2.COLOR_BGRA2BGR)
            log.info("Capture %s %dx%d", device.source, frame.shape[1], frame.shape[0])
            # One frame can hide too many coins behind heroes or the banner.
            # Try fresh frames for about a second before giving up.
            for attempt in range(6):
                try:
                    board = Board(frame, corners)
                    break
                except ValueError as exc:
                    if attempt == 5:
                        raise
                    log.info("Grid attempt %d: %s", attempt+1, exc)
                if stop.wait(.15):
                    return
                frame = cv2.cvtColor(device.grab(), cv2.COLOR_BGRA2BGR)
            log.info("Corners %s", board.corners.round().astype(int).tolist())
            del device.initial
            reveal = board.rectify(frame)
            del frame
            tracker = Tracker(reveal)
            l, t = board.left, board.top
            region = (l, t, l+board.width, t+board.height)
            recording, times, forced = [], [], []
            begin = last_report = time.perf_counter()
            count = 0
            fps = 0
            slow = False
            while not stop.is_set() and not tracker.done:
                before = time.perf_counter()
                data = device.grab(region)
                now = time.perf_counter()
                elapsed = now-begin
                image = cv2.cvtColor(board.rectify(data, cropped=True), cv2.COLOR_BGRA2BGR)
                force = learn.is_set()
                if force:
                    learn.clear()
                previous = tracker.waves
                learned = tracker.locked
                tracker.update(image, elapsed, force)
                if force or learned != tracker.locked:
                    log.info("%.3fs boxes learned=%s F5=%s method=%s",
                             elapsed, tracker.locked, force,
                             "lid grid" if tracker.lid_transform is not None else "template")
                if previous != tracker.waves:
                    log.info("%.3fs wave=%d uncertain=%d source slots=%s", elapsed,
                             tracker.waves, tracker.uncertain.sum(), (tracker.order+1).tolist())
                if save:
                    recording.append(cv2.imencode('.png', image, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1])
                    times.append(elapsed)
                    forced.append(force)
                count += 1
                if now-last_report > .4:
                    fps = round(count/(now-last_report))
                    if tracker.samples and fps < 20:
                        slow = True
                    count, last_report = 0, now
                    stage = "Waiting for boxes" if not tracker.locked else f"Tracking  {tracker.waves} / {WAVES}"
                    speed = "Low FPS" if slow else f"{fps} fps"
                    log.info("%.3fs %s fps=%d motion_frames=%d", elapsed, stage, fps, len(tracker.samples))
                    events.put(("status", f"{stage}    {speed}   {device.source}"))
                if elapsed > 35 or (elapsed > 11 and not tracker.locked):
                    tracker.finish("Timed out")
                stop.wait(max(0, 1/60-(time.perf_counter()-before)))
            if stop.is_set():
                tracker.finish()
            if slow:
                tracker.warning = (tracker.warning+"   Low FPS").strip()
                tracker.uncertain[:] = True
            log.info("End waves=%d uncertain=%d warning=%s", tracker.waves,
                     tracker.uncertain.sum(), tracker.warning or "none")
            if tracker.labels is not None:
                log.info("Predicted rows: %s", tracker.labels[tracker.order].reshape(4,6).tolist())
            # Screen positions of the closed boxes, only for a complete, clean round.
            points = None
            if tracker.waves == WAVES and not tracker.warning and tracker.labels is not None:
                points = project(tracker.box_centers(), np.linalg.inv(board.matrix))
                log.info("Box centers on screen %s", points.round().astype(int).tolist())
                # The view the positions belong to: the last frame the tracker read.
                reference = overlay.thumbnail(data)
            events.put(("result", (board.items, tracker, points)))
            if save and recording:
                file = DATA / time.strftime("round-%Y%m%d-%H%M%S.npz")
                np.savez(file, reveal=reveal, times=times, forced=forced, frames=np.concatenate(recording),
                         ends=np.cumsum([len(im) for im in recording]))
            if watch and points is not None:
                follow_camera(device, region, reference, events, stop)
    except Exception as exc:
        log.info("Capture error: %s", exc)
        traceback.print_exc()
        events.put(("error", str(exc)))


def demo(events, stop):
    from patterns import screen, sequence
    frame, floor, _ = screen()
    board = Board(frame)
    tracker = Tracker(board.rectify(frame))
    for at, img, expected, wave in sequence(floor):
        if stop.is_set():
            return
        tracker.update(img, at)
        if round(at*30) % 5 == 0:
            events.put(("preview", (img, tracker.waves)))
        stop.wait(.016)
    ok = tracker.done and np.array_equal(expected, tracker.order)
    tracker.warning = "Demo passed" if ok else "Demo failed"
    events.put(("result", (board.items, tracker)))


def game_in_front():
    """True while a Dota 2 window is in the foreground."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    if pid.value not in _is_game:
        name = ""
        handle = kernel32.OpenProcess(0x1000, False, pid.value)
        if handle:
            buffer = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(len(buffer))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                name = buffer.value
            kernel32.CloseHandle(handle)
        _is_game[pid.value] = name.lower().endswith("dota2.exe")
    return _is_game[pid.value]


def bug_report(folder=None):
    """Zip the log, settings, system details and this session's saved round for a bug report."""
    folder = folder or DATA
    path = folder / time.strftime("bug-report-%Y%m%d-%H%M%S.zip")
    info =(f"Midway {VERSION}\nWindows {platform.version()} ({platform.release()})\n"
            f"Python {sys.version.split()[0]}\n"
            f"Screen {user32.GetSystemMetrics(0)}x{user32.GetSystemMetrics(1)}\n")
    rounds = [p for p in folder.glob("round-*.npz") if p.stat().st_mtime >= STARTED]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("system.txt", info)
        for name in ("tracker.log", "settings.json", "corners.json"):
            if (folder/name).is_file():
                zf.write(folder/name, name)
        if rounds:
            latest = max(rounds, key=lambda p: p.stat().st_mtime)
            zf.write(latest, latest.name)
    return path


def listen(events, keys):
    """Register the hotkeys ({action: (modifiers, virtual key)}) and report presses."""
    registered = []
    try:
        for n, (mods, vk) in keys.items():
            if user32.RegisterHotKey(None, n, 0x4000 | mods, vk):
                registered.append(n)
            else:
                events.put(("error", "A hotkey is taken by another program. Close it, or change "
                                     f"the keys in {settings.FILE}, and restart."))
                return
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x312:
                events.put(("key", message.wParam))
    finally:
        for n in registered:
            user32.UnregisterHotKey(None, n)


class App:
    def __init__(self, root):
        self.root = root
        root.title("Midway • Mystery Shuffle")
        root.configure(bg=BG)
        root.resizable(False, False)
        root.attributes("-topmost", True)
        root.geometry("+14+42")
        self.scale = max(1, root.winfo_screenheight()/1100)
        self.events = queue.Queue()
        self.stop, self.learn = threading.Event(), threading.Event()
        self.save = tk.BooleanVar(value=False)
        self.points, self.images = [], []
        self.corners = None
        self.hidden = False
        self.mode = "ready"
        self.settings, self.notice = settings.load()
        self.keys = settings.names(self.settings)
        try:
            data = json.loads(CALIBRATION.read_text())
            if data['size'] == self.size():
                self.corners = data['points']
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.panel = tk.Frame(root, bg=BG, padx=self.px(14), pady=self.px(12))
        self.panel.pack()
        self.worker = None
        self.camera = True
        self.ticks = 0
        try:
            self.overlay = overlay.Overlay(root, overlay.load_sprites(),
                                           capturable=self.settings["pictures_in_recordings"])
            log.info("Board pictures ready, excluded from capture=%s", self.overlay.excluded)
        except Exception as exc:
            log.info("Board pictures unavailable: %s", exc)
            self.overlay = None
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.ready()
        self.poll()

    def size(self):
        return [self.root.winfo_screenwidth(), self.root.winfo_screenheight()]

    def px(self, value):
        return int(self.scale*value)

    def clear(self):
        for widget in self.panel.winfo_children():
            widget.destroy()
        self.images.clear()

    def label(self, text, color=TEXT, size=13, bold=False, **opts):
        label = tk.Label(self.panel, text=text, fg=color, bg=BG, anchor="w",
                         font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
                         justify="left", **opts)
        label.pack(fill="x")
        return label

    def button(self, title, action):
        tk.Button(self.panel, text=title, command=action, fg=TEXT, bg=CARD,
                  activebackground=MINT, activeforeground=BG, bd=0, cursor="hand2",
                  pady=self.px(6), font=("Segoe UI", -self.px(13), "bold")).pack(
                      fill="x", pady=(self.px(6), 0))

    def ready(self, error=""):
        self.mode = "ready"
        self.points = []
        self.stop.set()
        if self.overlay:
            self.overlay.clear()
        self.clear()
        self.label("MIDWAY    /    06 × 04", MINT, 12, True)
        self.label("Mystery Shuffle", size=23, bold=True)
        self.label("Saved grid" if self.corners is not None else "Automatic grid", MUTED)
        width, height = self.size()
        if self.corners is None and min(abs(width/height - 16/9), abs(width/height - 16/10)) > .02:
            self.label(f"This {width}×{height} screen is not 16:9 or 16:10. Automatic grid finding is "
                       f"tested on those. If {self.keys[8]} fails, mark the corners with {self.keys[6]}.",
                       GOLD, wraplength=self.px(275))
        for message in (self.notice, error):
            if message:
                self.label(message, GOLD, wraplength=self.px(275))
        k = self.keys
        self.label(f"{k[8]}    Start while rewards are visible", size=15, bold=True, pady=self.px(9))
        self.label(f"{k[6]}    Mark each corner clockwise\n{k[5]}    Learn closed boxes manually\n"
                   f"{k[7]}    Stop  /  hide  /  show", MUTED)
        if self.corners is not None:
            self.button("Forget saved grid", self.forget)
        tk.Checkbutton(self.panel, text="Save board frames locally", fg=MUTED,
                       variable=self.save, bg=BG, selectcolor=CARD, activebackground=BG,
                       activeforeground=TEXT, font=("Segoe UI", -self.px(13))).pack(anchor="w", pady=6)
        self.button("Run demo", lambda: self.start(True))
        self.button("Save bug report", self.report)

    def report(self):
        try:
            path = bug_report()
            os.startfile(path.parent)
            self.ready(f"Saved {path.name}. Attach it to your bug report.")
        except OSError as exc:
            self.ready(f"Could not save a bug report: {exc}")

    def forget(self):
        CALIBRATION.unlink(missing_ok=True)
        self.corners = None
        self.ready()

    def start(self, testing=False):
        # End the previous round's camera check and remove its pictures first.
        self.stop.set()
        if self.worker is not None and self.worker.is_alive():
            self.worker.join(2)
        if self.overlay:
            self.overlay.clear()
        self.clear()
        self.points = []
        self.mode = "demo" if testing else "live"
        self.status = self.label("Demo" if testing else "Finding grid…", MINT, 13, True)
        self.stop, self.learn = threading.Event(), threading.Event()
        if testing:
            self.view = self.label("")
            worker = threading.Thread(target=demo, args=(self.events, self.stop), daemon=True)
        else:
            worker = threading.Thread(target=capture, daemon=True,
                args=(self.events, self.stop, self.learn, self.corners, self.save.get()),
                kwargs=dict(watch=self.overlay is not None))
        self.worker = worker
        self.root.after(80, worker.start)

    def calibrate(self):
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        self.points.append([pt.x, pt.y])
        if len(self.points) == 4:
            from tracker import validate
            try:
                validate(self.points, self.size()[::-1])
                CALIBRATION.write_text(json.dumps(dict(size=self.size(), points=self.points)))
                self.corners = self.points
                self.ready(f"Saved. Press {self.keys[8]} during the reveal.")
            except (ValueError, OSError) as e:
                self.ready(str(e))
        else:
            self.clear()
            next_pt = ["top left", "top right", "bottom right", "bottom left"][len(self.points)]
            self.mode = "calibrate"
            self.label(f"{self.keys[6]}   {next_pt}     •     {self.keys[7]}   cancel", MINT, 13, True)

    def photo(self, bgr, size):
        img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        photo = ImageTk.PhotoImage(img.resize(size, Image.Resampling.LANCZOS))
        self.images.append(photo)
        return photo

    def result(self, items, tracker, points=None):
        self.clear()
        if self.overlay and points is not None:
            self.camera = True
            labels = [tracker.labels[origin] for origin in tracker.order]
            self.overlay.show(overlay.layout(points, labels), visible=not self.hidden)
        self.mode = "result"
        self.label(f"MYSTERY SHUFFLE     {tracker.waves} / {WAVES}", MINT, 13, True)
        if tracker.warning:
            self.label(tracker.warning, MINT if tracker.warning=="Demo passed" else GOLD, 14, True)
        if tracker.waves == 0:
            self.label("No swaps detected. Showing the reveal.", GOLD)
        elif tracker.waves < WAVES:
            self.label("Incomplete. Last tracked positions only.", GOLD)
        else:
            self.label("Predicted locations", size=18, bold=True)
        grid = tk.Frame(self.panel, bg=BG)
        grid.pack(pady=self.px(8))
        side = self.px(52)
        if tracker.pictures is not None:
            items = tracker.pictures
        for k, origin in enumerate(tracker.order):
            risk = tracker.uncertain[k]
            name = tracker.labels[origin] if tracker.labels is not None else ""
            color = {"Life": MINT, "Tome": "#bfc7ff", "500": GOLD}.get(name, TEXT)
            tile = tk.Label(grid, image=self.photo(items[origin], (side, side)),
                            text=name, compound="top", fg=color,
                            font=("Segoe UI", -self.px(13), "bold"),
                            bg=CARD, bd=0, highlightthickness=2,
                            highlightbackground=GOLD if risk else CARD)
            tile.grid(row=k//6, column=k%6, padx=1, pady=1)
        if tracker.uncertain.any():
            self.label("Amber border = uncertain", GOLD)
        self.button("Back to setup", self.ready)
        self.label(f"{self.keys[7]}   Hide     •     {self.keys[8]}   New reveal", MUTED)

    def key(self, n):
        if self.mode in ("live", "demo"):
            if n == 7:
                self.stop.set()
                if self.mode == "demo":
                    self.ready()
            if n == 5 and self.mode == "live":
                self.learn.set()
            return
        if n == 7 and self.mode=="calibrate":
            self.ready()
        elif n == 7 and not self.hidden:
            # Changing opacity keeps focus in the game on the next hotkey.
            self.root.attributes("-alpha", 0.)
            self.hidden = True
            self.show_prizes()
        else:
            if self.hidden:
                self.root.attributes("-alpha", 1.)
                self.hidden = False
                self.show_prizes()
            if n == 8:
                self.start()
            elif n == 6:
                self.calibrate()

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "key":
                self.key(value)
            elif kind == "error":
                self.ready(value)
            elif kind == "status" and self.mode == "live":
                self.status.configure(text=value, fg=GOLD if "Low" in value else MINT)
            elif kind == "preview" and self.mode == "demo":
                image, waves = value
                self.images.clear()
                self.view.configure(image=self.photo(image, (self.px(336), self.px(240))))
                self.status.configure(text=f"DEMO    /    {waves} of 7 shuffles")
            elif kind == "result":
                self.result(*value)
            elif kind == "camera":
                self.camera = value
                self.show_prizes()
            elif kind == "expire" and self.overlay:
                self.overlay.clear()
        self.ticks += 1
        if self.ticks % 10 == 0:
            self.pass_mouse(game_in_front())
        self.root.after(25, self.poll)

    def pass_mouse(self, on):
        """While the game is in front, let the mouse through the panel, e.g. for edge panning."""
        hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        style = user32.GetWindowLongW(hwnd, -20)
        want = style | 0x80020 if on else style & ~0x20
        if want != style:
            user32.SetWindowLongW(hwnd, -20, want)
            # A newly layered window stays invisible until it has an opacity.
            if on and not style & 0x80000:
                user32.SetLayeredWindowAttributes(hwnd, 0, 0 if self.hidden else 255, 2)

    def show_prizes(self):
        if self.overlay:
            self.overlay.visible(self.camera and not self.hidden)

    def close(self):
        self.stop.set()
        self.root.destroy()


def selftest():
    """Check a build without opening windows: run the demo shuffle, load the pictures and the
    capture libraries. Exit code 0 means everything the app needs is present and working."""
    from patterns import screen, sequence
    frame, floor, _ = screen()
    tracker = Tracker(Board(frame).rectify(frame))
    for at, image, expected, _ in sequence(floor):
        tracker.update(image, at)
    root = tk.Tk()          # the window toolkit and its files, never shown
    root.withdraw()
    ImageTk.PhotoImage(overlay.badge("Life", 64, overlay.load_sprites()), master=root)
    root.destroy()
    import mss  # noqa: F401  (fallback capture)
    try:
        import dxcam  # noqa: F401
    except ImportError:
        return False
    except Exception:
        pass        # present, but no usable display here, e.g. on a build server
    return (tracker.done and np.array_equal(expected, tracker.order)
            and len(overlay.load_sprites()) == 4 and settings.hotkeys(settings.DEFAULTS))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATA / "tracker.log", filemode="w", encoding="utf-8",
                        format="%(asctime)s %(message)s", level=logging.INFO)
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    log.info("Midway %s, screen %dx%d", VERSION, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    root = tk.Tk()
    app = App(root)
    threading.Thread(target=listen, args=(app.events, settings.hotkeys(app.settings)), daemon=True).start()
    root.mainloop()

