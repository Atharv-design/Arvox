# NVIDIA NOCA controllers (vendored, unchanged)

Source: https://github.com/NVIDIA/NOCA (controllers/), commit 3e901c0 (30 December 2026).
Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. Licensed under the Apache License, Version 2.0 (see LICENSE and NOTICE here).
Third-party components keep their own terms (THIRD_PARTY_NOTICES.md).

The files in this folder are NVIDIA's code, copied without changes. Arvox does not run NOCA's HTTPS server, terminal
controller or virtual machine: `src/nocabridge.py` (Arvox's own code, GPL-3.0) builds the same runtime in-process and calls it.
Any change Arvox ever needs to make inside this folder is listed below, file by file, as Apache-2.0 section 4(b) asks.

## Changes made by Arvox
None.

## Runtime adjustments (no file changed)
Arvox's browser worker (`src/nocaweb_worker.py`, Arvox's own code) changes a few things in memory, in its own process only, when it
starts NOCA's browser controller. No file in this folder or in browser-use is edited:
- `BrowserUseUtil._is_linux_shared_cdp_mode` is replaced by a function that returns False: Arvox launches the person's installed Chrome
  itself with its own profile (NOCA's Windows path) on every system, never NOCA's persistent Linux Chromium.
- `config.browser_config.extra_chromium_args` is emptied and `disable_security` / `bypass_csp` are set to False: the shipped config.toml's
  launch flags are for NOCA's own Chromium, and Arvox never turns web security off.
- browser-use's `AboutBlankWatchdog._show_dvd_screensaver_on_about_blank_tabs` and `_show_dvd_screensaver_loading_animation_cdp` do nothing:
  that animation loads a logo from cf.browser-use.com, a third-party request Arvox never makes.
- NOCA's documented environment variables are set (BROWSER_CDP_URL, BROWSER_USER_DATA_DIR, BROWSER_DOWNLOADS_PATH, MAX_SESSIONS=1 ...),
  with browser-use telemetry and cloud sync off (ANONYMIZED_TELEMETRY=false, BROWSER_USE_CLOUD_SYNC=false) before browser-use is imported.
- Scrolling up goes through browser-use's ScrollEvent with a positive amount (NOCA's `scroll()` is used for down), and Enter is sent with
  CDP `Input.dispatchKeyEvent`; NOCA's `copy_element_text`, `paste_text` and `get_clipboard` are not used (they touch the person's clipboard).
