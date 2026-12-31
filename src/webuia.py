"""Web pages without the extension (0.44.0): Chrome 138+ and Edge give Windows their own description of a page (UI Automation),
so Arvox reads and presses web pages through it when its browser extension is not there. Agreed by all four reviewers.

This module adds what the extension had and the Windows reading did not:
- the same deny list: bank, UPI, payment, broker and password-manager pages are never read, checked on the address bar and on
  every web document in the window (frames included, from the address each one reports);
- the page's address is bound to the reading: an action is refused when the tab moved to another address since it was read;
- a control is found again only when it is clearly the same one (same kind, name and, when it has one, the page's own id);
  two equal ones at similar places are a question, never a guess.
Pressing in a browser tries the control's own Invoke first (no mouse), after checking that nothing covers it."""
import re

from ai import Problem

DENY = re.compile(r"(^|\.)(onlinesbi\.sbi|sbi\.co\.in|sbi|hdfcbank\.com|hdfc\.bank\.in|icicibank\.com|axisbank\.com|axis\.bank\.in|kotak\.com|kotak\.bank\.in|pnbindia\.in|"
                  r"bankofbaroda\.in|unionbankofindia\.co\.in|canarabank\.com|yesbank\.in|idfcfirstbank\.com|indusind\.com|aubank\.in|federalbank\.co\.in|bank\.in|"
                  r"paytm\.com|paytmbank\.com|phonepe\.com|paypal\.com|razorpay\.com|cashfree\.com|payu\.in|ccavenue\.com|billdesk\.com|stripe\.com|pay\.google\.com|"
                  r"npci\.org\.in|zerodha\.com|groww\.in|upstox\.com|angelone\.in|1password\.com|lastpass\.com|bitwarden\.com|dashlane\.com|keepersecurity\.com|"
                  r"nordpass\.com|proton\.me|accounts\.google\.com|login\.microsoftonline\.com|login\.live\.com|passwords\.google\.com)$", re.I)
REFUSED = "Bank, payment and password pages are never read"


def host_of(address):
    """The site of an address as the bar shows it ("hdfcbank.com/login", "https://x.y/z", "blob:https://x.y/..."), or ""."""
    from urllib.parse import urlsplit
    a = (address or "").strip().lower()
    if not a or " " in a: return ""                                           # a search typed in the bar, not an address
    for inner in ("blob:", "filesystem:", "view-source:"):
        if a.startswith(inner): a = a[len(inner):]
    if not re.match(r"^[a-z][a-z0-9+.-]*://", a): a = "https://" + a
    try: host = urlsplit(a).hostname or ""
    except ValueError: return ""
    return host if "." in host else ""


def denied(address):
    """True for a page Arvox never reads. A page saved on the disk (file://) counts when its name carries such a site."""
    a = (address or "").strip().lower()
    if a.startswith("file:"):
        from urllib.parse import unquote
        return any(DENY.search(part) for part in re.split(r"[\\/_ ]+", unquote(a)) if "." in part for part in [re.sub(r"\.(?:html?|mhtml?|pdf|htm)$", "", part)])
    return bool(DENY.search(host_of(address)))


def addresses(rows):
    """The address bar's address, then every web document's own address (a page and its frames)."""
    import look
    out = [t.value for t in rows if look.is_address(t) and t.value]
    out += [u for t in rows for u in [getattr(t, "url_doc", "")] if u]
    return out


def check(page, program):
    """Raises Problem when the browser page in front is one Arvox never reads. Marks every row with the page's address."""
    import screen
    if program not in screen.BROWSERS: return page
    found = addresses(page.rows) + list(getattr(page, "docs", []) or [])
    if any(denied(a) for a in found): raise Problem(REFUSED, "bad")
    url = address_now(page.rows)
    page.url = url
    for t in page.rows: t.url = url
    return page


def address_now(rows):
    """The address the browser shows now: its own bar, when exactly one bar holds an address. "" otherwise (full screen, two
    bars that disagree): an action then waits, because a frame's address must never stand in for the page's."""
    import look
    bars = {t.value for t in rows if look.is_address(t) and t.value}
    if len(bars) != 1: return ""
    bar = next(iter(bars))
    return bar if host_of(bar) or bar.lower().startswith("file:") else ""


def plain(address):
    """An address as (site, port, path and query, route) without what the bar adds or hides: "https://www.x.in/a/" and
    "x.in/a" are the same page; a #jump is the same page, a "#/route" is another."""
    from urllib.parse import urlsplit
    a = (address or "").strip()
    for inner in ("blob:", "view-source:"):
        if a.lower().startswith(inner): a = a[len(inner):]
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", a): a = "https://" + a
    try:
        u = urlsplit(a); host = (u.hostname or "").lower(); port = u.port
    except ValueError: return a.lower()
    try: host = host.encode("idna").decode("ascii")
    except UnicodeError: pass
    host = host[4:] if host.startswith("www.") else host
    port = "" if port in (None, 80, 443) else str(port)
    route = u.fragment if re.match(r"[/!]", u.fragment or "") else ""
    return (host, port, (u.path or "/").rstrip("/") + ("?" + u.query if u.query else ""), route)


def same_page(thing, rows):
    """True only when the browser still shows the address the row was read on (the bar may add or drop https://, www. and a
    #jump). Unknown then or now is False: an action is never done on a page whose address cannot be confirmed."""
    then, now = getattr(thing, "url", ""), address_now(rows)
    return bool(then and now) and plain(now) == plain(then)


def pick(thing, found):
    """The control that is clearly the same one as the old row, from a fresh reading of its window; None when there is none or two
    equal ones are about as close (then the page has to be read again, never guessed)."""
    far = lambda t: abs(t.box[0] - thing.box[0]) + abs(t.box[1] - thing.box[1])
    aid = getattr(thing, "aid", "")
    if aid:
        same = [t for t in found if getattr(t, "aid", "") == aid]
        if same: found = same
        elif len(found) == 1 and far(found[0]) <= 40: return found[0]          # pages that renumber their ids on every change: the only one, where it was
        elif any(getattr(t, "aid", "") for t in found): return None          # it had its own id, and of several none has it now
    if not found: return None
    ranked = sorted(found, key=far)
    if len(ranked) > 1 and far(ranked[0]) > 40 and far(ranked[1]) - far(ranked[0]) < 40: return None        # moved, and another like it is just as near
    return ranked[0]


def press(eyes, t, program):
    """Presses a web control with its own Invoke when it has one and nothing covers it. True when done, False to use the mouse.
    Raises Problem("...", "again") when something covers it."""
    import look, screen
    if program not in screen.BROWSERS or t.secret or t.kind not in ("button", "link", "menu item", "tab", "tree item"): return False
    x, y = t.middle()
    seen = look.verdict(eyes, t, x, y)
    if seen == "other": raise Problem("something covers it", "again")
    if seen != "ok" or not itself_at(eyes, t, x, y): return False            # not clearly this control there: the mouse path scrolls and aims, checked again
    return bool(eyes.invoke(t))


def itself_at(eyes, t, x, y):
    """True only when Windows says the control at (x, y) is this very control or a part inside it (its text, its icon):
    the same element by Windows' own comparison, walking up at most four parents. False whenever it cannot tell."""
    import ctypes, look
    try:
        el = eyes.get(eyes.auto, 7, look.w.POINT(int(x), int(y)))             # ElementFromPoint
        walker = eyes.get(eyes.auto, 16)                                      # the raw view walker
        for _ in range(5):
            if not el: return False
            same = ctypes.c_int(0)
            if not eyes.call(eyes.auto, 3, el, t.press, ctypes.byref(same)) and same.value: return True          # CompareElements
            el = eyes.get(walker, 3, el) if walker else None                  # GetParentElement
        return False
    except Exception:
        return False
