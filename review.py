"""Offline playback for local round captures or a video trimmed to the reveal."""
from pathlib import Path
import sys

import cv2
import numpy as np

from tracker import Board, Tracker, SLOTS, CORNERS


def saved(path):
    with np.load(path, allow_pickle=False) as data:
        yield 0., data["reveal"], False
        start = 0
        frames = data["frames"]
        times = data["times"]
        flags = data["forced"] if "forced" in data else np.zeros(len(times), bool)
        for t, end, force in zip(times, data["ends"], flags):
            yield float(t), cv2.imdecode(frames[start:end], cv2.IMREAD_COLOR), bool(force)
            start = end


def movie(path):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or fps <= 0:
        raise ValueError("Cannot open the video.")
    try:
        i = 0
        while i < 36*fps:
            ok, image = cap.read()
            if not ok:
                break
            yield i/fps, image, False
            i += 1
    finally:
        cap.release()


def analyze(path):
    local = path.suffix.lower()==".npz"
    frames = saved(path) if local else movie(path)
    _, reveal, _ = next(frames)
    board = Board(reveal, SLOTS[CORNERS] if local else None)
    tr = Tracker(board.rectify(reveal))
    for at, frame, force in frames:
        tr.update(board.rectify(frame), at, force)
        if tr.done:
            break
    frames.close()
    if not tr.done:
        tr.finish("Incomplete recording or missed movement")
    return board.items, tr


if __name__ == "__main__":
    from midway import App, tk, user32, ctypes, DATA
    if len(sys.argv)>1:
        path = Path(sys.argv[1])
    else:
        path = max(DATA.glob("round-*.npz"), default=None, key=lambda p:p.stat().st_mtime)
        if not path:
            sys.exit("No saved round. Drag a clip starting at the reveal onto Review.cmd.")
    print("Reading", path.name)
    items, result = analyze(path)
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    window = tk.Tk()
    app = App(window)
    app.result(items, result)
    window.title("Review - "+path.name)
    app.panel.winfo_children()[-2].destroy()
    app.panel.winfo_children()[-1].configure(text="Close this window to end review.")
    window.mainloop()
