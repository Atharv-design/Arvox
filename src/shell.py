# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Talks to Windows about files: which folder is open, what is selected, and moving or deleting the way File Explorer does it."""
import ctypes
import os
import subprocess
import sys
import time

import screen
from ai import Problem

WIN = sys.platform == "win32"
IDS = {"desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
       "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}", "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}", "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"}
if WIN:
    from ctypes import wintypes as w
    P, HR = ctypes.c_void_p, ctypes.c_long
    OLE, AUT, SHELL = ctypes.WinDLL("ole32"), ctypes.WinDLL("oleaut32"), ctypes.WinDLL("shell32")
    OLE.CoCreateInstance.argtypes = [P, P, w.DWORD, P, P]; OLE.CoTaskMemFree.argtypes = [P]
    AUT.SysAllocString.argtypes, AUT.SysAllocString.restype = [w.LPCWSTR], P
    SHELL.SHGetKnownFolderPath.argtypes = [P, w.DWORD, w.HANDLE, P]
    ctypes.windll.kernel32.GetDriveTypeW.argtypes = [w.LPCWSTR]

    class Variant(ctypes.Structure):
        _fields_ = [("kind", ctypes.c_ushort), ("a", ctypes.c_ushort), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("value", ctypes.c_longlong), ("more", ctypes.c_longlong)]

    class Params(ctypes.Structure):
        _fields_ = [("args", ctypes.POINTER(Variant)), ("named", ctypes.POINTER(ctypes.c_long)), ("count", w.UINT), ("named_count", w.UINT)]

    class Operation(ctypes.Structure):
        _fields_ = [("window", w.HWND), ("what", w.UINT), ("source", w.LPCWSTR), ("target", w.LPCWSTR), ("flags", ctypes.c_ushort), ("stopped", w.BOOL), ("map", P), ("title", w.LPCWSTR)]
    SHELL.SHFileOperationW.argtypes = [ctypes.POINTER(Operation)]


def guid(s): g = (ctypes.c_byte * 16)(); OLE.CLSIDFromString(ctypes.c_wchar_p(s), g); return g


def known_folder(key):
    """Where a standard folder really is. OneDrive often moves Desktop and Documents."""
    if not WIN: return os.path.join(os.path.expanduser("~"), key.capitalize())
    out = ctypes.c_wchar_p()
    if SHELL.SHGetKnownFolderPath(guid(IDS[key]), 0, None, ctypes.byref(out)): return ""
    path = out.value; OLE.CoTaskMemFree(ctypes.cast(out, P)); return path


# ---------------------------------------------------------------- File Explorer's own windows
class Thing:
    """A scripting object of Windows, such as an Explorer window. Properties and methods are called by name."""
    def __init__(self, pointer): self.p = P(pointer)

    def __del__(self):
        try: ctypes.WINFUNCTYPE(HR, P)(self.table(2))(self.p)
        except Exception: pass

    def table(self, place): return ctypes.cast(ctypes.cast(self.p, ctypes.POINTER(P))[0], ctypes.POINTER(P))[place]

    def ask(self, name, how, *args):
        """how: 1 calls, 2 reads, 4 writes, 8 writes an object."""
        number, text = ctypes.c_long(), ctypes.c_wchar_p(name); nothing = (ctypes.c_byte * 16)()
        find = ctypes.WINFUNCTYPE(HR, P, P, P, w.UINT, w.DWORD, P)(self.table(5))
        if find(self.p, nothing, ctypes.byref(text), 1, 0x400, ctypes.byref(number)): raise OSError(name)
        row = (Variant * max(1, len(args)))(); strings = []
        for slot, a in zip(row, reversed(args)):
            if isinstance(a, Thing): slot.kind, slot.value = 9, a.p.value
            elif isinstance(a, str): b = AUT.SysAllocString(a); strings.append(b); slot.kind, slot.value = 8, b
            else: slot.kind, slot.value = 3, int(a) & 0xFFFFFFFF
        put = ctypes.c_long(-3)
        params = Params(row, ctypes.pointer(put) if how in (4, 8) else None, len(args), 1 if how in (4, 8) else 0); out = Variant()
        run = ctypes.WINFUNCTYPE(HR, P, ctypes.c_long, P, w.DWORD, ctypes.c_ushort, P, P, P, P)(self.table(6))
        bad = run(self.p, number, nothing, 0x400, how, ctypes.byref(params), None if how in (4, 8) else ctypes.byref(out), None, None)
        free = AUT.SysFreeString; free.argtypes = [P]
        for b in strings: free(b)
        if bad: raise OSError(f"{name} {bad & 0xFFFFFFFF:#x}")
        if out.kind == 9: return Thing(out.value) if out.value else None
        if out.kind == 8: t = ctypes.wstring_at(out.value) if out.value else ""; free(out.value); return t
        if out.kind == 11: return bool(out.value & 0xFFFF)
        if out.kind in (2, 3, 22): return ctypes.c_int(out.value & 0xFFFFFFFF).value
        if out.kind in (20, 21): return out.value
        return None

    def read(self, name, *args): return self.ask(name, 2 if not args else 3, *args)
    def call(self, name, *args): return self.ask(name, 1, *args)
    def write(self, name, value): return self.ask(name, 4, value)
    def write_object(self, name, value): return self.ask(name, 8, value)


class Com:
    def __enter__(self): self.on = OLE.CoInitializeEx(None, 2) in (0, 1); return self
    def __exit__(self, *_): self.on and OLE.CoUninitialize()


def make(name):
    """A scripting object by its id."""
    out = P()
    if OLE.CoCreateInstance(guid(name), None, 1 | 4, guid("{00020400-0000-0000-C000-000000000046}"), ctypes.byref(out)): raise OSError("shell")
    return Thing(out.value)


def shell(): return make("{13709620-C279-11CE-A49E-444553540000}")


def explorers():
    """Every open folder as (window, folder path, view), the one in front first. Windows 11 keeps tabs in one window, and the title tells
    which of them is showing."""
    rows, front = [], screen.front(); title = screen.title(front) if front else ""
    all_ = shell().call("Windows")
    for i in range(all_.read("Count") or 0):
        try:
            one = all_.call("Item", i)
            if not one: continue
            handle, view = one.read("HWND"), one.read("Document"); me = view.read("Folder").read("Self")
            path, name = me.read("Path"), me.read("Name")
        except (OSError, AttributeError): continue                          # not a folder window
        now = (handle & 0xFFFFFFFF) == (front & 0xFFFFFFFF)
        rows.append((now and (title.startswith(name) or title.startswith(path)), now, handle, path, view, one))
    rows.sort(key=lambda r: (not r[0], not r[1]))
    return rows


def explorer_in_front(): return WIN and bool(screen.front()) and screen.program_of(screen.front()) == "explorer.exe"


def current_folder():
    """The folder that the user is looking at, or nothing."""
    if not explorer_in_front(): return ""
    try:
        with Com(): found = next((r[3] for r in explorers() if r[1] and os.path.isdir(r[3])), "")
        if found: return found
    except OSError: pass
    name = screen.title(screen.front()).split(" - ")[0].strip()                # the title is enough for the standard folders
    if os.path.isabs(name) and os.path.isdir(name): return name
    return known_folder(name.lower()) if name.lower() in IDS else ""


def selected():
    """The files that are selected in File Explorer."""
    if not explorer_in_front(): return []
    try:
        with Com():
            for r in explorers():
                if not r[1]: continue
                items = r[4].call("SelectedItems")
                return [p for p in (items.call("Item", i).read("Path") for i in range(min(items.read("Count") or 0, 2000))) if os.path.exists(p)]
    except (OSError, AttributeError): pass
    return []


def same(a, b): return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def open_folder(path, wait=False):
    """Shows a folder. An Explorer window that is already in front goes there, otherwise a new one opens."""
    if not WIN: return
    path = path if path.startswith("shell:") else os.path.normpath(path)
    try:
        with Com():
            rows = explorers()
            for r in rows:
                if same(r[3], path) and screen.bring(r[2]): return
            if explorer_in_front() and rows and rows[0][1]: rows[0][5].call("Navigate2", path)
            else: os.startfile(path)
    except (OSError, AttributeError): os.startfile(path)
    end = time.time() + (4 if wait else 0)
    while time.time() < end:
        time.sleep(.12)
        if same(current_folder() or "?", path): time.sleep(.25); return


def open_path(path):
    if not WIN: return
    try: os.startfile(path)
    except OSError: raise Problem("No app here opens this file", "bad")


def show(path):
    """Opens the folder of a file with the file selected."""
    if not WIN: return
    if select(os.path.dirname(path), [path], quick=True): return
    subprocess.Popen(f'explorer /select,"{path}"')


def select(folder, paths, quick=False):
    """Selects files in an Explorer window."""
    if not WIN: return True
    if not same(current_folder() or "?", folder):
        if quick: return False
        open_folder(folder, wait=True)
    try:
        with Com():
            for r in explorers():
                if not same(r[3], folder): continue
                screen.bring(r[2]); view, home = r[4], r[4].read("Folder")
                if quick: view.call("Refresh"); time.sleep(.2)
                for i, p in enumerate(paths[:500]):
                    item = home.call("ParseName", os.path.basename(p))
                    if item: view.call("SelectItem", item, 1 | (4 | 8 | 16 if i == 0 else 0))
                return True
    except (OSError, AttributeError): pass
    return False


COLUMNS = {"name": "prop:System.ItemNameDisplay;", "date": "prop:-System.DateModified;", "size": "prop:-System.Size;", "type": "prop:System.ItemTypeText;"}


def sort(by):
    if not WIN: return True
    try:
        with Com():
            for r in explorers():
                if r[1]: r[4].write("SortColumns", COLUMNS[by]); return True
    except (OSError, AttributeError): pass
    return False


# ---------------------------------------------------------------- moving, copying, deleting
def operate(what, source, target=None, flags=0):
    """Windows does the work itself, so big jobs show its own progress window and can be stopped there."""
    long_ = lambda names: "".join(os.path.normpath(n) + "\0" for n in names) + "\0"
    a = ctypes.create_unicode_buffer(long_(source)); b = ctypes.create_unicode_buffer(long_(target)) if target else None
    job = Operation(None, what, ctypes.cast(a, w.LPCWSTR), ctypes.cast(b, w.LPCWSTR) if b else None, flags, 0, None, None)
    return SHELL.SHFileOperationW(ctypes.byref(job)) == 0 and not job.stopped


def transfer(pairs, copy=False):
    """Moves or copies each file to exactly its own new path."""
    if not WIN:
        import shutil
        for a, b in pairs: (shutil.copytree if os.path.isdir(a) and copy else shutil.copy2 if copy else shutil.move)(a, b)
        return
    # several exact targets, no questions, errors are found by looking at the result
    operate(2 if copy else 1, [a for a, _ in pairs], [b for _, b in pairs], 0x1 | 0x10 | 0x200 | 0x400)


def recycle(paths):
    """Puts files in the Recycle Bin. Returns those that are really gone. Drives without a Recycle Bin are refused, because there it would be final."""
    if not WIN:
        import shutil
        bin_ = os.path.join(os.path.expanduser("~"), ".bin"); os.makedirs(bin_, exist_ok=True)
        for p in paths: shutil.move(p, os.path.join(bin_, os.path.basename(p)))
        return list(paths)
    for p in paths:
        if ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(os.path.realpath(p))[0] + "\\") != 3: raise Problem("No Recycle Bin on that drive", "bad")
    operate(3, paths, None, 0x40 | 0x10 | 0x4000 | 0x400)                       # keep it restorable, and let Windows warn if it cannot
    return [p for p in paths if not os.path.exists(p)]
