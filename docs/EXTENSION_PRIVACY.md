# Arvox browser extension: privacy policy

Last updated: 31 December 2026

The Arvox extension for Chrome and Edge lets the Arvox voice assistant for Windows read the page you are on and press what you ask for. It works only together with the Arvox app on your own PC.

## What it reads, and when

- Only when you give Arvox an order by voice or text, and only the tab in front of the window you last used.
- From that page: the names of buttons, links, boxes and other controls, their state (for example on or off), what is typed in ordinary boxes, and short pieces of visible text.
- It never reads bank, UPI, payment, broker or password-manager pages, or a page that has a payment form inside it.
- It never reads what is in password, card, one-time-code or similar boxes, and never types into them.
- It never reads cookies, browsing history, saved passwords or other tabs.

## Where it goes

- What the extension reads goes only to the Arvox app on the same PC, through Chrome's native messaging. The extension itself sends nothing to the internet.
- The Arvox app decides what to press on your PC. When your words do not match a button by themselves, the app sends the button names and short page text to the AI provider whose key you added, so that it can pick one. Card numbers and password boxes are left out. That provider's terms apply.
- Arvox's developer does not receive, collect, store or sell this data. There are no analytics, ads or trackers in the extension.

## What it does on a page

- It presses, types, chooses, scrolls or hovers only as part of an order you gave, and checks again just before each action that it is the same control.
- Sending, posting, paying and deleting always wait for your yes in the Arvox app first.
- Before such a yes, it may draw a short orange ring around the button on the page. Nothing else on the page is changed.

## Permissions and why

- Native messaging: to talk to the Arvox app on your PC.
- Access to websites, tabs, scripting, active tab, web navigation: to read and act on the page in front when you ask, and to check every frame of it against the list of pages that are never read.

## Removing it

Remove it from your browser's extensions page at any time. Nothing of yours stays in the extension.

## Contact

Questions: open an issue at https://github.com/Atharv-design/Arvox/issues
