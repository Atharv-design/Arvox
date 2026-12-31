"""Seeing Arvox work (0.45.0, Phase 0 of the final plan): an on-screen "ghost" pointer glides to the control Arvox is about to
use, a ring goes round it, and a small pill says what it is doing ("Step 3 . Pressing "Add to cart"", or "2/5 . ..." in a plan),
just before the action happens. The person's own mouse is never taken for it; the sheet it is drawn on lets every click through
and never takes focus.

The job runs on its own thread; the drawing is done on Qt's thread through `post`, which the app sets."""
import threading
import time

post = None            # the app: runs a function on Qt's own thread
widget = None          # the app's Ghost sheet
context = ""           # "2/5" while a plan's milestone runs
on = True              # Settings may turn it off
lock = threading.Lock()
shown_at = 0.0

VERBS = {"press": "Pressing", "double": "Opening", "right": "Right-clicking", "switch": "Switching", "type": "Typing in", "enter": "Searching in",
         "hover": "Pointing at", "drag": "Dragging", "download": "Downloading with", "upload": "Choosing a file for", "keys": "Pressing the shortcut",
         "key": "Pressing", "scroll": "Scrolling", "open": "Opening", "site": "Opening", "note": "Noting"}
GLIDE = .24            # seconds the pointer takes to reach the control, so the person sees it before it happens


def caption(do, name, step=0):
    """The words in the pill: "2/5 . Pressing "Add to cart"" in a plan, "Step 3 . Pressing "Add to cart"" in a job."""
    head = f"{context} \u00b7 " if context else (f"Step {step} \u00b7 " if step else "")
    verb = VERBS.get(do, do.capitalize() if do else "Working")
    name = " ".join((name or "").split())[:48]
    if not name: return head + verb
    quoted = do not in ("key", "keys", "scroll", "open", "site")
    return head + verb + (f" \u201c{name}\u201d" if quoted else f" {name}")


last = None            # (do, name, step, box) of the latest point()
seq = 0                # each point() has its own number: a late one is never drawn over a newer action


def point(box, do, name="", step=0, most=.35):
    """Shows where Arvox is going and what it will do, and returns once Qt has really drawn it and the glide is over (at most
    `most` seconds of waiting for Qt; a busy Qt means the action goes on without the pointer). Never raises."""
    global shown_at, seq
    if not on or post is None: return False
    global last
    text = caption(do, name, step); last = (do, name, step, tuple(box) if box else None)
    with lock: seq += 1; mine = seq
    drawn = threading.Event(); asked = time.time()
    def show():
        try:
            if widget is not None and mine == seq and time.time() - asked < most: widget.go(tuple(box) if box else None, text); widget.repaint()
        finally: drawn.set()
    try:
        post(show)
        if not drawn.wait(most): return False                                  # Qt is busy: never hold up the action for a picture
        with lock: shown_at = time.time()
        if box: time.sleep(GLIDE)
        return True
    except Exception:
        return False


def clear(wait=0.0):
    """Takes the pointer away and, with wait, returns only once Qt has hidden it and Windows has drawn the screen again,
    so Arvox never sees its own drawing when it compares the screen's pixels."""
    global seq
    if post is None: return
    with lock: seq += 1
    gone = threading.Event()
    def hide():
        try:
            if widget is not None: widget.clear()
        finally: gone.set()
    try:
        post(hide)
        if wait and time.time() - shown_at < 3:
            gone.wait(.3)
            try:
                import ctypes
                ctypes.windll.dwmapi.DwmFlush()                                       # the next frame without it is on the screen
            except Exception: time.sleep(wait)
    except Exception: pass


def follow(box):
    """The control moved between the pointer's glide and the press (the press call found it again elsewhere): the pointer goes
    to where it really is now, before the press, so what is shown is what is pressed. Nothing when it did not move."""
    if not on or post is None or not last or not box or not last[3]: return False
    old = last[3]
    if abs(old[0] - box[0]) + abs(old[1] - box[1]) <= 12 and abs(old[2] - box[2]) + abs(old[3] - box[3]) <= 12: return False
    return point(box, last[0], last[1], last[2])
