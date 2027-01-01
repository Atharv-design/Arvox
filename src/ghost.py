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
frame = None           # the app's Frame: an orange glow round the window Arvox works in, and a "Arvox is working here" tab (0.47.0)
target = 0             # the window Arvox is working in now (its handle), followed by the frame
owner = 0              # the Arvox browser's window while a job works in it (nocaweb.py), else 0: the window in front
busy = False           # a job is running: the pointer stays on the screen between steps, as Claude's does
SHORT = {"press": "Clicking", "double": "Opening", "right": "Right-clicking", "switch": "Switching", "type": "Typing", "enter": "Typing",
         "hover": "Pointing", "drag": "Dragging", "download": "Downloading", "upload": "Choosing a file", "keys": "Pressing keys",
         "key": "Pressing key", "scroll": "Scrolling", "open": "Opening", "site": "Opening", "note": "Noting"}
seq = 0                # each point() has its own number: a late one is never drawn over a newer action


def point(box, do, name="", step=0, most=.35):
    """Shows where Arvox is going and what it will do, and returns once Qt has really drawn it and the glide is over (at most
    `most` seconds of waiting for Qt; a busy Qt means the action goes on without the pointer). Never raises."""
    global shown_at, seq
    if not on or post is None: return False
    global last
    text = caption(do, name, step); last = (do, name, step, tuple(box) if box else None)
    global target
    try:
        import screen
        if screen.WIN: target = owner or screen.current() or target            # the frame goes round the window this step works in (the Arvox browser's, when it works there)
    except Exception: pass
    if box: dodge(box)
    with lock: seq += 1; mine = seq
    drawn = threading.Event(); asked = time.time()
    def show():
        try:
            if frame is not None and busy: frame.quiet(False)
            if widget is not None and mine == seq and time.time() - asked < most: widget.go(tuple(box) if box else None, text, SHORT.get(do, "")); widget.repaint()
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
            if frame is not None: frame.quiet(True)                         # the tab too: it is never in a picture Arvox compares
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


# ---------------------------------------------------------------- working like Claude: frame, tab, resting pointer (0.47.0)
def dodge(box):
    """The tab never covers what Arvox is about to press: if the control is under it, the tab moves to the window's bottom edge
    first (and the press call's own check at that point then sees the control, never Arvox's tab)."""
    f = frame
    if f is None or post is None: return
    try:
        r = f.tab_rect()
        if r and box[0] < r[2] and r[0] < box[2] and box[1] < r[3] and r[1] < box[3]:
            done = threading.Event()
            def move():
                try: f.flip()
                finally: done.set()
            post(move); done.wait(.3)
    except Exception: pass


def mine():
    """Rectangles on the screen (physical pixels) drawn by Arvox itself: its tab and its pointer's label. Words and shapes read
    from a picture inside them are never taken for controls of the window (vision.py)."""
    out = []
    try:
        if frame is not None:
            r = frame.tab_rect()
            if r: out.append(r)
        if widget is not None:
            r = widget.label_rect()
            if r: out.append(r)
    except Exception: pass
    return out


def working(on_=True, waiting=False, paused=False):
    """A job started, goes on, waits for the person, or ended: the frame and the tab follow. Never raises."""
    global busy, target
    busy = bool(on_) and on
    if not busy: target = 0; owner_reset()                                 # the next job finds its own window
    elif not target:
        try:
            import screen
            if screen.WIN: target = screen.current() or 0
        except Exception: pass
    if post is None or frame is None: return
    def set_():
        try:
            if busy: frame.start(target, waiting, paused)
            else:
                frame.stop()
                if widget is not None: widget.clear()
        except Exception: pass
    try: post(set_)
    except Exception: pass


def owner_reset():
    global owner
    owner = 0


def rest(words="Thinking"):
    """Between steps the pointer stays where it was, with a short word beside it ("Thinking"), instead of disappearing."""
    if not on or not busy or post is None or widget is None: return
    def show():
        try:
            if frame is not None: frame.quiet(False)
            widget.rest(words)
        except Exception: pass
    try: post(show)
    except Exception: pass
