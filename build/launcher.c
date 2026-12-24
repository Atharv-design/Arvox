// Copyright (C) 2026 Atharv Gupta
// SPDX-License-Identifier: GPL-3.0-only
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <shellapi.h>
/* Arvox.exe: runs the app inside this process, so Windows shows "Arvox" everywhere. */
typedef int (*Main)(int, wchar_t **);
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR c, int d) {
    static wchar_t dir[MAX_PATH], dll[MAX_PATH + 40], app[MAX_PATH + 40];
    GetModuleFileNameW(NULL, dir, MAX_PATH);
    wchar_t *cut = wcsrchr(dir, L'\\'); if (cut) *cut = 0;
    wcscpy(dll, dir); wcscat(dll, L"\\runtime\\python312.dll");
    wcscpy(app, dir); wcscat(app, L"\\app\\arvox.py");
    static wchar_t rt[MAX_PATH + 40]; wcscpy(rt, dir); wcscat(rt, L"\\runtime");
    SetDllDirectoryW(rt); AddDllDirectory(rt);          /* Python parts look for their helpers here */
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    Main run = py ? (Main)(void *)GetProcAddress(py, "Py_Main") : NULL;
    if (!run) { MessageBoxW(NULL, L"Some Arvox files are missing. Please run Arvox-Setup.exe again. Your keys and settings are safe.", L"Arvox", MB_ICONERROR); return 1; }
    SetDllDirectoryW(NULL);        /* programs opened by Arvox would inherit it, and then hold on to Arvox's files */
    int n; wchar_t **v = CommandLineToArgvW(GetCommandLineW(), &n);
    wchar_t *args[16] = { v[0], app }; int k = 2;
    for (int i = 1; i < n && k < 15; i++) args[k++] = v[i];
    return run(k, args);
}
