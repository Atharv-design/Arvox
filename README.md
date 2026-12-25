<p align="center">
  <img src="assets/banner.svg" width="100%" alt="Arvox. Say it. It's written. Free voice typing for Windows, made for the way you really talk.">
</p>

<p align="center">
  <a href="https://github.com/Atharv-design/Arvox/raw/main/Arvox-Setup.exe"><img src="assets/download.svg" height="62" alt="Download Arvox for Windows"></a>
</p>

<p align="center">Windows 10 and 11 (64-bit) · Free · No account · About 36 MB</p>

<p align="center">
  <img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FAtharv-design%2FArvox%2Fmain%2Fupdate.json&query=%24.version&label=version&color=E0662F" alt="Version">
  <img src="https://img.shields.io/badge/license-GPL--3.0-E0662F" alt="License: GPL-3.0">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-E0662F" alt="Windows 10 and 11">
  <a href="https://github.com/Atharv-design/Arvox/actions/workflows/codeql.yml"><img src="https://github.com/Atharv-design/Arvox/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
</p>

<p align="center">
  <a href="#-install-it">Install</a> ·
  <a href="#-use-it">Use it</a> ·
  <a href="#-arvox-knows-your-pc-if-you-allow-it">Your PC</a> ·
  <a href="#-pick-your-style">Styles</a> ·
  <a href="#-if-something-goes-wrong">Help</a> ·
  <a href="#-version-history">Versions</a> ·
  <a href="#-a-note-from-me">A note from me</a>
</p>

Typing is slow. Talking is easy. **Hold a key, say what you mean, let go**, and Arvox writes it neatly wherever your cursor is: WhatsApp, Gmail, Word, your browser, even your code editor.

<p align="center"><img src="assets/demo.gif" width="720" alt="Someone holds Ctrl, Shift and Space and says: umm are we meeting at 2, actually 3 tomorrow. Arvox types: Are we meeting at 3 tomorrow?"></p>

Did you see that? The "umm" disappeared, "2, actually 3" became 3, and the question mark showed up by itself.

<details>
<summary><b>Contents</b></summary>
<br>

- [Install it](#-install-it): download, microphone, AI key, first words
- [System requirements](#-system-requirements)
- [Use it](#-use-it): typing, the pill, styles
- [Say it, and Arvox does it](#-say-it-and-arvox-does-it): apps, web, calendar, shopping, posts, screen help, files
- [Arvox knows your PC, if you allow it](#-arvox-knows-your-pc-if-you-allow-it): discovery, downloads, memory, search
- [Pick your style](#-pick-your-style)
- [If something goes wrong](#-if-something-goes-wrong)
- [Your privacy](#-your-privacy)
- [How updates stay safe](#-how-updates-stay-safe)
- [Update or remove](#-update-or-remove)
- [How Arvox is built](#-how-arvox-is-built)
- [Version history](#-version-history)
- [A note from me](#-a-note-from-me) · [License](#-license)

</details>

## 🚀 Install it

It takes about two minutes, and you only do it once.

### 1. Download and open

**[Download Arvox-Setup.exe](https://github.com/Atharv-design/Arvox/raw/main/Arvox-Setup.exe)** and double click it. Arvox installs itself and opens on its own. No admin password needed.

> [!NOTE]
> Windows may say "Windows protected your PC". That appears because Arvox is new and not signed yet. Click **More info**, then **Run anyway**. The full code is right here if you want to check it first.

### 2. Turn on your microphone

Click **Turn on** and say hello. When the bars dance, your mic works.

<img src="assets/step-1-mic.png" width="520" alt="Step 1: Turn on your mic, with moving bars">

### 3. Add a free AI key

Arvox uses your own AI key, which is why it can be free. Pick a provider, click **Get a free key**, copy the key, and paste it here. Arvox tests it for you.

<img src="assets/step-2-key.png" width="520" alt="Step 2: Add your AI key, showing the message: It works. You are ready to talk.">

| Provider | Get a key | Good to know |
|---|---|---|
| **Groq** | [console.groq.com/keys](https://console.groq.com/keys) | Best place to start |
| **Google AI** | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | On free keys, [Google may use your data to improve its products](https://ai.google.dev/gemini-api/docs/pricing) |
| **NVIDIA** | [build.nvidia.com](https://build.nvidia.com/settings/api-keys) | A handy backup |
| **FreeLLMAPI** | [freellmapi.co](https://freellmapi.co) | For developers. A free app that joins many free keys into one. Open it on this PC, and Arvox finds it |
| **OpenAI** | [platform.openai.com](https://platform.openai.com/api-keys) | Paid |

Free keys have daily limits, and Groq's is about 100 requests a day for each model. **Add two or three keys**. All of them back each other up: when one fails, because of a limit, a wrong key, no answer or a slow answer, the next provider answers at once with its own models. Paid OpenAI and Custom keys are used only when you choose them.

### 4. Say something

Click in the box, hold **Ctrl + Space**, speak, and let go. That's it, you're ready.

<img src="assets/step-3-speak.png" width="520" alt="Step 3: Hold Ctrl + Space and speak, with the finished text in the box">

## 💻 System requirements

| | |
|---|---|
| **Windows** | Windows 10 or 11, 64-bit |
| **Space** | About 36 MB to download, about 115 MB once installed. Arvox memory uses up to the limit you pick (500 MB to start) |
| **Microphone** | Any mic Windows can use, built in, wired or Bluetooth |
| **Internet** | Needed for the AI that cleans your words and plans commands |
| **AI key** | At least one free key (Groq, Google AI, NVIDIA or FreeLLMAPI), or a paid OpenAI or Custom key |
| **Admin rights** | Not needed. Arvox installs for your Windows account only |

## 🎤 Use it

1. **Click** where you want to write.
2. **Hold Ctrl + Space** and wait for the bars.
3. **Talk** the way you normally do.
4. **Let go.** Your words appear.

The little pill at the bottom of your screen is Arvox.

| Do this | And this happens |
|---|---|
| Drag the pill | It moves anywhere you like |
| Click the pill | It switches between Chill, Clean and Boss |
| Right click the pill | Settings, Copy last text, Try again, Quit |
| Press Esc while talking | It forgets that recording |

## 🪄 Say it, and Arvox does it

Use the same key as for typing: hold **Ctrl + Space**, talk, and let go. Arvox works out whether to write or to act.

**Made a mistake?** While the cursor is in the text, say "delete that" for the last thing Arvox wrote, "delete last word", "delete last two words", "delete this line", "delete everything", "undo" or "redo". Hinglish works too: "last word hatao", "sab delete karo".

**Live mode.** Switch it on in Commands and tap your shortcut, or say "Hey Arvox". Then just keep talking: "open Chrome" ... "new tab" ... "volume down". Each thing is done while you say the next one, and the mic stays on. To stop, tap the shortcut again, say "bas", press **Esc** or click the stop button. After two minutes without your voice it stops by itself. Holding the shortcut works as always. Live mode sends a request for each thing you say, so a free AI limit is used up faster.

**It can do the steps for you.** "Turn on dark mode", "set this video to 720", "open my repositories on GitHub". Arvox looks at the window, presses one thing, looks again, and goes on until it is done. The pill shows each step.

| While it works | And this happens |
|---|---|
| Press **Esc**, click the stop button or say "stop" | It ends at once |
| Move the mouse or type | It waits, and the PC is yours |
| Say "wait", "continue" or "next step" | It waits, goes on, or does one step |
| Say "no, the light one" or "and email alerts too" | It changes course, or does that as well |
| Say "don't press Send" | It keeps its hands off that button |
| Click the pill | You can type all of this instead |

It asks before it sends, posts or deletes something. It never pays and never touches passwords. Each step is one request to your AI, so a free limit is used up faster. It can get stuck in a complicated app, and then it says so.

**Bigger jobs on the web.** "Fill this form with my name Atharv and city Mumbai", "download the notes", "upload my resume", "compare the price of boAt Airdopes on Amazon and Flipkart". A form is shown to you before it is sent, and only your yes sends it. Facts come only from the pages it opened. For study: "make notes of this page" or "revision sheet banao" saves a text file in Documents, Arvox Notes, written only from that page. Quizzes: practice only, a graded test is refused.

**Your calendar by voice.** "Kal 5 baje dentist ka appointment calendar me daal do", "parso subah saade 10 baje Riya ke saath meeting", "calendar me agle Monday dikhao". Arvox opens the entry already filled in, in Google Calendar, Outlook on the web or your calendar app, shows it to you on a card, and presses Save only after your yes. It can also change the time of an entry, fill in a meeting's details, add a task and pick the time slot you said on a booking page, and it asks before every Save or Book.

**It knows your PC, if you allow it.** Arvox can keep a read-only list of your apps, files, folders and downloads, so "resume kahan hai" or "kaunse apps install hain" are answered at once. It never opens, moves or deletes anything while it looks. Everything about it is in [Arvox knows your PC](#-arvox-knows-your-pc-if-you-allow-it).

**Shopping, up to the last step.** "Boat earphones search karo", "4 star se upar aur 2000 se kam ka filter lagao", "pehle 3 products compare karo", "is product ki price, rating aur delivery batao", "pehla product cart me daalo", "quantity 3 kar do", "checkout tak le chalo, pincode 400078 aur city Mumbai bharo". Arvox searches, filters, compares, adds to the cart and fills the delivery address, and asks before it uses the address. It stops on the payment page and shows the total and the address: you check them and pay yourself. Arvox never presses Buy now, Pay or Place order.

**Profiles and posts.** "Post likho: Arvox 0.14 aa gaya hai", "launch wali post edit karke likho: ...", "Riya Sharma ki profile kholo", "Acme Corp ka company page kholo", "Instagram pe reels kholo", "meri profile me headline Full stack developer bharo". Arvox writes the post, adds the photo you name, opens the page you asked for and fills in your details. It shows you everything, and presses Post, Save, Follow or Like only after your yes. It does one such action at a time and never anything in bulk, like following everyone, because sites block accounts for that.

**It stays where you are.** "Search Riya" in WhatsApp searches WhatsApp, and "new tab" in Notepad opens a Notepad tab. The browser is used only when you name it, or Google, YouTube or a website.

**Hands busy?** Turn on **Hey Arvox** in Preferences. Then say "Hey Arvox, open Chrome" or "Hey Arvox, kal milte hain". Two seconds after your last word it stops by itself. To stop sooner, click the button beside the waves, or press **Esc** to drop it. The key keeps working too.

- **Cursor in a text box?** Arvox writes. A clear command like *"Chrome kholo"* still works.
- **No text box?** Say what you want and it happens.
- **It guessed wrong?** Start with *"Likho"* to always write, or with *"Arvox"* to always act.

| Say something like | And this happens |
|---|---|
| *"Chrome kholo"* | Any app in your Start menu opens, or comes to the front |
| *"Notepad kholo aur likho kal milte hain"* | Notepad opens and Arvox types it |
| *"YouTube par Kesariya chala do"* | Arvox finds the video and plays it |
| *"YouTube par React search karo"* | YouTube shows the search results |
| *"Mumbai ka weather search karo"* | Google opens with your search |
| *"WhatsApp band karo"*, *"VS Code bada karo"* | Closes, minimizes or maximizes any app |
| *"Doosri Chrome window kholo"* | Switches between open windows |
| *"Naya tab"*, *"agla tab"*, *"bookmark karo"* | Works the tabs in your browser |
| *"Scroll down"* | Scrolls the page. Also up, top and bottom |
| *"Ad skip karo"* | Waits for the skip button and presses it |
| *"Subscribe pe click karo"* | Presses any button, link or menu you can see, in any app |
| *"Search box me laptop likho"* | Clicks into a box and types |
| *"Show numbers"*, then *"12"* | Puts a number on everything, for things without a name |
| *"Pause karo"*, *"mute"*, *"volume kam karo"* | Controls what is playing |
| *"Back jao"*, *"refresh karo"* | Moves around in the browser |

**Ask about your screen**

| Say something like | And this happens |
|---|---|
| *"Ye page samjhao"*, *"is error ka matlab kya hai"* | A small card explains it, and the lines it used are marked |
| *"Aaj ka schedule kya hai"*, *"mera order kab aayega"* | Finds it in the window in front of you |
| *"Ye button kya karta hai"* | Explains what is under your mouse |
| *"Dark mode kahan hai"* | Draws a circle around it. If it is hidden, Arvox shows the way |
| *"Excel me chart kaise banate hain"* | Guides you one step at a time. Do the step, and the next one comes |
| *"Submit button pe note likho check this first"*, *"is pe arrow lagao"* | Draws on your screen. *"Saare marks hatao"* or **Esc** clears it |

Here Arvox only points and explains. It presses nothing.

**And your files**

| Say something like | And this happens |
|---|---|
| *"Mera resume kholo"*, *"latest PDF kholo"* | Finds the file by name and opens it. If several fit, say the number |
| *"IoT ke notes dhoondho"* | Shows where they are |
| *"Desktop pe New Projects naam ka folder banao"* | Makes the folder |
| *"Is file ka naam Data Science Unit 1 kar do"* | Renames the selected file |
| *"Invoice ko Documents me daal do"* | Moves it. *"Copy karo"* makes a copy |
| *"Downloads organize karo"* | Sorts loose files into folders by type, date or subject |
| *"Saare screenshots select karo"*, *"date se sort karo"* | Works in the open folder |
| *"Next file"* | Opens the next one in the same folder |
| *"Ye file delete karo"* | Asks first, then uses the Recycle Bin |
| *"Undo karo"* | Puts back the last move, rename, copy or new folder |

This works only in Desktop, Documents, Downloads, Pictures, Music and Videos, and in folders you add in **Commands**. Nothing is ever overwritten, and programs are never started from a file.

You can ask for several things in one go. Press **Esc** to stop.

**Already on YouTube?** Just say a name, like *"CarryMinati"*. It plays in the same tab. Say *"new tab mein"* when you want a new one.

Before it presses a button like Send, Post or Delete, Arvox asks, and waits for your *"yes"*. It never presses pay or buy buttons, and never uses password boxes. Closing an app is like pressing its X, so it still asks you to save.

<img src="assets/commands.png" width="420" alt="The Commands page with its shortcut and examples">

## 🧠 Arvox knows your PC, if you allow it

This is off until you say yes. The installer asks once, and you can switch it on or off any time in **Commands > Learn my PC**, or by voice: "computer scan karo" and "scan band karo".

<p align="center"><img src="assets/memory-ready.png" width="424" alt="A card from Arvox: Arvox knows your PC now. Arvox learned your PC in 41 seconds: 212 apps, 38,406 files in 4,120 folders."></p>
<p align="center"><sub>The card after the first scan. The numbers here are an example: yours show what Arvox found on your PC.</sub></p>

**What it learns**

- **Apps:** from the Start menu, the list of installed programs in Windows, and Store apps. For each app it also notes the program and settings files in its install folder (names only), its data folder, and which app opens which kind of file.
- **Files and folders:** your own folders (Desktop, Documents, Downloads and the rest of your user folder) and every other fixed drive. System folders, the Recycle Bin, app data and code folders like `node_modules` are skipped.
- **Drives:** every drive, including USB drives and hidden partitions, with their size and free space.
- **Downloads:** the download folders of your browsers, while a file is still arriving, when it is done, and when you install it.
- **Only if you allow them:** browser bookmarks (names and addresses), and browser history from the last 90 days (titles and addresses). Each has its own switch.

**It only reads.** Arvox never opens, runs, moves, renames or deletes a file while it learns, and it reads Windows settings without changing them. It never reads passwords, cookies or what is inside your files, only their names, sizes and dates.

**It keeps up by itself.** Arvox watches your folders, so a new, renamed, moved or deleted file is known within seconds. Only the folders that changed are looked at again, the app list is refreshed every 10 minutes, and everything is checked once more every 15 minutes.

**It checks new downloads.**

<p align="center"><img src="assets/download-warning.png" width="424" alt="A card from Arvox: Careful with a download. Careful with invoice.pdf.exe: it hides a program behind a document name; it is not signed by its maker."></p>
<p align="center"><sub>A warning card, with an example file name.</sub></p>

- While a file is still downloading, it warns about a program hidden behind a document name, like `invoice.pdf.exe`.
- When it is done, it checks for a program pretending to be a document, a missing or broken signature from its maker, and asks Windows Security to scan it without removing anything. It also notes which site the file came from.
- A risky file is only flagged. Arvox never deletes it. Say "invoice.pdf.exe ko sandbox me check karo" and, after your yes, it opens in Windows Sandbox with the internet off, if Windows Sandbox is turned on in your Windows.
- This is a second look, not an antivirus. Keep Windows Security on.

**Ask it things**

| Say something like | And this happens |
|---|---|
| *"Resume kahan hai"* | Shows where it is. Every path is checked on disk first, and old records are dropped |
| *"Kal ki PDFs dikhao"*, *"is hafte ki badi videos"* | Finds files by day, week or month, by type, place or size |
| *"Kaunse apps install hain"*, *"naye downloads dikhao"* | Lists apps or recent downloads |
| *"PDF kis app se khulti hai"* | Says which app opens that kind of file |
| *"Chrome ka data kahan hai"* | Shows the app's data folder |
| *"Drives dikhao"* | Lists drives and partitions with free space |
| *"Aaj kya kya kiya"* | Lists what Arvox did for you today |
| *"History me React dhoondo"* | Searches browser history, only if you allowed it |

If plain words find nothing, the AI helps turn your sentence into a search. It only searches: it never adds results of its own.

**Your memory**

- It is one file on your PC, in `%LOCALAPPDATA%\Arvox\memory`. It is never sent anywhere.
- It stays across updates. Before Arvox changes how it is stored, it makes a copy, it keeps a daily backup, and if the file is ever damaged, Arvox sets it aside and starts a new one.
- When you uninstall, Arvox asks whether to keep it.
- It is deleted only when you say so: "memory delete karo" shows what will go, and deletes it after your yes.
- **Memory limit:** 500 MB to start. Choose 250 MB to 2000 MB in **Commands**. Near the limit, Arvox tells you and offers to compress it. "Memory compress karo" packs old activity, checks that nothing was lost, and asks first. "Memory kitni hai" shows the size.

## ✨ Pick your style

You say: *"umm bro I can't come tomorrow, not feeling well"*

| Style | What Arvox writes | Best for |
|---|---|---|
| **Chill** | bro i can't come tomorrow, not feeling well | Chats |
| **Clean** | Bro, I can't come tomorrow. Not feeling well. | Everyday writing |
| **Boss** | I won't be able to come tomorrow, as I'm not feeling well. | Email and work |

Boss always writes English, so you can speak Hinglish and send a polished English email.

**Languages:** Hinglish and English for now. Hinglish is always written in English letters, like *"kal milte hain"*.

<details>
<summary><b>Make it yours: shortcut, language and your own words</b></summary>
<br>

Open **Preferences** to:

- **Pick a shortcut.** Choose a suggestion, or press **Change** and make your own. It is always two keys: Ctrl or Shift, then almost any other key, like `Ctrl + D` or `Shift + F8`.
- **Choose Hinglish or English.**
- **Add custom words**, like names Arvox should spell correctly.

<img src="assets/preferences.png" width="420" alt="The Preferences page with shortcut, language, style and switches">

</details>

## 🛟 If something goes wrong

| You see | Do this |
|---|---|
| **Music sounds dull with Bluetooth earphones** | Windows lowers their sound while a mic is on. Turn off **Hey Arvox** in Preferences, or use another mic |
| **"Windows blocked this"** when moving files | Windows' Ransomware protection guards Documents and Pictures. In Windows Security, open Virus & threat protection, then Manage ransomware protection, then Allow an app, and choose Arvox |
| **Mic is off** | In Windows Settings, open Privacy, then Microphone, and turn on "Let desktop apps access your microphone" |
| **API key not accepted** | Copy the key again and paste it fresh |
| **Free limit reached** | Wait a little, or add a key from another provider |
| **Press Ctrl+V to paste** | You changed windows while Arvox was working. Your text is safe, just paste it |
| **Not cleaned** | The cleanup step failed, so you got your exact words instead of losing them |
| The first word is missing | Wait for the bars to appear before you speak |

**What should be free next?** Tell me in **About** inside Arvox, or write to [atharvgupta790@gmail.com](mailto:atharvgupta790@gmail.com).

Still stuck? [Open an issue](https://github.com/Atharv-design/Arvox/issues) and tell me what happened. I read them.

## 🔒 Your privacy

- The mic is on only while you hold the key or test it. If you turn on **Hey Arvox**, it stays on, but your own PC listens for the name. Nothing is saved or sent until it hears "Hey Arvox" or something very close to it. A small light on the pill shows that the mic is in use, and if the name was not there, the words are dropped. 
- **Listen only to my voice:** you read ten short lines once, and Arvox keeps your voice as a list of numbers in one file on your PC. The recordings are not kept, and **Forget my voice** deletes the file. From then on, speech is compared with it before anything is sent. It keeps other people out, but it is not a lock: a good recording of you can still fool it, and a close relative may sound too similar.
- Arvox does not save your voice on your PC or send it to me. It goes to the AI providers whose keys you add, and their terms apply.
- Your keys stay on your PC, in Windows Credential Manager.
- To press a button, Arvox reads the names of the buttons in front of you. This happens on your PC, and no picture of your screen is ever made or sent. If your words do not match a button, the names go to your AI provider, which picks one.
- **Your screen:** when you ask about it, or ask for a guide, the text and button names of the window in front go to your AI provider. Card numbers and what is in password boxes are left out. No picture is made. Do not ask about a window with text you want to keep private.
- **Files:** Arvox looks up file names on your PC. It never reads or sends what is inside them. Only when you sort a folder *by subject*, the file names in it go to your AI provider.
- A suggestion you send from **About** opens in your own email app, so you see it before it goes.

## 🔐 How updates stay safe

- Every update is **signed** with a private key that never leaves my PC. Arvox checks that signature with the public key built into it, and then checks the installer's fingerprint (SHA-256). An update that is unsigned or changed in any way is refused, even if someone took over this GitHub account. This protection is in Arvox 0.18.2 and later.
- On every change, GitHub checks that the update is signed, CodeQL scans the code, and Dependabot watches the libraries Arvox uses.
- Your keys, settings, voice and memory stay through every update.

## 🔄 Update or remove

**Update:** when a new version is ready, a small popup appears above the pill. Click **Update now**, and Arvox does the rest. Your keys and settings stay. Busy? Click **Later**, and it asks again the next day. You can also check yourself, or turn the popups off, in **Preferences > Update notifications**.

**Remove:** open Windows Settings, then Apps, find Arvox and choose Uninstall. It deletes the app, your settings and your saved keys. It asks whether to keep what Arvox learned about your PC, in case you install it again.

## 🧱 How Arvox is built

Arvox is a desktop app in Python 3.12 and Qt (PySide6), shipped with its own private Python, so nothing else needs to be installed.

| Part | What it does |
|---|---|
| **Understanding** (`commands.py`, `wishes.py`, `engine.py`) | Turns what you said into steps. Plain rules come first and the AI is used only when they do not know the answer. Every step gets a risk level, and anything that sends, posts, deletes or pays needs your yes or is never done |
| **Hands** (`auto.py`, `look.py`, `screen.py`, `hands.py`) | Reads buttons and text through Windows UI Automation, presses and types, and checks that each step really happened before saying "done". If it cannot prove it, it says "unsure" |
| **AI** (`ai.py`) | Your keys, one provider after another, with fast handover when one fails or is slow |
| **Voice** (`mic.py`, `wake.py`, `who.py`) | The mic, "Hey Arvox" heard on your PC, and the optional check that it is your voice (a small ONNX model) |
| **PC memory** (`index.py`) | Discovery, download checks and search, kept in SQLite on your PC |
| **Updates** (`update.py`, `signing.py`) | Signed updates from this repository |
| **Installer** (`build/`) | An NSIS installer for your account only, built on Linux |

The full design is in [How Arvox works](docs/SYSTEM_DESIGN.md).

## 📋 Version history

Arvox is built in small steps. Everything below is in the app now. What is not listed here is not built yet. The full list, newest first, is in [CHANGELOG.md](CHANGELOG.md).

| Version | Highlights |
|---|---|
| **0.3.0** | One-file installer, NVIDIA and Google AI Studio, automatic model fallback |
| **0.4.2** | Only Hinglish and English, never Hindi script; Update popups, with a switch in Preferences |
| **0.4.3** | Update news within about 2 minutes of a release; Updates start right from the popup or Preferences |
| **0.4.4** | Much faster: works while you are still speaking; No fixed wait after you let go of the key |
| **0.5.0** | New: say it, and Arvox does it. Hold Ctrl + Shift + A; Open apps and websites, and search Google by voice |
| **0.5.1** | Say it, and Arvox does it. Hold Ctrl + Shift + A; Open apps and sites, or play any video on YouTube |
| **0.5.2** | Suggestions from About open ready to send by email; Say it, and Arvox does it. Hold Ctrl + Shift + A |
| **0.5.3** | On YouTube, just say a name: "CarryMinati"; Videos open in the same tab, not a new one |
| **0.5.4** | Arvox is now officially open source, under GPL-3.0; See the license and copyright in About |
| **0.5.5** | One key for everything: typing and commands; Arvox knows by itself when to write and when to act |
| **0.5.6** | Shortcuts are now just two keys, and you choose them; Arvox knows by itself when to type and when to act |
| **0.6.0** | Say "Hey Arvox" and just talk, no key needed; Hears you better, with far fewer made-up words |
| **0.6.1** | Your free key now lasts longer; FreeLLMAPI added: many free keys in one |
| **0.7.0** | Say "Skip ad" or "Like karo", and it is pressed; Reads the screen on your PC. No picture is made or sent |
| **0.8.0** | Files by voice: "Open my resume", "latest PDF kholo"; Move, copy, rename, make folders. Say "undo" to go back |
| **0.9.0** | Ask about your screen: "Ye page samjhao"; "Dark mode kahan hai?" It draws a circle around it |
| **0.9.1** | Teach "Hey Arvox" your voice: say it five times; Two things at once: "Pause the video and close Chrome" |
| **0.9.2** | Listens only to your voice. Read ten short lines once; Other people and the TV cannot wake it or write with it |
| **0.9.3** | Works in the app you have open, not in Chrome; "Search Riya" searches in WhatsApp when that is open |
| **0.9.4** | Live mode: keep talking, and each thing is done at once; Switch it on in Commands. The normal way stays as it is |
| **0.9.5** | Understands short orders far better, even misheard ones; "Delete last word", "ye line hatao", "sab delete karo" |
| **0.10.0** | Does whole tasks on its own, step by step; Esc or a move of your mouse stops it at once |
| **0.11.0** | Change your mind while it works: "no, the light one"; Add more on the way: "and turn on email alerts too" |
| **0.12.0** | Fills forms and shows them to you before they are sent; Downloads files and tells you where they are |
| **0.12.1** | Uploads the file you name when the Open window comes; Compares prices on the tabs you have open, by itself |
| **0.12.2** | In the Open window only the file you named is chosen; Presses the upload button itself before choosing the file |
| **0.13.0** | "Kal 5 baje dentist ka appointment calendar me daal do"; Shown to you first, and saved only after your yes |
| **0.14.1** | Writes and edits posts, and asks before Post or Save; Opens a person's profile or a company page by name |
| **0.15.0** | Shopping up to the last step: Arvox never pays; Filters, Add to cart and quantity by voice |
| **0.15.1** | A failed model: the next model of that provider answers; A used up or down provider: the next one takes over |
| **0.16.0** | "Open Gmail, YouTube and Calendar": no AI, all checked; Says which one did not open, instead of calling it done |
| **0.16.1** | Fixed: YouTube in a list opens the website |
| **0.17.0** | Checks every important step: done only with proof; Not confirmed? Shown in amber, never as done |
| **0.18.0** | Apps open in the taskbar are used, not opened again; A site already open in a tab: that tab, not a new one |
| **0.18.1** | Finds files by date, type and place: "kal wali pdf"; Knows which app opens a file, and where apps keep data |
| **0.18.2** | Changes in your folders are known within seconds; Warns about a risky download while it is still arriving |
| **0.18.3** | A shorter window with less empty space; Each page is only as tall as it needs to be |
| **0.18.4** | Memory cards no longer say they read the screen; A new README with every feature and version |

<details>
<summary><b>Every change in every version, oldest first</b></summary>

#### 0.3.0
- One-file installer, NVIDIA and Google AI Studio, automatic model fallback

#### 0.4.2
- Only Hinglish and English, never Hindi script
- Update popups, with a switch in Preferences
- Shortcuts start with Ctrl or Shift
- Stronger punctuation

#### 0.4.3
- Update news within about 2 minutes of a release
- Updates start right from the popup or Preferences

#### 0.4.4
- Much faster: works while you are still speaking
- No fixed wait after you let go of the key

#### 0.5.0
- New: say it, and Arvox does it. Hold Ctrl + Shift + A
- Open apps and websites, and search Google by voice
- Say a song or video, and it plays on YouTube

#### 0.5.1
- Say it, and Arvox does it. Hold Ctrl + Shift + A
- Open apps and sites, or play any video on YouTube
- Tell me in About which paid app to make free next

#### 0.5.2
- Suggestions from About open ready to send by email
- Say it, and Arvox does it. Hold Ctrl + Shift + A

#### 0.5.3
- On YouTube, just say a name: "CarryMinati"
- Videos open in the same tab, not a new one
- Chrome comes to the front if it is already open

#### 0.5.4
- Arvox is now officially open source, under GPL-3.0
- See the license and copyright in About

#### 0.5.5
- One key for everything: typing and commands
- Arvox knows by itself when to write and when to act
- Text appears a little faster after you let go

#### 0.5.6
- Shortcuts are now just two keys, and you choose them
- Arvox knows by itself when to type and when to act
- A cleaner, simpler look

#### 0.6.0
- Say "Hey Arvox" and just talk, no key needed
- Hears you better, with far fewer made-up words
- Several steps at once: "Open Notepad and write ..."
- Close, resize and switch windows, tabs and scroll
- "Search" on YouTube shows results, "play" starts a video
- Fixed: an update could stop halfway and break Arvox

#### 0.6.1
- Your free key now lasts longer
- FreeLLMAPI added: many free keys in one
- Shows what to do when a free limit is reached

#### 0.7.0
- Say "Skip ad" or "Like karo", and it is pressed
- Reads the screen on your PC. No picture is made or sent
- Say "Show numbers", then a number, to press anything
- Pause, mute, volume, back and refresh by voice
- No more tick when nothing was done
- Send and delete buttons need your yes. Pay buttons are never pressed
- Uses your fastest key first, then the others

#### 0.8.0
- Files by voice: "Open my resume", "latest PDF kholo"
- Move, copy, rename, make folders. Say "undo" to go back
- "Organize Downloads" sorts it by type or subject
- Several files fit? Say the number
- Deleting asks first and uses the Recycle Bin
- Copy, paste and select all by voice

#### 0.9.0
- Ask about your screen: "Ye page samjhao"
- "Dark mode kahan hai?" It draws a circle around it
- "Chart kaise banau?" It guides you step by step
- Draw circles, arrows and notes that follow the window
- Listen to any answer with Windows' own voice
- Works with every AI provider. No picture of your screen is made
- "Hey Arvox" opens far less often by mistake, and stops 2 seconds after you do
- New stop button beside the waves

#### 0.9.1
- Teach "Hey Arvox" your voice: say it five times
- Two things at once: "Pause the video and close Chrome"
- Faster: a slow AI no longer keeps you waiting
- Open, close and resize apps without using your free AI limit
- "Close YouTube" closes only that tab
- Cleaner animation while Arvox works

#### 0.9.2
- Listens only to your voice. Read ten short lines once
- Other people and the TV cannot wake it or write with it
- Your voice is checked on your PC before anything is sent
- Switch it off in Preferences when somebody else needs it
- Fixed: "Show numbers" by voice, and files with Hindi names
- Understands more commands at once, like "neeche jao" or "gaana band karo"

#### 0.9.3
- Works in the app you have open, not in Chrome
- "Search Riya" searches in WhatsApp when that is open
- "Open Chrome, no no, open Notepad" opens only Notepad
- Finds files about 20 times faster
- "Close everything except Chrome" asks first, then does it
- Presses buttons that are further down the page
- Starts a second AI sooner when the first one is slow
- Fixed: a custom word could appear in text although nobody said it

#### 0.9.4
- Live mode: keep talking, and each thing is done at once
- Switch it on in Commands. The normal way stays as it is
- Fixed: the first word was sometimes cut off
- Fixed: Hinglish was sometimes turned into English
- What you had copied stays safe, also after several texts in a row

#### 0.9.5
- Understands short orders far better, even misheard ones
- "Delete last word", "ye line hatao", "sab delete karo"
- "Undo", "redo" and "new line" while you write
- The first sound of a word is no longer lost

#### 0.10.0
- Does whole tasks on its own, step by step
- Esc or a move of your mouse stops it at once
- Switches settings: "Bluetooth off", "brightness 50"
- Say "wait", "continue", "next step" or "stop" while it works
- Asks before it sends or deletes. It never pays and never touches passwords
- Right click and double click on anything you name
- Selects a word, a line, or everything from one word to another
- Copies an email address, a price or a table from the page
- After "Where is dark mode?" you can say "now enable it"

#### 0.11.0
- Change your mind while it works: "no, the light one"
- Add more on the way: "and turn on email alerts too"
- Type instead of talking: click the pill while it works
- "Volume down" in the middle is done at once, and the work goes on
- A correction still counts in the 90 seconds after it is done
- "Don't press Send" is kept to, whatever the AI wants
- Change what a step by step lesson is about, in the middle of it
- Right click the pill and choose "Type a command" at any time
- Fixed: it could type into the browser's address bar and open a site nobody named
- Fixed: it asked about orders written on a web page, instead of ignoring them
- Fixed: it gave up before looking in menus and settings
- Fixed: it pressed the same thing again and again
- When it cannot see the way, it opens the places it has not tried yet
- Typing into a search box also starts the search
- Works only inside the web page, never in the browser's own menus or settings
- Plain text on the screen is never clicked by mistake
- When it goes in circles, it opens the next likely menu itself
- Switches are set to on or off, never flipped back and forth
- Buttons that delete or send are left alone unless you asked for that
- Fixed: in Chrome, selecting words could select other words

#### 0.12.0
- Fills forms and shows them to you before they are sent
- Downloads files and tells you where they are
- Uploads the file you name, through the Open window
- Finds and compares facts on websites, only from the pages
- "Make notes of this page" and "revision sheet banao"
- Practice quizzes only. A graded test is refused
- Fixed: its own click could look like you taking over
- Fixed: a switch you forbade was reported as set
- Searches by itself when you asked to search
- Looks through the menus itself for what you named
- Knows itself when the task is done, and does not stop early

#### 0.12.1
- Uploads the file you name when the Open window comes
- Compares prices on the tabs you have open, by itself
- Finds its way to a course, a unit or a dashboard section
- "Pro plan ki price batao" reads the line from the page
- Fixed: a name like Mitansh was taken for "mitao" (delete)

#### 0.12.2
- In the Open window only the file you named is chosen
- Presses the upload button itself before choosing the file
- A form is always shown to you before Submit is pressed
- A file is chosen only when every word you said is in its name
- With OneDrive, both Documents folders are searched
- Says done by itself once the download has arrived
- Fills every field you named, then asks before Submit

#### 0.13.0
- "Kal 5 baje dentist ka appointment calendar me daal do"
- Shown to you first, and saved only after your yes
- Google Calendar, Outlook web or your calendar app
- "Calendar me agle Monday dikhao" shows that day
- Changes the time of an entry, and asks before saving
- Fills a meeting's title and place, adds tasks, books the slot you said
- Understands Hinglish times: saade 10, sawa 4, dedh baje, shaam 7
- Fixed: a quiz answer is now chosen the way Windows does it

#### 0.14.1
- Writes and edits posts, and asks before Post or Save
- Opens a person's profile or a company page by name
- Adds the photo you name to a post
- Reels, Messages, Dashboard: goes to the page you say
- Fills in profile details and switches visible settings
- No bulk actions: one follow, like or post at a time
- Fixed: a new calendar time replaces the old one
- Fixed: Arvox stops once a task is added
- Fixed: uploads check the chosen file correctly
- Fixed: old text in a box is replaced, not added to

#### 0.15.0
- Shopping up to the last step: Arvox never pays
- Filters, Add to cart and quantity by voice
- Compares products and names the cheapest
- Reads price, rating and delivery of a product
- Goes to checkout and fills the delivery address
- Stops at payment and shows total and address
- No bulk: one product at a time
- Fixed: photo uploads use the Open window directly

#### 0.15.1
- A failed model: the next model of that provider answers
- A used up or down provider: the next one takes over
- A slow provider gets help from another one at once
- FreeLLMAPI is started in the background when it is closed
- Every AI key now backs up the others
- A slow or failing provider hands over at once
- Paid keys are used only when you choose them

#### 0.16.0
- "Open Gmail, YouTube and Calendar": no AI, all checked
- Says which one did not open, instead of calling it done
- Pay never, send and delete ask: one risk check for all
- The AI can open only what you named
- A stuck step stops by itself and says so
- Steps that need a yes run last
- Keeps speed numbers on your PC, never your words

#### 0.16.1
- Fixed: YouTube in a list opens the website

#### 0.17.0
- Checks every important step: done only with proof
- Not confirmed? Shown in amber, never as done
- Cookie banners: Reject all, never Accept all
- Closes popups in the way, and waits for slow pages
- Error page: reloads once, then tells you
- Sign-in or expired session: asks you to sign in
- Stuck: tries a button that means the same, then asks

#### 0.18.0
- Apps open in the taskbar are used, not opened again
- A site already open in a tab: that tab, not a new one
- Learns your apps, files and downloads, read only
- New downloads are checked, and risky ones are flagged
- "Resume kahan hai": real paths, checked on disk
- Memory stays through updates; only you can delete it
- Compress memory near 500 MB, with nothing lost

#### 0.18.1
- Finds files by date, type and place: "kal wali pdf"
- Knows which app opens a file, and where apps keep data
- Moved folders are known as moved; USB drives too
- Browser download folders are watched too
- Learn my PC, bookmarks and memory limit in Preferences
- The installer asks once whether Arvox may learn your PC
- File commands also find files through Arvox's memory

#### 0.18.2
- Changes in your folders are known within seconds
- Warns about a risky download while it is still arriving
- "Sandbox me check karo": opens a file in Windows Sandbox
- Drives and hidden partitions; apps' programs and settings
- "Aaj kya kya kiya", and browser history if you allow it
- If plain words find nothing, the AI helps search
- Passwords and cookies are never read
- Updates are signed: a changed or unsigned one is refused
- Learn my PC now shows its progress and what it found

#### 0.18.3
- A shorter window with less empty space
- Each page is only as tall as it needs to be
- Files, Live mode and Learn my PC in one card

#### 0.18.4
- Memory cards no longer say they read the screen
- A new README with every feature and version
- New screenshots of the Commands and Preferences pages

</details>

## 🧡 A note from me

<p align="center">
  <a href="https://github.com/Atharv-design/Arvox"><img src="assets/note.svg" width="100%" alt="Hi, I'm Atharv. I'm a growing developer, and I built Arvox so that nobody has to pay for voice typing. If Arvox saves you some time or money, please give it a star. When you are just starting out, that recognition means a lot, and it helps more people find my work. I will keep building more software like this that saves people money. Thank you for being here early."></a>
</p>

<p align="center">The star button is at the top right of this page. ⭐</p>

---

<details>
<summary><b>For developers</b></summary>
<br>

| Folder | What is inside |
|---|---|
| `src/` | The app, written in Python and Qt |
| `build/` | Builds the installer on Linux with `bash build/build.sh` |
| `assets/` | Logo and images |
| `docs/` | [How Arvox works](docs/SYSTEM_DESIGN.md) |

To run it from source on Windows with Python 3.12:

```
pip install -r build/req.txt
python src/arvox.py
```

</details>

## 📜 License

Copyright © 2026 Atharv Gupta. Arvox is free software under the [GNU GPL v3.0](LICENSE), with no warranty.

- **You may** use it, study it, change it and share it.
- **If you share your own version,** keep the copyright notice, say what you changed, and share its full source code under the same license.
- **The name and logo are not included.** Please give your version its own. The rules are in [TRADEMARK.md](TRADEMARK.md).

> [!IMPORTANT]
> Sharing Arvox without following these terms is copyright infringement. I report it, including with DMCA takedown requests to GitHub and other hosts.

Found a security problem? See [SECURITY.md](SECURITY.md). Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md).

Arvox also uses other open source parts, listed in [licenses](licenses/README.txt).
