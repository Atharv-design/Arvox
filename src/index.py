"""What Arvox knows about this PC: apps, files, folders and downloads. Three parts that never act for each other:
- Discovery reads only (os.scandir, os.stat, the registry for reading, Windows' own virus scanner with remediation off). It never runs, moves,
  renames or deletes anything, never changes a setting, and makes no network request.
- Memory keeps what discovery saw in one SQLite file in the user's data folder, updated a little at a time, with a backup, schema
  migrations and recovery. Updates of Arvox never touch it; only the user can delete it.
- Search answers from memory and checks every path on disk before it is reported."""
import json
import os
import re
import shutil
import sqlite3
import string
import subprocess
import threading
import time
import zlib

SCHEMA = 4
LIMIT_MB = 500
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "Arvox", "memory")
SKIP = {"node_modules", ".git", "__pycache__", "$recycle.bin", "system volume information", "windows", "winsxs", "$windows.~bt", "$windows.~ws", "recovery",
        "programdata", "perflogs", "msocache", ".venv", "venv", "site-packages", ".cache", "cache", "temp", "tmp", "inetcache", "crashdumps"}
PARTIAL = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp")
RUNNABLE = (".exe", ".msi", ".msix", ".msixbundle", ".appx", ".appxbundle", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar", ".scr", ".com", ".lnk", ".hta")
CHECKED = RUNNABLE + (".zip", ".rar", ".7z", ".iso", ".docm", ".xlsm", ".pptm", ".dll")
KIND = {"document": (".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"), "image": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".svg"),
        "video": (".mp4", ".mkv", ".mov", ".avi", ".webm"), "audio": (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"), "archive": (".zip", ".rar", ".7z", ".tar", ".gz", ".iso"),
        "program": RUNNABLE, "code": (".py", ".js", ".ts", ".html", ".css", ".java", ".c", ".cpp", ".json", ".ipynb")}


def kind_of(ext): return next((k for k, v in KIND.items() if ext in v), "other")


def clean(text): return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


# ---------------------------------------------------------------- memory
class Memory:
    """The SQLite file, its schema, migrations, backups, recovery, size and compression."""
    def __init__(self, folder=FOLDER):
        self.folder = folder; self.path = os.path.join(folder, "arvox.db"); self.lock = threading.RLock()
        os.makedirs(folder, exist_ok=True)
        self.guard()
        self.db = self.open()

    def guard(self):
        """Once per folder: Windows encryption (EFS) where the edition has it, and only this Windows account may open the folder."""
        mark = os.path.join(self.folder, "protected.json")
        if os.path.exists(mark): return
        import vault
        done = vault.protect_folder(self.folder)
        try:
            with open(mark, "w", encoding="utf-8") as f: json.dump({**done, "at": time.time()}, f)
        except OSError: pass

    def protection(self):
        try:
            with open(os.path.join(self.folder, "protected.json"), encoding="utf-8") as f: return json.load(f)
        except (OSError, ValueError): return {}

    def open(self):
        try:
            db = sqlite3.connect(self.path, check_same_thread=False)
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok": raise sqlite3.DatabaseError("damaged")
        except sqlite3.DatabaseError:
            db = self.recover()
        db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA synchronous=NORMAL")
        self.migrate(db); return db

    def recover(self):
        """A damaged memory file is set aside (never deleted) and the last backup is used."""
        try: os.replace(self.path, self.path + f".damaged-{int(time.time())}")
        except OSError: pass
        backup = os.path.join(self.folder, "arvox.backup.db")
        if os.path.exists(backup):
            import vault
            try:
                with open(self.path, "wb") as f: f.write(vault.read_sealed(backup))              # the backup is sealed; an old plain one also works
            except OSError: shutil.copy2(backup, self.path)
        return sqlite3.connect(self.path, check_same_thread=False)

    def migrate(self, db):
        db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        row = db.execute("SELECT value FROM meta WHERE key='schema'").fetchone(); have = int(row[0]) if row else 0
        if have and have < SCHEMA:
            db.commit(); shutil.copy2(self.path, os.path.join(self.folder, f"arvox.before-v{SCHEMA}.db"))          # a copy before every change of shape
        if have < 1:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS apps (name TEXT, source TEXT, path TEXT, location TEXT, version TEXT, seen REAL, gone REAL, PRIMARY KEY (name, source));
            CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, name TEXT, ext TEXT, dir TEXT, size INTEGER, mtime REAL, kind TEXT, seen REAL);
            CREATE INDEX IF NOT EXISTS files_dir ON files(dir); CREATE INDEX IF NOT EXISTS files_name ON files(name);
            CREATE TABLE IF NOT EXISTS dirs (path TEXT PRIMARY KEY, parent TEXT, mtime REAL, scanned REAL);
            CREATE INDEX IF NOT EXISTS dirs_parent ON dirs(parent);
            CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, kind TEXT, path TEXT, detail TEXT);""")
        if have < 2:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS downloads (path TEXT PRIMARY KEY, name TEXT, state TEXT, size INTEGER, verdict TEXT, reasons TEXT, origin TEXT, app TEXT, seen REAL, done REAL);
            CREATE TABLE IF NOT EXISTS archive (id INTEGER PRIMARY KEY AUTOINCREMENT, made REAL, rows INTEGER, data BLOB);""")
        if have < 3:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS appdata (path TEXT PRIMARY KEY, app TEXT, place TEXT, seen REAL);
            CREATE TABLE IF NOT EXISTS assoc (ext TEXT PRIMARY KEY, progid TEXT, command TEXT, app TEXT, seen REAL);
            CREATE TABLE IF NOT EXISTS bookmarks (url TEXT, name TEXT, browser TEXT, folder TEXT, seen REAL, PRIMARY KEY (url, browser));""")
        if have < 4:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS appfiles (path TEXT PRIMARY KEY, app TEXT, kind TEXT, size INTEGER, mtime REAL, seen REAL);
            CREATE TABLE IF NOT EXISTS volumes (id TEXT PRIMARY KEY, letters TEXT, label TEXT, fs TEXT, total INTEGER, free INTEGER, seen REAL);
            CREATE TABLE IF NOT EXISTS history (url TEXT, title TEXT, browser TEXT, visited REAL, PRIMARY KEY (url, browser));
            CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, kind TEXT, intent TEXT, note TEXT, result TEXT);""")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(SCHEMA),)); db.commit()

    def q(self, sql, args=()):
        with self.lock: return self.db.execute(sql, args).fetchall()

    def do(self, sql, args=(), many=False):
        with self.lock:
            (self.db.executemany if many else self.db.execute)(sql, args); self.db.commit()

    def event(self, kind, path, detail=""): self.do("INSERT INTO events (at, kind, path, detail) VALUES (?,?,?,?)", (time.time(), kind, path, detail))

    def backup(self):
        """A copy of the memory, at most once a day, made with SQLite's own backup so it is never half written."""
        target = os.path.join(self.folder, "arvox.backup.db")
        if os.path.exists(target) and time.time() - os.path.getmtime(target) < 86400: return False
        import vault
        with self.lock:
            tmp = target + ".new"; out = sqlite3.connect(tmp); self.db.backup(out); out.close()
            with open(tmp, "rb") as f: data = f.read()
            os.remove(tmp); vault.write_sealed(target, data)                                   # only this Windows account on this PC can open the backup
        return True

    def size_mb(self):
        return sum(os.path.getsize(os.path.join(self.folder, f)) for f in os.listdir(self.folder) if f.startswith("arvox.db")) / 1048576

    def counts(self): return {t: self.q(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("apps", "files", "dirs", "downloads", "events", "appdata", "assoc", "bookmarks", "appfiles", "volumes", "history", "tasks")}

    def compress(self, older_days=30):
        """Packs events older than a month into one compressed record and makes the file smaller. Nothing is lost: the counts are checked
        before and after, the packed events can be read back, and SQLite checks the file."""
        with self.lock: self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        before = self.counts(); before_mb = self.size_mb(); cut = time.time() - older_days * 86400
        with self.lock:
            old = self.db.execute("SELECT id, at, kind, path, detail FROM events WHERE at < ?", (cut,)).fetchall()
            if old:
                blob = zlib.compress(json.dumps(old).encode(), 9)
                self.db.execute("INSERT INTO archive (made, rows, data) VALUES (?,?,?)", (time.time(), len(old), blob))
                self.db.execute("DELETE FROM events WHERE at < ?", (cut,)); self.db.commit()
            self.db.execute("VACUUM"); self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            ok = self.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        after = self.counts(); packed = sum(r for (r,) in self.q("SELECT rows FROM archive"))
        same = all(after[t] == before[t] for t in ("apps", "files", "dirs", "downloads", "appdata", "assoc", "bookmarks", "appfiles", "volumes", "history", "tasks")) and after["events"] + len(old) == before["events"]
        return {"ok": ok and same, "packed": len(old), "before_mb": round(before_mb, 2), "after_mb": round(self.size_mb(), 2), "archived_total": packed}

    def savings(self):
        """What compressing would save, roughly, before the user decides."""
        old = self.q("SELECT COALESCE(SUM(LENGTH(path) + LENGTH(detail) + 40), 0) FROM events WHERE at < ?", (time.time() - 30 * 86400,))[0][0]
        free = self.q("PRAGMA freelist_count")[0][0] * self.q("PRAGMA page_size")[0][0]
        return round((old * .8 + free) / 1048576, 2)

    def task(self, kind, intent, note, result):
        """What Arvox did, in its own short words (never what the user said), for "aaj kya kya kiya"."""
        self.do("INSERT INTO tasks (at, kind, intent, note, result) VALUES (?,?,?,?,?)", (time.time(), kind, intent, (note or "")[:120], result))

    def preferences(self, cfg):
        """A copy of the user's choices in memory, so they travel with it. Keys are never in it: they live in Windows' own vault."""
        keep = {k: v for k, v in cfg.items() if isinstance(v, (str, int, float, bool, list)) and not re.search(r"(^|_)(key|keys|token|secret|password)s?$", k.lower())}
        self.do("INSERT OR REPLACE INTO meta VALUES ('preferences', ?)", (json.dumps(keep, ensure_ascii=False)[:20000],))

    def forget(self):
        """Deletes the memory and its backups: they go to the trash for 7 days, then they are gone for good. Only ever called after the user said yes
        (and, with the lock on, after Windows Hello or the PIN). Returns the trash folder."""
        import vault
        with self.lock:
            self.db.close()
            box = vault.to_trash(self.folder, [f for f in os.listdir(self.folder) if f.startswith("arvox.")])
            self.db = self.open()
        return box

    def restore(self):
        """Brings back the memory deleted in the last 7 days. Returns how many files came back (0 when there is none)."""
        import vault
        box = vault.latest_trash(self.folder)
        if not box: return 0
        with self.lock:
            self.db.close()
            for f in os.listdir(self.folder):
                if f.startswith("arvox.") and not os.path.isdir(os.path.join(self.folder, f)): os.replace(os.path.join(self.folder, f), os.path.join(self.folder, f + ".new-unused"))
            n = vault.from_trash(self.folder, box)
            for f in os.listdir(self.folder):
                if f.endswith(".new-unused"): os.remove(os.path.join(self.folder, f))          # the empty memory made after the delete
            self.db = self.open()
        return n


# ---------------------------------------------------------------- discovery (read only)
def drives():
    """The fixed drives of the PC, the Windows drive first."""
    if os.name != "nt": return ["/"]
    import ctypes
    mask, out = ctypes.windll.kernel32.GetLogicalDrives(), []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask >> i & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") in (2, 3) and os.path.isdir(f"{letter}:\\"): out.append(f"{letter}:\\")          # fixed drives, and USB drives that are plugged in
    system = os.environ.get("SystemDrive", "C:") + "\\"
    return sorted(out, key=lambda d: d.upper() != system.upper())


def roots():
    """Where files are looked for: the user's own folders on the Windows drive, and every other fixed drive whole."""
    home = os.path.expanduser("~"); system = (os.environ.get("SystemDrive", "C:") + "\\").upper()
    out = [home] + [d for d in drives() if d.upper() != system and os.name == "nt"]
    return [r for r in out if os.path.isdir(r)]


def skip(path, name):
    n = name.lower()
    if n in SKIP or n.startswith("."): return True
    if n == "appdata": return True                                                        # apps' private data: its folders are known from the app records instead
    return False


class Discovery:
    """Reads the PC. Every call here is read-only."""
    def __init__(self, memory, roots_=None, pause=.002):
        self.m = memory; self.auto = roots_ is None; self.roots = roots_ or roots(); self.pause = pause; self.stop = threading.Event(); self.gone_dirs, self.new_dirs = {}, []

    def scan(self, root=None, depth=14):
        """Walks the folders, but lists only those that changed since the last look: a folder that did not change keeps its files in memory."""
        stats = {"dirs": 0, "listed": 0, "new": 0, "gone": 0, "moved": 0}; self.gone_dirs, self.new_dirs = {}, []
        for r in ([root] if root else (roots() if self.auto else self.roots)): self.walk(r, None, depth, stats)
        for new in self.new_dirs:                                                           # a folder that left one place and came to another: moved, not gone
            key = (os.path.basename(new).lower(), self.m.q("SELECT COUNT(*) FROM files WHERE dir=?", (new,))[0][0])
            old = self.gone_dirs.pop(key, None)
            if old:
                stats["moved"] += 1; self.m.do("DELETE FROM events WHERE kind='folder gone' AND path=? AND at > ?", (old, time.time() - 3600)); self.m.event("folder moved", new, old)
        return stats

    def walk(self, path, parent, depth, stats):
        if self.stop.is_set() or depth < 0: return
        try: mtime = os.stat(path).st_mtime
        except OSError: return                                                                # protected or gone: never forced
        stats["dirs"] += 1
        row = self.m.q("SELECT mtime FROM dirs WHERE path=?", (path,))
        if row and row[0][0] == mtime:
            children = [p for (p,) in self.m.q("SELECT path FROM dirs WHERE parent=?", (path,))]
        else:
            children = self.list(path, stats); self.m.do("INSERT OR REPLACE INTO dirs VALUES (?,?,?,?)", (path, parent, mtime, time.time()))
        for c in children:
            self.walk(c, path, depth - 1, stats)
            if self.pause: time.sleep(self.pause)                                                # gentle on a working PC

    def list(self, path, stats):
        stats["listed"] += 1; files, dirs = {}, []; known = bool(self.m.q("SELECT 1 FROM dirs WHERE path=?", (path,)))
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        if e.is_symlink(): continue
                        if e.is_dir(follow_symlinks=False):
                            if not skip(e.path, e.name): dirs.append(e.path)
                        else:
                            s = e.stat(follow_symlinks=False); ext = os.path.splitext(e.name)[1].lower()
                            files[e.path] = (e.path, e.name, ext, path, s.st_size, s.st_mtime, kind_of(ext), time.time())
                    except OSError: continue
        except OSError: return []
        old = {p: (size, mt) for p, size, mt in self.m.q("SELECT path, size, mtime FROM files WHERE dir=?", (path,))}
        gone = [p for p in old if p not in files]; new = [p for p in files if p not in old]
        self.m.do("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?)", list(files.values()), many=True)
        if gone: self.m.do("DELETE FROM files WHERE path=?", [(p,) for p in gone], many=True)
        before_dirs = {p for (p,) in self.m.q("SELECT path FROM dirs WHERE parent=?", (path,))}
        if known: self.new_dirs += [d for d in dirs if d not in before_dirs]                       # the first look at a folder is not a change
        for d in before_dirs - set(dirs):                                                       # a folder that went away, with all inside it
            self.gone_dirs[(os.path.basename(d).lower(), self.m.q("SELECT COUNT(*) FROM files WHERE dir=?", (d,))[0][0])] = d
            self.m.do("DELETE FROM files WHERE dir=? OR dir LIKE ?", (d, d + os.sep + "%")); self.m.do("DELETE FROM dirs WHERE path=? OR path LIKE ?", (d, d + os.sep + "%"))
            self.m.event("folder gone", d)
        if known:                                                                                # the first look is not a change
            moved = {}
            for g in gone:
                twin = next((n for n in new if files[n][4] == old[g][0] and files[n][1] == os.path.basename(g)), None) or next((n for n in new if files[n][4] == old[g][0] and abs(files[n][5] - old[g][1]) < 2), None)
                if twin: moved[g] = twin
            for g, n in moved.items(): self.m.event("renamed", n, g)
            for g in gone:
                if g not in moved: self.m.event("deleted", g)
            for n in new:
                if n not in moved.values(): self.m.event("created", n)
        stats["new"] += len(new); stats["gone"] += len(gone)
        return dirs

    def apps(self):
        """Installed apps from the Start menu, the list of installed programs in the registry, and Store apps. Read only."""
        found = []
        try:
            import commands
            for name, link in commands.start_menu().items(): found.append((name, "start", link, os.path.dirname(link), ""))
        except Exception: pass
        if os.name == "nt":
            import winreg
            for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"), (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                              (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")):
                try: top = winreg.OpenKey(hive, key, 0, winreg.KEY_READ)
                except OSError: continue
                for i in range(winreg.QueryInfoKey(top)[0]):
                    try:
                        sub = winreg.OpenKey(top, winreg.EnumKey(top, i), 0, winreg.KEY_READ)
                        get = lambda n: (lambda v: str(v[0]) if v else "")(_value(winreg, sub, n))
                        name = get("DisplayName")
                        if name and not get("SystemComponent") == "1": found.append((name, "installed", get("DisplayIcon").split(",")[0].strip('"'), get("InstallLocation"), get("DisplayVersion")))
                    except OSError: continue
            try:
                import commands
                for name, aumid in commands.store_apps().items(): found.append((name, "store", aumid, "", ""))
            except Exception: pass
        now = time.time(); known = {(n, s) for n, s in self.m.q("SELECT name, source FROM apps WHERE gone IS NULL")}
        seen = {(f[0], f[1]) for f in found}
        new = [f for f in found if (f[0], f[1]) not in known]
        self.m.do("INSERT INTO apps VALUES (?,?,?,?,?,?,NULL) ON CONFLICT(name, source) DO UPDATE SET path=excluded.path, location=excluded.location, version=excluded.version, seen=excluded.seen, gone=NULL",
                  [(n, s, p, l, v, now) for n, s, p, l, v in found], many=True)
        gone = [k for k in known if k not in seen]
        if gone: self.m.do("UPDATE apps SET gone=? WHERE name=? AND source=?", [(now, n, s) for n, s in gone], many=True)
        if known:
            for f in new: self.m.event("installed", f[3] or f[2], f[0])
            for n, s in gone: self.m.event("uninstalled", "", n)
        return {"apps": len(seen), "new": [f[0] for f in new] if known else [], "gone": [n for n, _ in gone]}


    def app_data(self):
        """The folders where apps keep their data: only the names of the folders right inside AppData, never what is in them."""
        places = [(os.environ.get("APPDATA", ""), "Roaming"), (os.environ.get("LOCALAPPDATA", ""), "Local"), (os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"), "Programs")]
        apps = [(n, set(clean(n).split())) for (n,) in self.m.q("SELECT DISTINCT name FROM apps WHERE gone IS NULL")]
        found = []
        for base, place in places:
            if not base or not os.path.isdir(base): continue
            try: names = [e.name for e in os.scandir(base) if e.is_dir(follow_symlinks=False)]
            except OSError: continue
            for name in names:
                words = set(clean(name).split()); app = ""
                if words: app = next((n for n, w in apps if words <= w or (len(words) == 1 and next(iter(words)) in w and len(next(iter(words))) > 3)), "")
                found.append((os.path.join(base, name), app, place, time.time()))
        self.m.do("INSERT OR REPLACE INTO appdata VALUES (?,?,?,?)", found, many=True)
        return len(found)

    def associations(self, exts=(".pdf", ".docx", ".doc", ".xlsx", ".csv", ".pptx", ".txt", ".jpg", ".jpeg", ".png", ".gif", ".mp4", ".mkv", ".mp3", ".wav", ".zip", ".rar", ".html", ".py", ".json", ".md", ".svg", ".webp")):
        """Which app opens each kind of file, as Windows' own settings say. Read only."""
        if os.name != "nt": return 0
        import winreg
        rows = []
        for ext in exts:
            progid = ""
            try:
                k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\UserChoice", 0, winreg.KEY_READ); progid = str(winreg.QueryValueEx(k, "ProgId")[0])
            except OSError:
                try: progid = str(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, ext))
                except OSError: progid = ""
            if not progid: continue
            try: command = str(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command"))
            except OSError: command = ""
            exe = (re.match(r'\s*"([^"]+)"', command) or re.match(r"\s*(\S+)", command)); exe = exe.group(1) if exe else ""
            app = self.app_for(exe, progid)
            rows.append((ext, progid, command, app, time.time()))
        self.m.do("INSERT OR REPLACE INTO assoc VALUES (?,?,?,?,?)", rows, many=True)
        return len(rows)

    def app_for(self, exe, progid):
        """The installed app behind a program path or a ProgId."""
        low = exe.lower()
        for n, l in self.m.q("SELECT name, location FROM apps WHERE gone IS NULL AND location != ''"):
            if l and low.startswith(l.lower().rstrip("\\/")): return n
        stem = clean(os.path.splitext(os.path.basename(exe))[0] or progid.split(".")[0])
        hit = self.m.q("SELECT name FROM apps WHERE gone IS NULL AND lower(name) LIKE ? LIMIT 1", (f"%{stem.split()[0] if stem else '#'}%",))
        return hit[0][0] if hit else (stem.title() if stem else progid)

    def bookmarks(self):
        """Bookmarks of Chrome, Edge and Brave: only their names and addresses, only when the user allowed it. History, passwords and cookies are never read."""
        local = os.environ.get("LOCALAPPDATA", ""); rows = []
        for browser, parts in (("Chrome", ("Google", "Chrome")), ("Edge", ("Microsoft", "Edge")), ("Brave", ("BraveSoftware", "Brave-Browser"))):
            p = os.path.join(local, *parts, "User Data", "Default", "Bookmarks")
            try:
                with open(p, encoding="utf-8") as f: data = json.load(f)
            except (OSError, ValueError): continue
            def walk(node, folder):
                if node.get("type") == "url" and str(node.get("url", "")).startswith(("http://", "https://")): rows.append((node["url"], node.get("name", ""), browser, folder, time.time()))
                for c in node.get("children", []) or []: walk(c, node.get("name", folder) if node.get("type") == "folder" else folder)
            for root in (data.get("roots") or {}).values():
                if isinstance(root, dict): walk(root, root.get("name", ""))
        self.m.do("DELETE FROM bookmarks"); self.m.do("INSERT OR REPLACE INTO bookmarks VALUES (?,?,?,?,?)", rows, many=True)
        return len(rows)


def program_files(memory, depth=2, cap=20000):
    """The programs in each app's own install folder, and the settings files in its install and data folders: names and places only, never what is inside."""
    places = [(l, n) for n, l in memory.q("SELECT name, location FROM apps WHERE gone IS NULL AND location != ''") if os.path.isdir(l)]
    places += [(p, a) for p, a in memory.q("SELECT path, app FROM appdata") if os.path.isdir(p)]
    rows, now = [], time.time()
    for base, app in places:
        stack = [(base, 0)]
        while stack and len(rows) < cap:
            here, deep = stack.pop()
            try: entries = list(os.scandir(here))
            except OSError: continue
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if deep < depth and e.name.lower() not in SKIP: stack.append((e.path, deep + 1))
                        continue
                    ext = os.path.splitext(e.name)[1].lower()
                    kind = "program" if ext == ".exe" and deep <= 1 else "settings" if ext in CONFIG else ""
                    if kind:
                        s = e.stat(follow_symlinks=False)
                        if s.st_size < 5 * 1048576: rows.append((e.path, app, kind, s.st_size, s.st_mtime, now))
                except OSError: continue
    memory.do("DELETE FROM appfiles"); memory.do("INSERT OR REPLACE INTO appfiles VALUES (?,?,?,?,?,?)", rows, many=True)
    return len(rows)


def history(memory, days=90):
    """Browser history of Chrome, Edge, Brave and Firefox: page titles, addresses and times of the last 90 days, only when the user allowed it.
    A copy of each history file is read, so the browser is never disturbed. Passwords, cookies and form data are never read."""
    import tempfile
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", ""); rows = []; since = time.time() - days * 86400
    sources = [(b, os.path.join(local, *parts, "User Data", "Default", "History"), "chromium") for b, parts in (("Chrome", ("Google", "Chrome")), ("Edge", ("Microsoft", "Edge")), ("Brave", ("BraveSoftware", "Brave-Browser")))]
    try: sources += [("Firefox", os.path.join(p.path, "places.sqlite"), "firefox") for p in os.scandir(os.path.join(roaming, "Mozilla", "Firefox", "Profiles"))]
    except OSError: pass
    for browser, path, kind in sources:
        if not os.path.exists(path): continue
        tmp = os.path.join(tempfile.gettempdir(), f"arvox-history-{os.getpid()}.db")
        try:
            shutil.copy2(path, tmp); db = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
            if kind == "chromium":
                got = db.execute("SELECT url, title, last_visit_time / 1000000.0 - 11644473600 FROM urls WHERE last_visit_time / 1000000.0 - 11644473600 > ? ORDER BY last_visit_time DESC LIMIT 5000", (since,)).fetchall()
            else:
                got = db.execute("SELECT url, title, last_visit_date / 1000000.0 FROM moz_places WHERE last_visit_date / 1000000.0 > ? ORDER BY last_visit_date DESC LIMIT 5000", (since,)).fetchall()
            db.close(); rows += [(u, t or "", browser, v) for u, t, v in got if str(u).startswith(("http://", "https://"))]
        except (OSError, sqlite3.DatabaseError): pass
        finally:
            try: os.remove(tmp)
            except OSError: pass
    memory.do("DELETE FROM history"); memory.do("INSERT OR REPLACE INTO history VALUES (?,?,?,?)", rows, many=True)
    return len(rows)


def find_history(memory, words, limit=8):
    """Pages from the history that match the words (and "kal", "aaj"), newest first."""
    t = clean(words); args, sql = [], ["1"]
    midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    if re.search(r"\b(aaj|today)\b", t): sql.append("visited >= ?"); args.append(midnight)
    elif re.search(r"\b(kal|yesterday)\b", t): sql.append("visited >= ? AND visited < ?"); args += [midnight - 86400, midnight]
    elif re.search(r"\b(is hafte|this week)\b", t): sql.append("visited > ?"); args.append(time.time() - 7 * 86400)
    for w in [w for w in t.split() if len(w) > 2 and w not in {"history", "kal", "aaj", "today", "yesterday", "dekhi", "dekha", "thi", "tha", "kaunsi", "konsi", "site", "page", "wali", "wala", "dhoondo", "dhundo", "search", "find", "batao", "khola", "kholi", "maine", "open", "kiya", "ki", "hafte"}][:3]:
        sql.append("(lower(title) LIKE ? OR lower(url) LIKE ?)"); args += [f"%{w}%", f"%{w}%"]
    return memory.q(f"SELECT title, url, browser, visited FROM history WHERE {' AND '.join(sql)} ORDER BY visited DESC LIMIT ?", args + [limit])


class Watcher:
    """Windows tells Arvox at once when something changes in a watched folder (ReadDirectoryChangesW), so memory stays current between the
    slow full checks. It only listens; it never opens a file."""
    def __init__(self, folders, changed):
        self.folders, self.changed, self.stop, self.handles = folders, changed, threading.Event(), []

    def start(self):
        if os.name != "nt": return False
        for f in self.folders: threading.Thread(target=self.watch, args=(f,), daemon=True).start()
        return True

    def watch(self, root):
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = ctypes.c_void_p
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        k.ReadDirectoryChangesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
        k.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]; k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.CreateFileW(root, 0x0001, 0x7, None, 3, 0x02000000, None)                 # list the folder; share everything; open existing; folder
        if not h or h == ctypes.c_void_p(-1).value: return
        self.handles.append(h); buf = ctypes.create_string_buffer(65536); got = wintypes.DWORD()
        try:
            while not self.stop.is_set():
                if not k.ReadDirectoryChangesW(h, buf, len(buf), True, 0x1 | 0x2 | 0x8 | 0x10, ctypes.byref(got), None, None): break
                at, raw = 0, buf.raw[:got.value]
                while raw and at < len(raw):
                    nxt, action, size = int.from_bytes(raw[at:at + 4], "little"), int.from_bytes(raw[at + 4:at + 8], "little"), int.from_bytes(raw[at + 8:at + 12], "little")
                    name = raw[at + 12:at + 12 + size].decode("utf-16-le", "ignore")
                    self.changed(os.path.dirname(os.path.join(root, name)))
                    if not nxt: break
                    at += nxt
        finally: k.CloseHandle(h)

    def close(self):
        self.stop.set()
        try:
            import ctypes
            k = ctypes.WinDLL("kernel32"); k.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            for h in self.handles: k.CancelIoEx(h, None)
        except (OSError, AttributeError): pass


def sandbox(path):
    """Opens Windows Sandbox with the file's folder shared read only and the network off, so the user can open the file there instead of on the PC.
    Only when the user asks. Arvox does not run the file: the user does, inside the sandbox."""
    if os.name != "nt": raise OSError("Windows Sandbox needs Windows")
    exe = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "WindowsSandbox.exe")
    if not os.path.exists(exe): raise FileNotFoundError("Windows Sandbox is not turned on here (it needs Windows Pro or Enterprise)")
    import tempfile
    from xml.sax.saxutils import escape
    wsb = os.path.join(tempfile.gettempdir(), "arvox-check.wsb")
    with open(wsb, "w", encoding="utf-8") as f:
        f.write(f"<Configuration><Networking>Disable</Networking><MappedFolders><MappedFolder><HostFolder>{escape(os.path.dirname(path))}</HostFolder>"
                f"<SandboxFolder>C:\\Users\\WDAGUtilityAccount\\Desktop\\Check</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder></MappedFolders><ClipboardRedirection>Disable</ClipboardRedirection></Configuration>")
    os.startfile(wsb); return wsb


def download_folders():
    """The Downloads folder, and the folder each browser saves downloads in when the user changed it (one setting read, nothing else)."""
    out = [os.path.join(os.path.expanduser("~"), "Downloads")]; local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    for parts in (("Google", "Chrome"), ("Microsoft", "Edge"), ("BraveSoftware", "Brave-Browser")):
        try:
            with open(os.path.join(local, *parts, "User Data", "Default", "Preferences"), encoding="utf-8") as f: d = json.load(f).get("download", {}).get("default_directory", "")
            if d: out.append(d)
        except (OSError, ValueError, AttributeError): pass
    try:
        for prof in os.scandir(os.path.join(roaming, "Mozilla", "Firefox", "Profiles")):
            try:
                with open(os.path.join(prof.path, "prefs.js"), encoding="utf-8", errors="ignore") as f:
                    m = re.search(r'user_pref\("browser\.download\.dir",\s*"([^"]+)"\)', f.read())
                if m: out.append(m.group(1).replace("\\\\", "\\"))
            except OSError: continue
    except OSError: pass
    seen, keep = set(), []
    for p in out:
        if p and os.path.isdir(p) and os.path.normcase(os.path.abspath(p)) not in seen: seen.add(os.path.normcase(os.path.abspath(p))); keep.append(p)
    return keep


def volumes():
    """Every volume of the PC, also those without a drive letter (recovery or system partitions): name, letters, size. Read only."""
    if os.name != "nt": return []
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.FindFirstVolumeW.restype = ctypes.c_void_p; k.FindFirstVolumeW.argtypes = [wintypes.LPWSTR, wintypes.DWORD]
    k.FindNextVolumeW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]; k.FindVolumeClose.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_unicode_buffer(300); h = k.FindFirstVolumeW(buf, 300); out = []
    if not h or h == ctypes.c_void_p(-1).value: return out
    try:
        while True:
            vid = buf.value; names = ctypes.create_unicode_buffer(1024); got = wintypes.DWORD()
            letters = []
            if k.GetVolumePathNamesForVolumeNameW(vid, names, 1024, ctypes.byref(got)): letters = [x for x in names[:got.value].split("\0") if x]
            label, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
            k.GetVolumeInformationW(vid, label, 261, None, None, None, fs, 261)
            free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
            k.GetDiskFreeSpaceExW(vid, ctypes.byref(free), ctypes.byref(total), None)
            out.append((vid, " ".join(letters), label.value, fs.value, total.value, free.value, time.time()))
            if not k.FindNextVolumeW(h, buf, 300): break
    finally: k.FindVolumeClose(h)
    return out


CONFIG = (".ini", ".json", ".cfg", ".conf", ".config", ".xml", ".yaml", ".yml", ".toml", ".settings", ".prefs", ".properties")


def _value(winreg, key, name):
    try: return winreg.QueryValueEx(key, name)
    except OSError: return None


# ---------------------------------------------------------------- downloads
def check_file(path):
    """A downloaded file, looked at without running it: a double extension, its signature, where it came from, and Windows' own virus
    scanner with remediation off (it only reports). Returns (verdict, reasons)."""
    name = os.path.basename(path).lower(); ext = os.path.splitext(name)[1]; reasons = []
    if re.search(r"\.(pdf|docx?|xlsx?|jpe?g|png|mp4|mp3|txt|zip)\.(exe|scr|bat|cmd|js|vbs|com|hta|ps1)$", name): reasons.append("it hides a program behind a document name")
    if posing(path, name): reasons.append("it is a program pretending to be a document")
    if os.name == "nt" and ext in CHECKED:
        if ext in (".exe", ".msi", ".dll", ".ps1", ".msix", ".appx"):
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"(Get-AuthenticodeSignature -LiteralPath '{path}').Status"],
                                     capture_output=True, text=True, timeout=20, creationflags=0x08000000).stdout.strip()
                if out == "HashMismatch": reasons.append("its signature does not match: it was changed after signing")
                elif out in ("NotSigned", "UnknownError"): reasons.append("it is not signed by its maker")
            except (OSError, subprocess.SubprocessError): pass
        scanner = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Windows Defender", "MpCmdRun.exe")
        if os.path.exists(scanner):
            try:
                code = subprocess.run([scanner, "-Scan", "-ScanType", "3", "-File", path, "-DisableRemediation"], capture_output=True, timeout=120, creationflags=0x08000000).returncode
                if code == 2: reasons.append("Windows Security found a threat in it")
            except (OSError, subprocess.SubprocessError): pass
    bad = any(r.startswith(("it hides", "its signature", "Windows Security")) for r in reasons)
    return ("flagged" if bad else "unsigned" if reasons else "clean"), reasons


def posing(path, name=None):
    """True when a file named like a document or a picture starts like a Windows program: the first two bytes are read, nothing else."""
    name = (name or os.path.basename(path)).lower()
    for p in PARTIAL: name = name[:-len(p)] if name.endswith(p) else name
    if os.path.splitext(name)[1] not in KIND["document"] + KIND["image"] + KIND["video"] + KIND["audio"]: return False
    try:
        with open(path, "rb") as f: return f.read(2) == b"MZ"
    except OSError: return False


def origin(path):
    """The site a file came from, as Windows recorded it when it was downloaded."""
    try:
        with open(path + ":Zone.Identifier", encoding="utf-8", errors="ignore") as f: text = f.read()
        m = re.search(r"HostUrl=(\S+)", text); return re.sub(r"^https?://([^/]+).*", r"\1", m.group(1)) if m else ""
    except OSError: return ""


class Downloads:
    """Watches the Downloads folder: a file still arriving, a finished one (checked at once), and the app it installed."""
    def __init__(self, memory, folder=None, check=check_file, tell=lambda kind, words: None):
        self.m = memory; self.folders = [folder] if folder else None; self.check = check; self.tell = tell; self.sizes = {}; self.warned = set()

    def look(self):
        items = []
        for folder in self.folders or download_folders():
            try: items += [e for e in os.scandir(folder) if e.is_file(follow_symlinks=False)]
            except OSError: continue
        now, done = time.time(), []
        known = {p: (s, st) for p, s, st in self.m.q("SELECT path, size, state FROM downloads")}
        for e in items:
            try: size = e.stat().st_size
            except OSError: continue
            name = e.name; low = name.lower()
            if low.endswith(PARTIAL) or size != self.sizes.get(e.path, size) or e.path not in self.sizes:
                state = "partial"
            else: state = "done"
            self.sizes[e.path] = size
            was = known.get(e.path)
            if state == "partial":
                if not was: self.m.do("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?,?,?)", (e.path, name, "partial", size, "", "", "", "", now, None))
                early = self.early(e.path, name, size)                                         # while it is still arriving: what can be told already
                if early: self.tell("flag", f"Careful, {name} is still downloading: {early}")
                continue
            if was and was[1] in ("done", "installed"): continue
            verdict, reasons = self.check(e.path) if low.endswith(CHECKED) else ("clean", [])
            self.m.do("INSERT OR REPLACE INTO downloads VALUES (?,?,?,?,?,?,?,?,?,?)", (e.path, name, "done", size, verdict, json.dumps(reasons), origin(e.path), "", (was and now) or now, now))
            self.m.event("downloaded", e.path, verdict); done.append((name, verdict, reasons))
            if verdict == "flagged": self.tell("flag", f"Careful with {name}: " + "; ".join(reasons))
        for p, (s, st) in known.items():                                                       # a partial file that turned into the finished one
            if st == "partial" and not os.path.exists(p): self.m.do("DELETE FROM downloads WHERE path=? AND state='partial'", (p,))
        return done

    def early(self, path, name, size):
        """A warning while a file is still arriving: a program hidden behind a document name, or one whose first bytes show a program. Told once."""
        if path in self.warned: return ""
        low = name.lower()
        for p in PARTIAL: low = low[:-len(p)] if low.endswith(p) else low
        why = "it hides a program behind a document name" if re.search(r"\.(pdf|docx?|xlsx?|jpe?g|png|mp4|mp3|txt|zip)\.(exe|scr|bat|cmd|js|vbs|com|hta|ps1)$", low) else \
              "it starts like a program but is named like a document" if size >= 2 and posing(path, name) else ""
        if why: self.warned.add(path)
        return why

    def link_installed(self, new_apps):
        """A new app soon after an installer finished downloading: the installer is marked as installed, with the app's name."""
        if not new_apps: return
        row = self.m.q("""SELECT path FROM downloads WHERE state='done' AND verdict != 'flagged' AND done > ? AND (lower(name) LIKE '%.exe' OR lower(name) LIKE '%.msi' OR lower(name) LIKE '%.msix')
                          ORDER BY (lower(name) LIKE '%setup%' OR lower(name) LIKE '%install%') DESC, done DESC LIMIT 1""", (time.time() - 7200,))
        if row: self.m.do("UPDATE downloads SET state='installed', app=? WHERE path=?", (new_apps[0], row[0][0]))


# ---------------------------------------------------------------- search
def find(memory, words, limit=5):
    """Apps, files and folders that match the words, best first, each checked on disk now. Old records that are gone are dropped.
    Returns [(confidence, kind, name, path)]; a path is only ever given when it exists."""
    want = clean(words).split()
    if not want: return []
    like = "%" + "%".join(want) + "%"
    rows = [("app", n, l or p) for n, l, p in memory.q("SELECT name, location, path FROM apps WHERE gone IS NULL AND lower(name) LIKE ?", (like,))]
    rows += [("file", n, p) for n, p in memory.q("SELECT name, path FROM files WHERE lower(name) LIKE ? ORDER BY mtime DESC LIMIT 60", (like,))]
    rows += [("folder", os.path.basename(p), p) for (p,) in memory.q("SELECT path FROM dirs WHERE lower(path) LIKE ? LIMIT 30", ("%" + os.sep + like.strip("%") + "%",)) if all(w in clean(os.path.basename(p)) for w in want)]
    rows += [("app data", f"{a or os.path.basename(p)} ({pl})", p) for p, a, pl in memory.q("SELECT path, app, place FROM appdata WHERE lower(app) LIKE ? OR lower(path) LIKE ?", (like, "%" + os.sep + like.strip("%")))]
    out_marks = [(.8, "bookmark", f"{n} ({b})", u) for u, n, b in memory.q("SELECT url, name, browser FROM bookmarks WHERE lower(name) LIKE ? LIMIT 5", (like,))]
    out, seen = [], set()
    for kind, name, path in rows:
        if not path or path.lower() in seen: continue
        seen.add(path.lower())
        if not os.path.exists(path):                                                             # never report a place that is not there
            if kind == "file": memory.do("DELETE FROM files WHERE path=?", (path,))
            continue
        stem = clean(os.path.splitext(name)[0] if kind == "file" else name)
        score = 1.0 if stem == " ".join(want) else .85 if all(w in stem.split() for w in want) else .6
        out.append((score + (.05 if kind == "app" else 0), kind, name, path))
    out += out_marks                                                                         # saved links: not files, so not checked on disk
    for p, a, k in memory.q("SELECT path, app, kind FROM appfiles WHERE lower(app) LIKE ? OR lower(path) LIKE ? LIMIT 20", (like, "%" + like.strip("%") + "%")):
        if os.path.exists(p) and p.lower() not in seen: seen.add(p.lower()); out.append((.75, k, f"{os.path.basename(p)} ({a or 'app'})", p))
    out.sort(key=lambda r: -r[0]); return out[:limit]


WHEN = (("aaj|today|abhi", 1), ("kal|yesterday", 2), ("is hafte|this week|hafte|7 din", 7), ("pichle hafte|last week", 14), ("is mahine|this month|mahine", 31), ("pichle mahine|last month", 62), ("is saal|this year", 366))
TYPES = {"pdf": (".pdf",), "word": (".doc", ".docx"), "doc": (".doc", ".docx"), "excel": (".xls", ".xlsx", ".csv"), "sheet": (".xls", ".xlsx", ".csv"), "ppt": (".ppt", ".pptx"),
         "presentation": (".ppt", ".pptx"), "photo": KIND["image"], "photos": KIND["image"], "image": KIND["image"], "images": KIND["image"], "pic": KIND["image"], "tasveer": KIND["image"],
         "video": KIND["video"], "videos": KIND["video"], "song": KIND["audio"], "gaana": KIND["audio"], "audio": KIND["audio"], "zip": KIND["archive"], "notes": (".txt", ".md", ".docx", ".pdf"),
         "resume": (".pdf", ".doc", ".docx"), "setup": (".exe", ".msi"), "installer": (".exe", ".msi")}
PLACES = ("downloads", "desktop", "documents", "pictures", "videos", "music", "onedrive")


def find_context(memory, text, limit=8):
    """Files by when, what kind, where and how big, plus any name words: "kal wali pdf", "downloads ki badi files", "is hafte ki photos".
    Returns (understood, [(confidence, name, path)]); every path is checked on disk."""
    t = clean(text); sql, args, said = ["1"], [], []
    midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    for pat, days in WHEN:
        if re.search(rf"\b(?:{pat})\b", t):
            if days == 1: sql.append("mtime >= ?"); args.append(midnight); said.append("today")
            elif days == 2: sql.append("mtime >= ? AND mtime < ?"); args += [midnight - 86400, midnight]; said.append("yesterday")
            else: sql.append("mtime > ?"); args.append(time.time() - days * 86400); said.append(f"last {days} days")
            t = re.sub(rf"\b(?:{pat})\b", " ", t); break
    exts = next((v for k, v in TYPES.items() if re.search(rf"\b{k}\b", t)), None)
    if exts: sql.append("ext IN (%s)" % ",".join("?" * len(exts))); args += list(exts); said.append("type " + "/".join(e.strip(".") for e in exts[:3]))
    place = next((p for p in PLACES if re.search(rf"\b{p}\b", t)), "")
    if place: sql.append("lower(dir) LIKE ?"); args.append(f"%{os.sep}{place}%"); said.append(f"in {place.title()}")
    if re.search(r"\b(badi|bade|bada|big|large|heavy|bhaari|bhari)\b", t): sql.append("size > ?"); args.append(100 * 1048576); said.append("over 100 MB")
    words = [w for w in t.split() if w not in set(TYPES) | set(PLACES) | {"wali", "wala", "wale", "ki", "ka", "ke", "files", "file", "kahan", "hai", "dikhao", "batao", "list", "meri", "mera", "mere", "my", "the", "of", "from", "se", "me", "mein", "dhoondo", "dhoondho", "find", "show", "badi", "bade", "bada", "big", "large", "sab", "saari", "sari", "jo", "thi", "tha", "ki", "hui", "download", "downloaded", "kiya", "kiye", "bhi"} and len(w) > 2]
    for w in words[:3]: sql.append("lower(name) LIKE ?"); args.append(f"%{w}%")
    if len(sql) == 1: return "", []
    rows = memory.q(f"SELECT name, path, size, mtime FROM files WHERE {' AND '.join(sql)} ORDER BY mtime DESC LIMIT 60", args)
    out = []
    for name, path, size, mtime in rows:
        if not os.path.exists(path): memory.do("DELETE FROM files WHERE path=?", (path,)); continue
        out.append((1.0 if words and all(w in clean(name) for w in words) else .85 if not words else .7, name, path))
        if len(out) >= limit: break
    return ", ".join(said + [f"name has {' '.join(words)}"] * bool(words)), out


# ---------------------------------------------------------------- the three together
class Brain:
    """Starts discovery in the background when the user allowed it. Scanning only feeds memory; it never starts an action."""
    def __init__(self, folder=FOLDER, tell=lambda kind, words: None, limit_mb=LIMIT_MB, roots_=None, bookmarks=False, history=False):
        self.memory = Memory(folder); self.discovery = Discovery(self.memory, roots_); self.downloads = Downloads(self.memory, tell=tell)
        self.tell, self.limit_mb, self.thread, self.state, self.use_bookmarks, self.use_history = tell, limit_mb, None, "idle", bookmarks, history
        self.dirty, self.watcher = set(), None

    def touched(self, folder):
        """A folder Windows said changed: looked at again within seconds, unless it is one Arvox leaves alone."""
        base = next((r for r in self.discovery.roots + download_folders() if os.path.normcase(folder + os.sep).startswith(os.path.normcase(r.rstrip("\\/") + os.sep))), None)
        if base is None: return                                                                   # outside the watched places
        parts = {p.lower() for p in re.split(r"[\\/]", os.path.relpath(folder, base)) if p not in ("", ".")}
        if parts & SKIP or "appdata" in parts or any(p.startswith(".") for p in parts): return
        self.dirty.add(folder)

    def refresh(self):
        """The folders that changed, read again now: only those, never the whole PC."""
        todo, self.dirty = self.dirty, set()
        for d in todo:
            if os.path.isdir(d):
                stats = {"dirs": 0, "listed": 0, "new": 0, "gone": 0, "moved": 0}; self.discovery.gone_dirs, self.discovery.new_dirs = {}, []
                try: mt = os.stat(d).st_mtime
                except OSError: continue
                children = self.discovery.list(d, stats)
                self.memory.do("INSERT OR REPLACE INTO dirs VALUES (?,?,?,?)", (d, os.path.dirname(d), mt, time.time()))
                for c in children:
                    if not self.memory.q("SELECT 1 FROM dirs WHERE path=?", (c,)): self.discovery.walk(c, d, 6, stats)
        return len(todo)

    def start(self):
        if self.thread and self.thread.is_alive(): return
        self.discovery.stop.clear(); self.thread = threading.Thread(target=self.loop, daemon=True); self.thread.start()

    def stop(self):
        self.discovery.stop.set()
        if self.watcher: self.watcher.close()

    def loop(self):
        last_full, last_apps, last_hist, warned, first = 0, 0, 0, False, True
        try:
            import vault
            vault.empty_old_trash(self.memory.folder); vault.empty_old_trash(vault.HOME)             # deleted more than 7 days ago: gone for good now
        except Exception: pass
        try:
            self.memory.do("INSERT OR REPLACE INTO volumes VALUES (?,?,?,?,?,?,?)", volumes(), many=True)
            self.watcher = Watcher(self.discovery.roots + [f for f in download_folders() if f not in self.discovery.roots], self.touched); self.watcher.start()
        except Exception: pass
        while not self.discovery.stop.is_set():
            try:
                now = time.time()
                if now - last_apps > 600:
                    self.downloads.link_installed(self.discovery.apps()["new"]); self.discovery.app_data(); self.discovery.associations(); last_apps = now
                    if self.use_bookmarks: self.discovery.bookmarks()
                    program_files(self.memory)
                    self.memory.do("INSERT OR REPLACE INTO volumes VALUES (?,?,?,?,?,?,?)", volumes(), many=True)
                if self.use_history and now - last_hist > 1800: history(self.memory); last_hist = now
                if self.dirty: self.refresh()
                self.downloads.look()
                if now - last_full > 900:
                    self.state = "scanning"; began = time.time(); self.discovery.scan(); self.state = "idle"; last_full = time.time()
                    if first:
                        first = False; s = self.summary()
                        self.tell("ready", f"Arvox learned your PC in {time.time() - began:.0f} seconds: {s['apps']} apps, {s['files']:,} files in {s['folders']:,} folders. "
                                           "Try: 'resume kahan hai', 'kaunse apps install hain', 'naye downloads dikhao'. It keeps up with changes by itself.")
                    self.memory.backup()
                    size = self.memory.size_mb()
                    if size > self.limit_mb * .9 and not warned:
                        warned = True; self.tell("memory", f"Arvox memory is {size:.0f} MB of {self.limit_mb} MB. Say 'memory compress karo' to save about {self.memory.savings():.0f} MB")
            except Exception: self.state = "idle"
            self.discovery.stop.wait(4)

    def summary(self):
        c = self.memory.counts()
        return {"apps": self.memory.q("SELECT COUNT(*) FROM apps WHERE gone IS NULL")[0][0], "files": c["files"], "folders": c["dirs"], "downloads": c["downloads"],
                "size_mb": round(self.memory.size_mb(), 1), "limit_mb": self.limit_mb, "state": self.state}
