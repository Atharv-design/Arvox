# How Arvox works

Hold a key, speak, let go, and clean text lands at the cursor. This page explains the design behind that.

## Goals

| Goal | Target |
|---|---|
| Fast | Text about one second after the key is released |
| Accurate | At least 18 of 20 test sentences correct |
| Free to run | No server. Users bring their own AI key |
| Private | Audio is never written to disk |

## The path of a sentence

```mermaid
flowchart LR
  K[Hold key] --> M[Microphone]
  M --> V{Voice heard?}
  V -- no --> X[Stop, no AI call]
  V -- yes --> S[Speech to text]
  S --> C[AI cleanup]
  C --> G[Safety check]
  G --> P[Paste at cursor]
```

Speech leaves the PC in two places only: speech to text, and AI cleanup or command reading. A command also contacts the site it opens. Both use HTTPS or encrypted gRPC and go straight to the provider the user chose.

## Parts

| File | Job |
|---|---|
| `src/arvox.py` | Window, floating pill, keyboard, clipboard |
| `src/ai.py` | Providers, model lists, fallback |
| `src/rules.py` | The Chill, Clean and Boss rules, and punctuation |
| `src/roman.py` | Turns Hindi, Urdu and other Indian scripts into Roman spelling without AI |
| `src/shortcut.py` | The hold-to-talk shortcut |
| `src/suggest.py` | Sends suggestions from the About page through the user's own email app |
| `src/screen.py` | Knows which window and site is in front and whether the cursor is in a text box, and opens links in the current tab |
| `src/wishes.py` | Recognises questions about the screen, "where is", "how do I" and marks, without AI |
| `src/guide.py` | Reads the window as text, answers, points, teaches step by step, and keeps marks in place |
| `src/files.py` | Finds, opens, moves, renames, sorts and deletes files, with undo |
| `src/shell.py` | Talks to File Explorer and the Recycle Bin |
| `src/look.py` | Finds buttons, links and boxes in the front window and presses them |
| `src/commands.py` | Decides between writing and acting. Runs one or more steps in order |
| `src/mic.py` | Recording and voice detection |
| `src/wake.py` | "Hey Arvox": waits for the name, then lends the open microphone to the recorder |
| `src/who.py` | Compares speech with the user's own voice before anything is sent |
| `src/sound.py` | Finds the order that a misheard text sounds like |
| `src/hands.py` | Selects text, switches settings, moves sliders, copies facts from a page, and checks the result |
| `src/auto.py` | Works towards a goal step by step, with stop, wait, take-over and the safety rules |
| `src/live.py` | Live mode: cuts a recording that never stops into parts |
| `src/voice/` | The voice model (CAM++, 8-bit weights) and the C code that runs it with ONNX Runtime |
| `src/ear/` | The small speech model behind it, in plain C |
| `src/update.py` | Finds and installs updates from the main branch |

## Choosing models

1. Each provider's model list is fetched and kept for a day.
2. Arvox ranks the models that suit voice and text. Users can pick their own.
3. If a model fails, the next one is tried, then the next saved provider.
4. When a model is slow (after about 1.5 seconds), the next one starts beside it and the first answer wins. At most three run at once.
5. A model that reached its limit rests for a while. The last one that worked goes first.
6. A rejected key skips that whole provider.

| Provider | Voice | Text |
|---|---|---|
| Groq | whisper-large-v3, then turbo | gpt-oss, then Llama |
| Google AI | Gemini Flash-Lite, then Flash | Same |
| NVIDIA | Hosted Whisper, then an omni model | gpt-oss, then Llama |
| OpenAI | gpt-transcribe | Mini models |
| FreeLLMAPI | whisper-large-v3, then its own choice | Its fast route, then its smart route |

FreeLLMAPI runs on the user's own PC. Arvox looks for it at 127.0.0.1 on ports 31415 and 3001, and skips it when it is closed.

## Speed

- The connection opens while the user is still speaking.
- When the user pauses with the key down, Arvox already makes the text (`work_ahead`). If nothing more is said, it is ready at release. This runs only with free keys, at most 6 times a minute, and not when few free requests are left for the day.
- Common commands are understood on the PC without AI, also several in one sentence (`several` in `commands.py`). The AI reads a sentence only when a part of it is not clear.
- Noise cancellation was tried before speech to text (a neural one, a classic one, a half mix and a gate). None made Whisper more accurate in a reliable way, and some made it worse, so the sound is sent as it is.
- `speed.json` keeps the timing of the last 30 dictations on the PC. It holds numbers only.
- The microphone is opened through WASAPI, with the older way as a fallback. A slow microphone cuts off the first word.
- Very short text skips the cleanup step when no translation or script change is needed.
- Pasting never waits for the animation.

## "Hey Arvox"

- Off until the user turns it on. A small model on the PC (`src/ear/ear.c`, about 1.7 MB) looks at 1.3 seconds of sound, 12 times a second. A quiet room costs no work.
- A second check follows: the text must really begin with the name, in any of its common spellings. If not, the sound is dropped and nothing is written or done.
- The user can teach it their voice. Five examples are turned into numbers, together with a noisy copy of each, and kept in `voice.json`. From then on two scores count together: how well the word fits, and how much it sounds like the user. On voices it had never heard, this raised recognition from 82 to 96 percent in a quiet room and from 71 to 91 percent in light noise, with fewer false starts. These were computer-made voices, so real numbers will differ.
- The open microphone is lent to the recorder with the last two seconds, so the first word is never lost. Holding the key gains from this too.
- A name heard clearly opens the pill at once. A doubtful one shows only a small light, and the pill opens when the written words really begin with the name. Otherwise everything is dropped.
- The end is noticed by silence: at most 0.9 seconds after a finished command, 2 seconds in every other case, and 3.5 seconds when nothing follows the name. A voice much quieter than the user's, such as a TV, counts as silence.
- The stop button beside the waves ends it at once and uses what was said. Esc drops it.
- A locked PC does not listen to orders.
- The model is Google's speech embedding with a small network on top, trained on computer-made voices and public recordings.

## Only the user's voice

- The user reads the name five times and five sentences. Each sentence becomes 512 numbers, and their average is kept in `voice.json`.
- Every recording is cut at its pauses. Parts that are clearly somebody else are left out. When no part is close enough to the user, nothing is sent and nothing happens.
- The check runs while the user is still talking and takes about 15 ms for each second of speech, so it does not slow anything down.
- "Hey Arvox" is checked before the pill opens. It is so short that it is compared with the sentences and with how the user says the name, which cut false entries from 10 to about 3 of 100 in tests with computer-made voices.
- Measured on recordings of 60 real people it had never heard (AudioMNIST): with 1.5 seconds of speech, a stranger is taken for the user in about 4 of 100 tries, and the user is turned away in fewer than 1 of 100. In noise, the user is turned away in about 4 of 100. Different days, a cold or another microphone make it less exact.
- It is not a password. Commands that delete or send still ask first.

## Misheard orders

- Speech to text has little to go by in an order of one second. "Chrome open kar" often comes back as "room open kar" or "Cromopan gar".
- `sound.py` turns the text into simple sounds and compares it with about 400 known orders. A lost first sound, other vowels and similar consonants cost little.
- It acts only when one order is clearly closest. In a text box, and before closing an app, it must be closer still.
- Measured with Whisper large-v3-turbo on 48 short orders in computer-made Hindi voices: 12 percent were understood before and 69 percent now, none wrongly. Of 4,000 ordinary short sentences, none was taken for an order. The app also gives Whisper the names of common apps, which is not part of these numbers.

## Names as hints, misheard names asked

`hotwords.py`, setting `smart_names` (default on; off gives exactly the old hint and no name questions).

- The speech-to-text hint (Whisper's prompt, at most 300 characters) is filled in a fixed order: the person's custom words, the words Arvox learned they say, the app in front, the parts of the window's title, the names of buttons, links and tabs on the screen, then contacts (most recently used first). A name that does not fit is left out whole; the custom words are never cut for names.
- Nothing is read for it on the critical path: the screen names are the ones `look.live` already read while the person spoke (same window, at most 15 seconds old), and the contact names come from a cache refreshed in the background at most once a minute. Building it takes well under a millisecond.
- Dropped: one letter, numbers only, anything over 40 characters or 5 words (a message or a mail's text), anything with 4 or more digits in a row or 12 or more digits in all (OTPs, card, account and phone numbers), addresses and links, words like password, PIN, OTP or CVV, password fields and the content of text boxes. Hindi-script names are written in Roman letters.
- Privacy: this text stays on the PC, except as the prompt sent with the audio to the speech-to-text provider the person chose, which already hears the audio. It is not stored or logged.
- After speech to text, `suggest()` finds words close to (not equal to) a known contact or screen name, comparing simple Hinglish sound keys (Reya / Riya / रिया) and spelling; the first sound must be alike and common words (kya, ko, bhej) never count. The text itself is never changed. When a WhatsApp message or a Gmail draft is for a name that is not in the contact book, one close name becomes "Did you mean Riya Sharma?" and two or more become a numbered question. A name known as said asks nothing.

## Live mode

- An extra setting, off by default. A tap on the shortcut or "Hey Arvox" starts a session (`live.py`), and holding the shortcut works as before.
- `Cutter` takes a part out of the running recording after a pause of 0.4 seconds, or 0.7 seconds while writing. After 6 seconds of speech a tiny pause is enough.
- One worker turns parts into text, a second one does them in order, and the microphone never stops. When the AI is slow, waiting parts are sent together, which also saves requests.
- Each part is checked for the user's voice before it is sent. Talk that is no order and has no place to be written is ignored.

## Working on its own

- `Worker` in `auto.py` repeats three things: read the window (`read_page`), ask the AI for one step, and do it. After 15 steps it asks whether to go on.
- Between two actions, and while the AI thinks, it looks 30 times a second for a stop, a moved mouse or a pressed key. Keys and clicks made by programs are not counted, so Arvox does not stop itself.
- Before each click the control is looked up again. When it is gone, nothing is pressed.
- The safety rules are code, not only a prompt. Password, code and card fields are refused, and so are pay buttons. Sending and deleting need a yes, which counts for that one button. An "OK" is judged by the text around it.
- Only words the user said can be typed, and only apps and websites the user named can be opened. Text on a page therefore cannot send Arvox somewhere else. It could still mislead the AI into pressing a harmless button.
- "Done" is the AI's own reading of the screen. For switches and sliders, `hands.py` reads the state back from Windows instead.

### Engine

- `engine.py` holds what a command means (`intent`, `entities`), how risky each step is (`level`, `button_level`: read, change, send, money, delete), the policy for each level (silent, yes, never), the order of steps (`order`: steps that need a yes last), the check of a plan the AI made (`vet`: it opens only apps and sites the user named), and the check after opening (`opened`: each app and site must be seen as a window or a browser tab, otherwise it is reported as not seen).
- Several apps and sites in one sentence ("Open Gmail, YouTube and Google Calendar") are read by `open_list` without AI, opened one after another without waiting for each window, and checked together at the end.
- Every step of a job has a time limit (20 seconds for reading the screen, 40 for the AI); Esc and stop end a running step at once.
- Speed numbers (time, steps, screen readings, AI calls) of the last 200 tasks are kept in `engine.json` on the PC. No words are kept.

### What Arvox knows about the PC

- `index.py` has three parts that never act for each other. Discovery (`Discovery`, `Downloads`) only reads: `os.scandir` and `os.stat` over the user's folders and every other fixed drive (AppData, system folders, node_modules and similar are left out), the installed programs in the registry opened for reading, the Start menu and Store apps. A folder whose time did not change is not listed again, so a scan of an unchanged PC only checks folders. Memory (`Memory`) is one SQLite file in `%LOCALAPPDATA%\Arvox\memory`, with a daily backup made by SQLite itself, a copy before every change of its shape (schema migrations), and recovery from the backup when the file is damaged (the damaged file is kept). Search (`find`) answers from memory, checks every path on disk before it is reported, drops records of files that are gone, and gives each answer a confidence.
- Learning starts only after the user allows it ("computer scan karo"); Arvox asks once, well after start and never over the update popup. It runs in the background, gently, and only feeds memory.
- Downloads: a file still arriving (.crdownload, .part, or a size still changing) is partial; a finished one is checked once without running it: a program behind a document name, its Authenticode signature, the site it came from, and Windows Security's scanner with remediation off. Risky files are told to the user; Arvox never deletes or moves them. A new installed program soon after an installer finished is linked to it.
- Updates of Arvox never touch the memory folder. The uninstaller asks whether to keep it (yes by default, always yes when silent). Only "memory delete karo" followed by a yes deletes it. Near the limit (500 MB, `memory_mb` in settings) the user is told the size and the saving; compression packs old activity, makes the file smaller, and checks that every record is still there.

### Verify and recover

- After an important press (post, send, save, follow, like, delete, Add to cart, an upload) the worker takes a snapshot first and looks again afterwards (`confirm`). It needs proof that is new on the page: words such as "Your post is live", "Following" or "Added to Cart", the post text itself, a higher cart count, the file name, or its button gone with the page moved on. With proof the job is Completed; without it, after two looks, it ends as Unverified (amber), never as done.
- Before each step `trouble` looks for things in the way: an error page (one reload, then back, then reported), a page still loading (waited for), a sign-in or an expired session (the user is asked to sign in; Arvox never types there) and a cookie banner (Reject all or only necessary; never Accept all unless the user said so).
- When the worker is stuck, `recover` closes a popup in the way, tries a control that means the same (Save / Done / Update, Cart / Bag, Next / Continue), scrolls to look further, and then asks the user. At most three times a job.
- Opening apps and sites that cannot be seen afterwards is reported in amber as "Opened, not seen yet".

### Calendar

- `cal.py` reads dates and times from Hinglish and English (kal, parso, agle Monday, 25 December, 1/1, saade 10, sawa 4, dedh baje, shaam 7, 3 se 4) on the PC, without AI.
- A new entry is opened already filled in: a Google Calendar or Outlook web link, or a .ics file for the calendar app. It is shown on a card, and Save is pressed only after a yes.
- In the worker, Save, Create, Book, Confirm and Invite on a calendar need a yes. Arvox opens the entry to be changed, puts the time that was said into the time box, presses Create for a new entry, and chooses the time slot that was said.

### Shopping

- `auto.shop_step` does the steps that follow from the user's words: the shop they named, filters by name, star rating and price, the quantity (a list, a box, or the plus and minus buttons), Add to cart, and the way to checkout through the cart.
- `compare_list` and `details` read the products and the product page directly, without AI, and show a card.
- The delivery address is filled from the user's words, shown on a card, and used only after a yes. On the payment page (`pay_page`) the job ends with the total and the address on a card. Pay, Buy now and Place order are never pressed; only Checkout and Proceed to Buy are allowed, and only when the user asked for checkout.

### Profiles and posts

- `auto.social_step` handles the steps that follow from the user's words: the site they named, the person or company to open (search first when it is not on the screen), the post to write or change (through Start a post, or the post's menu and Edit post), the photo they named, and Edit profile before details are filled in.
- Post, Share, Save, Follow, Connect, Like and the like always need a yes, with the post or the details shown on a card. After one such action the job ends, so a second one needs a new request. Requests for many at once ("sabko follow karo") are refused before anything is touched.
- The words of a post or a task are never read as orders: "report bhejna" in a task is not a "send".

### Forms, files and research

- Text that is typed must have been said by the user. Before a Submit or Send button, the filled fields are shown on a card and a yes is needed. Password, PIN, OTP and card fields are never shown.
- Downloads: the press is made, then Downloads is watched for a finished file. Programs need a yes. Uploads: only in the Windows Open window, only a file found by the user's own words, and only with Files by voice on.
- A note that the AI wants to keep must be on the page: every number in it, and most of its words. The final card is made of these notes.
- Notes and revision sheets are written by the AI from the text of the window only, and saved as a text file in Documents, Arvox Notes.
- A page with questions and answers that says it is graded or an exam stops the work. Practice quizzes are fine.

### Talking to it while it works

- `meant` in `auto.py` sorts what is said during a job, on the PC and without AI: a change to the job, a small order of its own, text for the box the user is writing in, or nothing ("hmm, achha"). After a take-over in a text box, words are only written.
- A change is added to the job with the step it came after, and the AI is told that the newest wish overrules older ones. An answer that the AI was still working out is thrown away, and a click that was about to happen is not made.
- "Don't press X" is also checked by the code before each press, until the user takes it back.
- For 90 seconds after the end, words such as "no, the light one" go on with the same job.
- Typed words take the same way as spoken ones. The typing box remembers the window that was in front and brings it back first.

## Staying in the app

- When the key goes down, Arvox notes which app or website is in front (`Spot`). The AI is told its name.
- `stay` in `commands.py` checks the AI's steps. A browser, Google or another app is allowed only when the user named it. Otherwise "search" becomes a search in the app in front.
- `find_in` types only when the cursor is surely in a one-line search field, so nothing lands in a document.

## Understanding the screen

- `read_page` turns the front window into numbered lines: visible ones first, then what is further down. Names, texts, on/off states and the contents of normal text boxes come from UI Automation. Word and Notepad are read through their text pattern. Pieces of one line are joined, and repeats are dropped.
- An answer comes back as text with the numbers of the lines it is based on. Only numbers that exist are marked on the screen.
- "Where is X" is matched on the PC first, then by the AI from the list of names. If X cannot be seen, a lesson starts instead.
- A lesson asks the AI for one step at a time, always with a fresh look at the window. It moves on when the user presses the circled control, presses Enter, or the window changes, and ends after 20 steps.
- `Follower` holds a direct line to each marked control and asks for its place 16 times a second, which costs almost nothing. The whole window is read again only when a control is lost.
- Page content is passed to the AI as data. Nothing in this part can press or type, so text on a page cannot make Arvox act.

## Files

- Works only inside six standard folders and folders the user added. Links that lead out of them do not count, and whole drives, the user folder and Windows folders cannot be added.
- Names are kept in memory and refreshed in the background. Matching happens on the PC. Several good matches are shown with numbers.
- Windows itself moves and copies. A name that is taken gets (2), so nothing is overwritten. Every move, copy, rename and new folder can be undone until Arvox is closed.
- Deleting needs a yes, uses the Recycle Bin, and is refused on drives that have none. Moving more than 10 files and organizing also need a yes.
- Programs and scripts are never opened from a file. File contents are never read.

## Pressing what is on the screen

- Windows UI Automation gives the name, type and place of every control in the front window and its open menus, the same way it does for screen readers. The best match is clicked with the mouse. If something covers it, it is pressed through Windows instead.
- When no name fits, the AI gets the list of names and picks one. The names are passed as data.
- The controls are read again and again while the user talks (`Live`), so a plain request like "Like karo" needs no AI and no waiting. No picture of the screen is made.
- If nothing fits, or for "show numbers", every control gets a number on the screen, and the next words can be that number.
- "Skip ad" waits up to 9 seconds for the button, and checks that it is gone after the click. A tick appears only then.

## Hinglish and punctuation

Whisper hears Hinglish best as Hindi, so its raw transcript often contains Hindi script. Users never see it:

1. The AI is told to use English letters only and is shown worked examples.
2. Every reply is checked. If it contains Hindi script or almost no punctuation, the next model gets a try.
3. If every AI fails, `roman.py` converts the script and basic punctuation is added on the PC.

## Words are never lost

| Problem | What happens |
|---|---|
| Cleanup fails | The words are pasted in English letters with basic punctuation |
| The AI answers instead of cleaning | The reply is rejected by length, and the next model is tried |
| Every voice model fails | The recording stays in memory for "Try again" |
| The user changed windows | The text waits on the clipboard |

## Security

- Keys are stored in Windows Credential Manager, never in a file or log.
- One key writes and acts. At key down, Windows is asked what kind of element has the cursor, never what is written in it. In a text box, only a clear command acts, and the AI is asked when a sentence could be either. When unsure, Arvox writes. "Likho" forces writing and "Arvox" forces acting.
- Spoken commands: the AI only fills in a list of steps, each with an action from a fixed list. `commands.py` allows opening apps and https websites, searching, playing a video, typing text, closing or resizing windows, scrolling, browser tabs, media keys and pressing something visible. No step buys or runs a typed command. File steps have their own fixed list and their own rules, below. A button whose name means send, post, delete or similar is pressed only after a spoken yes within 20 seconds. Pay and buy buttons and password boxes are never touched. Typed text never includes Enter, so nothing is sent. Closing a window is the same as pressing its X.
- The current site is read from the window title, so a bare name works on YouTube and Google. The current tab is reused only when it is empty, a Google page, or YouTube for another video. Anything else opens in a new tab, so unsaved work is never lost.
- For a video, Arvox asks YouTube for the results page and opens the first normal video. If that fails, the results page opens.
- Whisper's own confidence numbers are used to drop words it made up from silence. On Groq a second Whisper listens again without a language hint, but only when the first answer is unsure or looks like English written in Hindi letters. Free limits are small, so this matters. Cleaned text that contains too much that was not said is rejected.
- Dictated text is passed to the AI as data. The AI has no tools, so spoken instructions cannot make it act.
- The keyboard hook looks only for the shortcut. Nothing typed is stored or logged.
- Arvox never asks for admin rights.
- Arvox checks `update.json` on GitHub when it starts and every 2 minutes. A popup offers a new version, but never while the user is talking or in full screen. Users can turn it off.
- An update must come from this repository and match the SHA-256 in `update.json`.
- Error logs hold no speech, text or keys.

## Installing, updating, removing

- The installer is one file with everything inside. It installs for the current user only.
- An update is unpacked next to the old version first. The old one is removed only after that succeeds.
- Keys and settings live outside the app folder, so updates keep them. Uninstalling deletes them.

To publish a version: raise the number in `VERSION`, write what is new in `CHANGELOG.md`, run `build/build.sh`, and push. The build puts `Arvox-Setup.exe` and `update.json` in the top folder. Both must be pushed together. A push without a new installer changes nothing for users.

## Known limits

- The installer is not signed yet, so Windows may show a warning.
- Accuracy depends on the model, the microphone and the language.
- Arvox needs the internet.


## Smart waiting

After every step Arvox waits only until the screen is ready, never a fixed time (`waits.py`). The screen counts as ready when the window in front and its title have stopped changing for a quarter of a second and Windows shows no busy pointer (the spinning or arrow-with-spinner cursor) and no frozen window. A screen that has not changed at all gets a little longer, because the app may simply not have reacted yet. Each wait has a limit: the step's usual time, more for an app that has been slow before (its speed is learned per program in `speed.json`), and never more than 15 seconds. Esc stops a wait at once. Opening an app or a site learns its speed the same way.


## Learning from work

`learn.py` keeps ways that worked, in `learned.json` on the PC. When the worker finishes a job with proof, the steps it took are kept for that site (the host in the address bar) or app, and that goal (lower case, filler words removed). Detours are cut out: a step that returns to a screen seen before removes the steps in between. Steps that need a yes (delete, send, post, follow, buy, pay) are never kept, so they are always asked again; a job that typed into a password field is never kept; bank, payment, wallet, UPI, trading and government sites are never kept.

Next time the same goal at the same place starts, each kept step is tried before the AI and before searching menus, but only when the same button (kind and name) is on the screen now, and through the same safety checks as any other step. If a step does not fit, Arvox goes the normal way and the new way replaces the old one; a way that misses twice is forgotten. If the user says something new during the job, the kept way is dropped.

"Dekh aur seekh" watches the user: a few times a second it reads what Windows says is on the screen, and on each mouse click it notes the named control under the pointer; what was written into a box is noted when the user moves on (never a password box). "Bas, iska naam X rakho" keeps it under that name, and "X chalao" does it again step by step; a shown task never guesses with the AI, it stops and asks to be shown again when the screen is different. "Kya kya seekha hai" lists everything, and "seekha hua X bhool jao" forgets it.

"Wahi file", "usko rename karo", "use Documents me daal do" act on the file Arvox used last (or the file it just found), never on a guess or the Explorer selection.


## Screen cache

`changes.py`. Reading a whole window through UI Automation is the slowest thing a step does, and the worker, "dekh aur seekh" and the checks after a step often read a window that has not changed. Arvox listens to Windows' change events (`SetWinEventHook`, out of context: controls appearing, disappearing, renamed, new values or states, and a new front window) and keeps a counter per top-level window; caret and pointer moves are ignored. `guide.read_page` uses its last reading of a window again only when all of these hold: the same window and title are in front, its counter has not moved since that reading, the reading is under 4 seconds old, and the window has reported changes before (an app that reports nothing is never cached). The counter is taken before reading, so a change during the read means a fresh read next time.

Accuracy is checked as it runs: every third reuse is a fresh read instead, compared with the kept one, and a program whose screen changed without telling Windows is never cached again in that run. After every action of Arvox's own (`auto.settle`) all readings are dropped, so the look after a click is always fresh. Each caller gets its own copy of a reading, so nothing one step changes in it can leak into the next. There is no partial re-read of one part of a window: any change means the whole window is read again, which is slower but cannot miss a change.

## Seeing the screen

`vision.py` and `vision/sight.c`. When a window names nothing to Windows, or a spoken name is not among the controls Windows knows, Arvox takes a picture of that window (GDI `BitBlt`), writes it to a temporary file only for Windows' own offline text reader (`Windows.Media.Ocr`, kept open in one hidden PowerShell so only the first reading is slow), and deletes the file at once. The words found, with their places, are used here only: to click what was named (found again in a fresh picture each time, so a changed layout is followed), and to number words and compact shapes (icons and buttons without text, found by edges in sight.c) for "show numbers". They are never given to an AI: the worker's screen reading (`guide.read_page`) has no picture reading in it. Small grey copies of the window (a quarter of its size, in memory only) taken before and after a worker's step show whether the step changed the screen when its words stayed the same (a check mark, a picture, a canvas); a blinking text cursor is too small to count. Where the text reader is missing, Arvox stops trying for ten minutes and goes on as before.

## Talking back

`reply.py`. When "Arvox talks back" is on, every spoken command gets one short spoken reply. The command starts at once; at the same time the reply is made by the AI provider set in Arvox (the same provider order as commands, not counted as the AI being needed for the command), from what was said, what Arvox is doing, the name the person wants to be called and the manner they chose (friendly, professional, funny, calm, or their own words). It is told to react to feelings first ("sad song" gets care), to be one sentence of at most 16 words, Hinglish in Roman letters (Hindi script is turned into Roman letters if it still comes), and never to claim success: when a command fails, a second reply is made with what really happened. Nothing is fixed or read from a list; when no provider answers within 5 seconds, Arvox stays quiet. The reply is spoken with Windows' own voice (the reading voice and speed in Preferences). It is not spoken while the key is held, stops when the person speaks, and is never made for dictation. What was said goes to the AI provider for the reply, which the setting says.

## Agents

`agents.py`, `agents_ui.py`, `build/mkengine.py`. A built-in agent engine (Apache-2.0; what was changed is listed in `licenses/Engine-changes.txt`) runs as a second process from Arvox's own Python, with its own libraries in the `engine` folder so they never meet Arvox's. It starts when an Agents page is opened, or with Arvox when "Keep agents running" is on, and listens on 127.0.0.1 only, on a free port, behind a new random token each time (requests without it get 401). Windows closes it with Arvox through a job object, also after a crash.

It uses the AI provider picked on the Providers page, or else Arvox's own; the key is handed over in memory and never written to its settings file. Its usage analytics are off and its check of a cloud catalogue the user did not choose is pointed at nothing. Signing in to a data source goes through a small relay on 127.0.0.1 that passes only the two sign-in addresses to the engine, with the token added.

The build takes the engine's source at a fixed commit, leaves out its crypto mining parts, empties its banner, and renames the package and every name in its settings, messages and prompts to Arvox's (the assistant calls itself Arvox). Its Windows libraries are installed with exact versions and SHA-256 from `build/engine-req.txt`. Its native extension is built for Windows by the GitHub Actions workflow `engine-extension.yml` (with the same renaming) and checked by SHA-256.

The window has a sidebar: Arvox's pages (Set up, Commands, Preferences, About) and the agents' pages:
- Chat: talk to the default agent or another one (research, reasoning, monitoring); the last 20 messages are sent, kept only while Arvox runs.
- Agents: new agents from templates, each with Run, Pause or Resume, Task and Delete (asked first).
- Providers: 23 AI providers (cloud ones by key, local ones like Ollama, LM Studio and Jan need none). A key is tested by listing the provider's models before it is kept in Windows' vault; "Use for agents" picks the provider and its best chat model, which can be changed.
- Data sources and channels: connect, sync and disconnect; secrets are typed into hidden fields.
- Logs: actions an agent wants approval for, with Approve (asked again) and Deny, and recent runs.
- Engine: status, start and stop, morning briefing (now, or every morning at 6), deep research with sources, and the shared memory.

"Agent, ..." or "agent se poochho ..." by voice opens the chat and sends it; "agents kholo", "providers dikhao" and the like open a page.

## Hearing reliably

`vad.py` and `voice/vad.c`. The voice engine runs on its own thread, so the microphone's callback only copies the sound and never waits. Silero VAD (MIT, 1.2 MB, the 16 kHz model) is run through the ONNX Runtime that the voice check already uses, from a small C library (`silero.dll`): every 32 ms of sound gets a chance that it is speech, using the model's memory from the step before and the last 64 samples. It costs about 0.1 ms of processor per 32 ms of sound.

It was measured before it was used, on real spoken words and Arvox's commands, mixed with recorded fans, keyboards, rain, clocks, engines and people. A normal voice was heard every time by both. A very soft voice was heard 17% of the time by the old loudness rule and 100% by Silero. Noise alone (fan, keyboard, rain, clock, engine) was taken for speech 8 to 75% of the time by the old rule and never by Silero; a mix of both rules let clock and engine noise in again, so Silero decides alone, and the old rule is used only when the model cannot be loaded.

Silero decides whether anything was said, where the speech begins and ends (the silence around it is cut off), when the speech after "Hey Arvox" has ended, and where live mode cuts one command from the next. The loudness meter on the screen still shows the plain level.

The health monitor counts, for each recording, sound that is exactly zero, clipping, the level, and blocks Windows dropped. When the key was held and nothing was heard, Arvox says why: the microphone sends only silence (muted, or another one is chosen), it is too loud, the voice is very quiet, or there was sound but no voice. When a voice was left out because it was not the user's (only my voice), and when "Hey Arvox" was heard in another voice, a short note says so, at most every two minutes.

Windows' default microphone is read with its own audio interface (IMMDeviceEnumerator). When it changes (a headset plugged in), the sound library is restarted while no microphone is open, so the next recording uses the new one. The "Hey Arvox" listener, whose microphone stays open, checks every 3 seconds and also opens the microphone again after 5 seconds of exact silence.

Words that speech-to-text writes from noise when almost no voice was heard ("Thank you.", "Thanks for watching") are dropped when the voice was shorter than a second (2.5 seconds for the longer ones).

sherpa-onnx and openWakeWord were looked at. sherpa-onnx has no Hindi or Hinglish streaming model of its own; the community ones reported 37 to 47% word errors on Hindi and Hinglish, far worse than Whisper through the provider, and it brings its own ONNX Runtime and 20 to 80 MB models. "Hey Arvox" is already heard on the PC by a model trained on the user's own voice. So only Silero was added.

## Instant commands

`instant.py`. Three paths: hot (short fixed commands heard on this PC), smart (the rules in `commands.py`, no AI: about 1-2 ms on the build machine for common commands) and AI (long or unusual instructions).

The hot path: when the key is released after less than 2.6 seconds of speech (not after Hey Arvox, whose name must be in the text), the recording goes to the speech provider and, at the same time, to Windows' offline recognizer (System.Speech, kept loaded in one hidden PowerShell and started when the key goes down) with a fixed list of English and Hinglish commands: save, close, minimize, maximize, copy, paste, undo, redo, select all, scroll, tabs, volume, play and pause, refresh, back. Each phrase becomes words `commands.py` already understands, so the same rules and checks run (closing with unsaved work still asks). If the PC is at least 85% sure before the provider answers (93% while the cursor is in a text box, and never a single word like "copy" there), the action starts at once. The provider's text, when it comes, is compared by sound; a phrase the PC heard wrong twice is taken off the hot path (`instant.json`, phrases and counts only). Nothing that deletes, sends or pays is on it. It can be turned off in Preferences.

Also: the same steps heard twice in the same window within 1.5 seconds are done once (scrolling, volume, Tab, arrows and numbers can be repeated); commands run one after another in the order said; Esc stops everything as before. The time of each stage (speech to text, PC's ear, understanding, doing, total) is kept for "speed batao" and the diagnostic report.

Cached profiles: per program, whether UI Automation shows anything and where its Save button is. A Save button found once is found again with one FindFirst by its name instead of reading the whole window; an app with no Save button is not read again for 10 minutes.

## Any app, without a list of apps

`universal.py`. Save, search, filling a box, deleting the selected item and copying a page's text do not depend on the app's name. Arvox reads what Windows says about the front window (program, title, class, whether it is a dialog, whether it holds a file) and about the control that has the keyboard (UI Automation's focused element: name, control type, automation id, class, password flag, and which patterns it offers: Invoke, Value, SelectionItem, Text, LegacyIAccessible).

Actions go the most direct way first: the control's own pattern (Invoke to press, Value to set text, SelectionItem for list items), then MSAA through LegacyIAccessible (DoDefaultAction, SetValue) for older apps, then a Windows message to a classic control (WM_SETTEXT, WM_GETTEXT), then the keyboard only where a key means the same in every app (Ctrl + S in a window that holds a file, Delete), and a picture of the screen (OCR) last. pywinauto and pywin32 wrap the same Windows interfaces; Arvox calls them directly, so nothing is added to the installer and start-up stays fast.

- Save: a window that holds a file (its title names one, says Untitled, or shows unsaved changes) goes through `predict.py`. Any other app is saved with its own button named Save, pressed through Invoke; the proof is a Save window, the unsaved mark going away, or the button going away. An app with no such button keeps the old behaviour (its closest Save control is pressed).
- Search: the search box is found by UI Automation in any app (as before); the words about where to search ("is app mein", "yahan") are taken out of what is searched.
- Fill: "file name me report bharo", "jo dialog khula hai usmein file name report bhar do". The File name box of a Windows Save or Open window is filled through Windows; any other box is found by its label, or is the box with the keyboard, or the only box. The box must then hold the text. Password boxes are never filled. Nothing is pressed after filling.
- Delete the selected item: only a list, tree or table item that has the keyboard (an email, a song, a row), never text. Arvox names the item and asks; on yes, Delete is pressed only if the same item still has the keyboard in the same window, and the item must then be gone. If the app asks again, the user is asked again, and only that window's Delete, Yes or OK button is pressed. "Isko delete karo" just after Arvox used a file still means that file (files.py); File Explorer keeps its own file rules.
- Page text: a classic text box's own text (WM_GETTEXT) first, then UI Automation's rows, then OCR. A page with a code, a password or a card number is not copied.

## Knowing what comes next

`predict.py`. Some commands are followed by a window that is always the same for the same state, so Arvox prepares for it instead of waiting to be told. The state comes from the window title alone: untitled ("Untitled", "Document1", "Book1"), a named file, and unsaved changes (a leading `*` or `●`). Fixed rules give what to press and what to expect: a named file with no new name saves with Ctrl + S and nothing else; an untitled file, a new name, a folder or "save as" opens the Windows Save window (Ctrl + S, Ctrl + Shift + S, or F12 in Word, Excel and PowerPoint, whose own Save window has no folder box). The file name and the folder (Desktop, Documents and Downloads, where Windows really keeps them) are worked out before the key is pressed. A name the app suggests is kept unless it is "Untitled" or "*.txt"; with no name said, the file is "Arvox note" with the date and time.

The wait is event-driven: the WinEvent listener in `changes.py` says when the window in front changed, and only then is the screen looked at again (at least every 0.3 s for windows that send nothing). When the Save window comes, its File name box (an Edit in the ComboBoxEx32) gets the name with WM_SETTEXT and Save is pressed with a posted WM_COMMAND, so nothing is typed and the clipboard is not used. A Save window that opens the folder first and needs Save again gets it once more. Done needs proof: the app's title shows the new name, the file is in the folder, or (when closing) the app closed after saving. Otherwise it is Unverified.

Never by itself: "already exists, replace it?" is asked, and Yes is pressed only if that same question is still in front. An app that asks to save while closing is asked about ("save karo", "save mat karo", "rehne do"), and its own button is pressed. Print only opens the Print window.

What happened after each action is noted per app in `predict.json` (app names and counts, no file names, at most 200 rows). An app that keeps showing a Save window gets that expected next time; a lesson never turns a real save into a failure. A Save window that is already open is filled without pressing anything and is not learned from.

## Voice intelligence

`accent.py`. When a short order (at most 6 words) needed the AI and became one safe step (open, close, scroll, a key, a site, a search), the words Whisper heard and the step are kept in `accent.sealed` (DPAPI, this Windows account only). After the same words meant the same step twice, they are done at once without the AI. Steps that depend on the screen, and delete, send, pay or post, are never learned. The words heard most often are added to Whisper's prompt as spelling hints, with the user's custom words.

`offline.py`. When the speech provider cannot be reached (no internet, or the server failed), the recording is given to Windows' own offline recognizer (System.Speech) with a fixed list of phrases: open an app, scroll, new or close tab, volume, media, a key, a number. It never types text. Below 60% confidence it gives nothing, and the usual message is shown.

On key down, Arvox opens the connection to the speech provider in the background (at most once a minute), so the first request does not wait for it. A voice that is not the user's recorded voice is left out, and the pill says so. Speaking or pressing the key stops the reading voice.

## System health and diagnostics

`health.py`. Processor, memory and disk use come from Windows (GetSystemTimes, GlobalMemoryStatusEx, GetDiskFreeSpaceEx), and Arvox's own memory from its process counters. Every 5 minutes the memory is noted; if it rose by more than 150 MB across the last hour, with every step up, the user is told once. "Mic test karo" lists the microphones, records half a second and says if it is silent, loud or clipping. "Internet check karo" checks the connection and every provider with a key. A running flag is written at start and removed on a clean quit; if it is still there on the next start of the same version, Arvox says it closed by itself and offers the stopped task. The error log and the diagnostic report (Documents\Arvox report.txt) pass through `redact`: keys, e-mail addresses, long numbers, phone numbers, secrets in web addresses, passwords and the Windows user name are replaced. The report has settings by name only, never custom words, keys or memory.

## Accessibility

"Is page ko padh ke sunao" reads the window's text with Windows' SAPI voice; the voice and speed (slow, normal, fast) are chosen in Preferences. High contrast follows Windows until the user chooses, and uses black, white and yellow. Bigger text adds two pixels everywhere. Ctrl+Tab and Ctrl+Shift+Tab move between pages, Esc closes the window. The last 30 commands are kept only in memory for "pichle commands dikhao" and are gone when Arvox closes. "Jab main X bolu to Y" saves an alias in `flows.sealed`; saying X then does Y, through the same checks as Y.

## Workflows

`flows.py`. A workflow is a list of steps saved under a name, sealed with DPAPI in `flows.sealed`: commands said the usual way, `if` (words seen on the screen, an app in front, or a variable) with `else`, `repeat`, `wait`, and `set`, which keeps a fact read from the page in a variable for later steps (`{price}`), so a value moves from one app to another. "Workflow banao subah: chrome kholo, phir gmail kholo, agar inbox dikhe to compose kholo warna refresh karo" is understood without AI. A step that sends, posts, deletes, buys or follows is never inside a repeat, and paying is never a step. Each step runs the way the spoken command would, and the worker's own questions (delete, send) still wait for the user, also in a scheduled run. Every confirmed step is a checkpoint; a stopped run goes on after it with "jahan ruka tha wahan se karo". The last 20 runs and five older versions are kept; three templates (research, page note, youtube) take a value when run. Schedules (every day, every week, every few hours, once) run while Arvox is open and not busy; a run missed by more than two hours because the PC was off is skipped.

## Every app and every screen

Before every mouse click, `look.aim` asks Windows what is at that spot (UI Automation's `ElementFromPoint`). The control itself or a part of it (its text, its icon) is a go. A row, page or window around it says nothing, so the click goes ahead as before, and so it does when Windows cannot tell. Another control at that spot means the window moved, changed size or scrolled, or Windows counts pixels another way at its current scale: the control is found again by its name and kind and clicked where it is now; failing that, the spot is tried at the window's scale (`GetDpiForWindow`); failing that, it is pressed through Windows without the mouse (Invoke), or Arvox says something covers it. Arvox.exe declares Per Monitor v2 DPI awareness, so every monitor and scale (100% to 200%, side by side) is counted in real pixels, and the window scrolls and re-measures itself when the scale or resolution changes.

Browsers, and apps built on Chrome (Electron: WhatsApp, VS Code, Discord, Teams), on WebView2 or on Flutter (`screen.slow_to_show`, by the window's class) describe their buttons only when asked, so Arvox waits a little longer and reads again. Every browser's own address bar is known by any of its names (`look.ADDRESS`). Apps that show nothing to Windows get a clear message and keyboard steps instead: "tab dabao", "pichla field", "enter dabao", "escape dabao", arrow keys. Word, Excel, PowerPoint, Outlook, Notepad and VS Code get their own keys by voice (bold, italic, underline, save, new, print, align, font size, new slide, slide show), only inside those apps.

## Reliability and recovery

`trail.py`. Every step of a job is kept with the time, a fingerprint of the screen before and after it (a short hash of the title and text, never the words), its result (`verified` with the proof, `unverified`, `done` when the screen changed, `no change`) and the proof of an important press. When a job ends without being done, or is stopped with Esc, a card shows these steps and what is still left; nothing is guessed.

A press that reaches other people or cannot be taken back (send, post, delete, follow, connect, like, add to cart, save or book) is never pressed a second time on the same page by itself: only a new yes or new words from the user allow it again. When the app a job works in disappears and nothing in the job closed it, it is opened again once and the AI is told to look again; a second time the job stops and says so. When every provider fails because the internet is gone (checked with a quick connection to two well known addresses), the job pauses, says so, and goes on by itself when the internet is back; Esc still stops it. Going on after a stop restores the history and tells the AI which steps after the last checked one were not confirmed.

## Long tasks, search results and English

A sentence longer than 16 words used to be taken as text to type. Now, when nothing is being typed (no text box has the focus) and it holds two or more actions ("kholo", "search", "click", "batao", "link"...), `commands.decide` plans it instead: plain parts are split locally (`several`), and otherwise the whole sentence goes to the AI once, which answers with up to 8 steps, run one after another with the screen settling between them. A long sentence in a text box is still typed.

`look.results` finds the results of a search page: links with a real title, below the search box, without the page's own menus, links under a "Sponsored" label, small links inside a result, or repeats, top to bottom. "Pehla / dusra / last link kholo", "click the first result", "wikipedia wala link kholo" and "open the w3schools result" open one (`result` step, also offered to the AI), by place or by words that must all be in its title or address, and the step counts only when the page then changes.

With the language set to Hinglish, Whisper is told to expect Hindi, so a fully English sentence can come back in Hindi letters ("ओपन क्रोम"). When the words in Hindi letters are English words (`ai.sounds_english`), the same audio is heard once more with the language set to English, and that answer is used only when it is the same sentence, not a translation. A command said in English (`rules.spoken_english`: three or more words and none of the common Hindi words) is answered in English.

## Going on with a stopped task

`resume.py`. After every step of a job, what it knows is written to `resume.sealed` (DPAPI, this Windows account only): the goal and what the user said, the last 40 steps, the facts noted, the answers given and the apps used. A job that finishes, or ends "unsure" (pressed but not confirmed), removes the file. Esc or "stop", a pause that ran out, a problem, or Arvox or the PC closing leave it. "Jahan ruka tha wahan se karo" (or "continue the last task") starts a new worker with that history and the last app brought back to the front; the AI is told that the job stopped and must look at the window again. Every public press found in the old steps (send, post, delete, buy, book, confirm...) is added to the job's never-press list, so going on can never do it twice. When Arvox starts after closing in the middle of a task it says so once and waits; it never goes on by itself. A saved task older than a day is dropped, and "pichhla kaam bhool jao" removes it.

## Tasks across apps

A job keeps the list of programs it has worked in, and the AI sees it. "open" first looks for a window of that app (or one whose title names it) that is already open and brings it to the front, and only opens a new one when there is none. A fact noted on one page ("note", which must be written on that page) may be typed into a text box in another app, but only when the user's words ask to copy, paste, write or put something somewhere, never into a password box, and never a code, an OTP, a password or a card number. Everything else that is typed must still come from the user's own words. A plain "X copy karke Notepad me likho" needs no worker: `wishes.carry_wish` makes three steps, `fact` (the words read from the window, which must stand there word for word, never a code, password or card number), `app` and `write` with those words, so the spoken sentence itself is never what gets written.

## Tasks and two lanes

`tasks.py` (0.40.0). Every order is a task with a cancel token, kept in `tasks.db` (SQLite in Arvox's folder; the title, notes and step lines are sealed with DPAPI, states and times are plain; seven days or 200 rows). A task still running when Arvox or the PC stopped is marked interrupted on the next start.

- Two lanes. The screen lane holds one task at a time, in order; a spoken order goes ahead of other screen work, and other screen work also waits while a job works. The background lane is a pool of three threads for work that needs no screen. `engine.turn()` wraps every spoken command (it replaced the old one-command-at-a-time lock).
- Stepping off the screen. `guide.answer` (questions about the screen) and `hands.notes` read the window, then call `leave_screen()`: the pill is free for the next order while the AI works. What they show afterwards (a card, a tick) waits in the event queue until the person is not speaking, holding the key or typing; marks are dropped when another window is in front by then. Notes take the screen again (`need_screen`) only to open the file.
- Jobs. A job (`auto.Worker`) and a workflow are tasks too. A new job no longer ends the one that is working: the older one is parked (`resume.data_of`) and goes on, newest first, from its own steps once the new one finishes by itself. At most three wait. A job that typed into a password box is never parked.
- Stopping. "Sab roko", Ctrl + Alt + Esc, Esc twice, or Stop all in the tasks panel: every task's token is cancelled, including spoken turns still being understood; the job, the workflow and waiting jobs end; questions waiting for a yes are dropped; Circle to Ask closes. `Router.run` checks the token every 100 ms and gives up an AI call in flight at once (its answer is thrown away). Anything that was waiting to be shown from before the stop is never shown. A stopped task keeps the screen until its own step ends, so the next order never clicks at the same moment.
- "Sab pause karo" pauses jobs and starts nothing new; cards wait. "Sab chalu karo" goes on. "Kya chal raha hai" shows the tasks on a card and in the panel.
- Fair use of free keys: a token bucket per provider (60 a minute, bursts of 15). A busy key sends the call to the next provider; with one provider it waits up to 8 s.
- `firewall()` is the one safety check every press of a job goes through (`auto.weigh`): password boxes and codes are never touched, pay and buy are never pressed, send, post and delete wait for a yes. The rules are the same as before; they now live in one place.

## Keyboard first, hover and drag

`keys.py` (0.41.0). Shortcut tables for browsers, VS Code, Excel, Word, PowerPoint, File Explorer, Notepad, Outlook, Slack, Teams, WhatsApp and Spotify, plus a few sites recognised by the last part of the tab's title (Gmail, YouTube, Google Docs). A job's AI sees only the names ("Shortcuts here: new tab, find on page, ...") and answers `{"do": "keys", "text": "new tab"}`; a name that is not in the table is refused, and keys are never taken from the AI's text. Each shortcut has a risk level like a button: one that sends (Outlook's Ctrl + Enter) asks for a yes bound to its table name; nothing pays; reload, close tab, delete and the address bar are left out. Before every key of a shortcut (ribbon keys like Alt, N, V are pressed one after another): the job's stop gate, the same program still in front, no password box with the focus, and no plain letter while the caret is in a text box.

`hover` moves onto a control (checked like a click) and waits for its menu. `drag` holds the left button on one control and moves to another in small steps; the stop check runs at every step and the button is always released. Dropping on a bin or Delete, or on an upload box, a chat or another window, asks first. `perform` refuses when another program came to the front since the window was read. Long lists in the lines the AI reads (results, files, rows) stop after 30 in a row, with a note to scroll for the rest.

Work that the person did not just ask for (a parked job going on, notes opening their file) waits until they have not typed or moved the mouse for 2.5 s and nothing full screen is in front (`screen.person_free`). A spoken order goes at once. While a job works, a click-through strip at the top says so and how to take over (move the mouse or press Esc).

## App skills

`skills.py` (0.42.0). Typed calls from a fixed list, never code an AI wrote. `skills.wanted` picks the kind from fixed word patterns (Excel words only while Excel is in front; job emails stay with Job Outreach), then one AI call turns the words into `{"skill", "args"}`. `check_args` refuses unknown arguments, enforces types, lengths and allowed values, and requires names, columns, sheets, people and filter values to be words the person said. A skill is done only when its result is read back. A yes is bound to exactly one action for two minutes (`ask_yes` / `confirm`), and runs once.

- Excel: `ps/excel.ps1`, Windows PowerShell on the workbook already open; arguments only in a JSON file, never in the script. The window's title must name the active workbook. Pivot (new sheet; fields read back), sort (asks first, because Excel's Undo cannot undo it; first rows checked), filter (filter state read back), chart (chart count before and after).
- VS Code: tests from the project's own files (npm test, pytest, go test, cargo test), asked once per folder, run with a 15-minute limit; the exit code and the last lines are shown. Palette commands from a list of twelve; the palette's first entry must be that command before Enter.
- Gmail drafts (`mail.py`): IMAP with an app password kept in the Windows Credential Manager. Drafts and All Mail found by their special-use flags. Replies carry In-Reply-To and References, so Gmail threads them. The draft is found again by its Message-ID before it is called saved. SMTP is never used, so Arvox cannot send mail.
- Contacts (`contacts.py`): a sealed book learned only from confirmed addresses and choices; Gmail searched for one name on demand. Two matches are a numbered question with the full address.
- WhatsApp (`whatsapp.py`): WhatsApp's own link with a known number, else its chat search. The chat's name and the box text are read back before asking and again at "haan bhej do"; after Enter the box must be empty.
- Calendar (`calics.py`): the private iCal address, kept in the Credential Manager, read only; daily and weekly repeats.

Job Outreach (0.42.0): an address listed on a company's site, GitHub or Play Store page is "listed, not checked" (amber), because such addresses are sometimes old; green is kept for hiring inboxes, a person's own address and confirmed ones. An address marked as bounced is never offered again, and others at that domain are trusted less. With the person's own Hunter key, the best two unconfirmed addresses are checked with Hunter's verifier; one that does not exist is dropped. LinkedIn's "too many" answer is retried after a short wait, and its sign-in page is never read as the job.

## Browser extension and milestones

0.43.0. Arvox's own Manifest V3 extension (`extension/`), loaded once with Load unpacked; a fixed public key in the manifest keeps its ID (`ddiohalciaheiieklpcigfpaegfolife`) the same on every PC.

- Link: the extension talks only to the native host `com.arvox.bridge`, registered per user (HKCU) for Chrome, Edge, Chromium and Brave at every start, with only this extension's ID in `allowed_origins`. Chrome starts `bridge_host.bat`, which runs `bridge_host.py` on Arvox's own Python. The host connects to the running Arvox on 127.0.0.1 (a random port) and proves itself with a random token from `bridge.sealed`, sealed with DPAPI. No debugging port, no remote code, no `eval`.
- Where it works: only the active tab of the window last used, and only when Arvox asks; never browser pages, never the deny list (banks, UPI and payment gateways, brokers, password managers, sign-in pages). A shop page with a payment form in a frame is left alone: every frame's address is checked, loaded or not.
- Reading (`content.js`, injected on demand): the DOM, open shadow roots and same-origin frames; visible controls with their accessible names, states and boxes, plus short texts. An open modal is read alone. What is on screen comes first, up to 300 controls. Two controls with one name get the card or row they sit in as a hint. Password, card and one-time-code boxes are marked secret and their values are never read. Element numbers live in a map inside the content script (the page is never changed) and are valid for one reading only.
- Acting: by number and reading token. Inside the page it checks again: same reading, same address (an SPA route change refuses old numbers), still connected, same name, enabled, not secret, scrolled into view and not covered (`elementFromPoint`). Typing uses the native value setter and input events (React-safe), or insertText for editable areas, and the value is read back. Watching starts before the action, so a change made inside the click is seen; the proof is what changed. A press that opens another page counts when the tab really moved. When a page ignores script clicks, a real click is made only where Windows names the same control.
- The job: `guide.read_page` uses the extension for Chrome and Edge when it is connected and the tab it sees is the window in front; otherwise (canvas apps like Google Docs, refused pages, no extension) Windows' own reading, as before. Rows carry `web = (token, n, tab)`; `auto.perform` sends them to the page. Every press still goes through the Python firewall first; before a yes card, the button gets a ring on the page.
- Milestones (`planner.py`): an order with two or more joined actions gets one AI call for 2 to 8 milestones `{goal, app, done_when}`. A milestone with words the person did not say is dropped. Milestones run one by one as jobs. A failed one is tried once more with what went wrong, then the person is asked; one that may already have gone out (send, post, submit, pay, delete) is never tried again by itself. "Retry" goes on from the failed one; finished ones are not redone. A finished plan is kept sealed; a later order of the same shape (same apps and action words, only a few words changed) reuses it at once with the new words.
- Voice: the tray and "kya chal raha hai" number live tasks oldest first. "Dusra wala roko" uses the list as it stood about four seconds before, so a task that finishes while the person speaks does not shift the numbers. "Isko pehle karo" puts the newest waiting task first. "Retry" runs the newest failed task once ("phir se karo" still repeats an order).

## Web pages without the extension

0.44.0, agreed by all four reviewers: Chrome 138 and later, and Edge, give Windows a native UI Automation description of the page, so the extension is optional. `webuia.py` adds what the extension had: the deny list on the address bar and on every web document's own address (frames included), at reading time and again at press time; the page's address bound to every row and compared before an action (by site, port, path and query, "#/route" kept), and an unknown address refuses the action; a control found again only when it is clearly the same one (same kind and name, the page's own id when it has one, never two equal ones at similar places); Invoke only when Windows confirms that the control itself is at that point (ElementFromPoint, CompareElements up to four parents), else the checked mouse path. Typing stays real keyboard input. `private/tests/webuia_live.py` checks it on real Chrome and Edge with Arvox's own test page.

## Seeing Arvox work

0.45.0 (Phase 0 of the final plan). `ghost.py` and the `Ghost` sheet: right before each action the job asks Qt to draw Arvox's own pointer gliding to the control, a ring round it and a pill with the step ("Step 3 . Pressing ...", "2/5 . ..." in a plan), waits until Qt confirms the drawing (at most 350 ms, else it goes on without it) and the 240 ms glide, then acts. The press call re-finds the control after the glide; if it moved more than 12 px the pointer follows it first. The sheet lets every click through, never takes focus, never moves the real mouse, leaves the control's centre unpainted (Windows' own check of what is at that point still sees the control), maps monitors with Windows' own rectangles, and is hidden (confirmed by Qt, then DwmFlush) before Arvox compares screen pixels. "Listening" shows at once when the ear hears the name; an order ending in a cancel phrase is dropped (only a bare cancel when dictating into a box; a bare cancel during a job stops the job); the 15-step pause is replaced by a note at 20 minutes and a question at 40.

## Keeping the memory safe

`vault.py`. The memory folder is encrypted with Windows' own Encrypting File System (EFS) where the Windows edition has it (Pro, Education, Enterprise), and in every edition its access list is cut down to the user's account and Windows itself, so a copy taken to another account or PC cannot be read (`protected.json` records what was done). Learned tasks, the daily backup and the lock settings are sealed with DPAPI (`CryptProtectData`), which only this Windows account on this PC can open; old plain files still open and are sealed on the next save.

Deleting the memory or learned tasks, and turning the lock off, needs Windows Hello (face, fingerprint or the Windows PIN, asked through `UserConsentVerifier`) or, where Windows Hello is not set up or was cancelled, an Arvox PIN (4 to 8 digits, kept only as a salted PBKDF2 hash). The lock is on from the start. A delete moves the files into `trash/<time>/` in the same protected folder; "memory wapas lao" brings the newest back within 7 days, and trash older than 7 days is removed for good when the memory starts.

What this cannot do: a program running as the same Windows account can read what that account can read, and the PC's owner can always delete the folder by hand or uninstall Arvox.

## Apps

`apps.py` lists the apps Arvox works in apart from the AI providers, in three groups. Job portals and everyday websites
have no keys: the person signs in on the website in their own browser, and Arvox works there like a person would.
Arvox never reads the browser's saved passwords or cookies, so "signed in" on the Apps page is what the person said
(`apps_signed`), shown as that. Job searches ("Naukri pe python developer jobs dhoondo Mumbai me", "sab job sites pe ...")
become plain search addresses, opened as normal `url` steps; where a portal has no plain search address its jobs page
opens. Applying is never part of a job search: it goes through the normal steps, which ask first. The agents' data
apps (Gmail, Calendar, Slack and the rest) are connected by the agent engine on the Data sources page.

The voice menu next to the logo and the one in Accessibility set the same `a11y_voice`, used for talking back and for
reading aloud; picking in the header says one short line in the new voice.

Every app has one Connect button. A website opens its sign-in page in the person's browser; Arvox then looks only at the
browser windows' titles (what the taskbar shows) and marks the site connected when a new title of that site appears
that is not a sign-in page (an address still loading does not count). Sites whose titles look the same before and after
signing in (WhatsApp Web, for one) are opened but never marked. Agent data apps connect through the engine the way
each needs: an app password (Gmail, Outlook, over IMAP), a token (GitHub, Notion, Slack, OpenWeather), a folder
(WhatsApp export, Obsidian), or the browser's allow-access page (Google, Spotify, Strava, Dropbox), which needs the
provider's client ID once; one Google client covers Calendar, Drive, Contacts and Tasks.

The engine is started with the runtime's own python.exe: inside Arvox, sys.executable is Arvox.exe, which runs Python in
its own process, so starting it again would only find Arvox already running and quit.

## Authorization

Every app connects through one Authorize window (`auth_ui.py`): a request with the app, its permissions and what Arvox
never does (Allow Access, Deny Access); then the real connection for that app; then a check. The method depends on the
app, as not every app offers OAuth:

| Method | Apps | Connected when |
|---|---|---|
| Website sign-in | job portals, websites | the browser showed the site's signed-in page (window titles only) |
| App password | Gmail, Outlook (IMAP) | the agent engine reports it connected after the step |
| Token | GitHub, Notion, Slack, OpenWeather | the same |
| Folder | WhatsApp export, Obsidian | the same |
| OAuth | Google apps, Spotify, Strava, Dropbox | the browser came back through the relay without an error and the engine reports it connected |

The relay records how each OAuth callback ended (the app's own error, such as access denied, or the engine's), so a
refusal shows its real reason. Nothing is shown as Authorized without a passing check; a failure shows the error and
Retry. `auth.py` keeps one record per app (method, permissions, when allowed, when and how checked, last error),
sealed with DPAPI and holding no secret. Connected apps (on the Apps page) shows them with Details, Check and Revoke;
revoking a data app disconnects it in the engine and checks that it is gone.

Arvox's own notes about the engine (starts, stops and why) go to `arvox-notes.log` beside `engine.log`: on Windows the
engine writes `engine.log` from where it was, over lines added by anyone else.

## Job Outreach

`outreach.py` runs five steps on a worker thread and reports each one through `emit`, which `outreach_ui.py` shows live
(steps on the left; on the right the page being read, then every page, search and check):

1. The job post, surest way first: the job board's own public data (LinkedIn's jobs-guest page, Greenhouse, Lever, Ashby,
   Workday, SmartRecruiters, Workable, Naukri, Internshala), then the page's schema.org JobPosting (JSON-LD), OpenGraph and
   Next.js data, then, for pages built by scripts, the page as Edge shows it (`render`: the Edge already on Windows, headless,
   in a fresh temporary profile, one at a time, the whole process tree ended afterwards), then the person's open tab, then a
   public search for that exact job. A job description saved as a PDF or a picture is read on the PC (pypdf, Windows' OCR).
   LinkedIn's hidden Apply address (`linkedin_apply`) and closed jobs (`gone`) are noted.
2. The company's website (`find_site`), each source shown as a note on the detective board (`clue` events): where the
   Apply button leads (`apply_target`: their own site, or the job board's name for them), the site the post states,
   LinkedIn's company page, their Android app on the Play Store (developer website, or the app's name com.x.app -> x.com),
   their GitHub organisation, Clearbit's free autocomplete, their name as a web address (`name_domains`: up to 40, mail
   servers asked 8 at a time), certificate logs (`cert_domains`, crt.sh), and web search last. A guessed domain needs a
   mail server and two signs on its homepage. Then its about, careers, team, contact and privacy pages; every address keeps
   the page it was published on, and a contact form is noted.
3. Who is hiring: the job poster, then public profile search results; a name no source contains is dropped. With no name,
   the likely roles (Head of Engineering, Founder, HR).
4. Every way to reach them (`email`, `routes`), each with where it came from and an honest status: published (post, site,
   Play Store, GitHub) and confirmed (their mail server knows the inbox; nothing is sent) are green; not confirmed and best
   guess are amber. Order: the hiring person's own address, a published hiring inbox, other published addresses, an inbox the
   server confirmed, then the rest. privacy@, noreply@, legal@ and the like are never offered. Port 25 is tried once per run.
   Then the contact form, their own Apply page and LinkedIn. With no address, those routes are shown instead.
5. The email: written from the person's resume only, in their tone and language; missing details become [placeholders].

Only public http(s) addresses are opened (`public_url`; redirects are checked too): never the PC, a router or a private
network. The live view advances only on real events: the detective (five logo bars as a face) speaks, a light sweeps over
the post, the detective board fills, "Most likely them" and a published address get a hand-drawn circle, an envelope opens.
History: "Check bounce" opens a search in the person's own Gmail (Arvox reads nothing there); "It bounced" marks the address
red and offers the next way to reach them.

Arvox never sends. "Open in Gmail" fills Gmail's compose window; the person reads it and presses Send. At most 10 a day,
so their account is not marked as spam. The profile (resume, links, tone) and the history stay on this PC; the Hunter
key is in the Windows Credential Manager. Text from web pages goes to the AI marked as data, never as instructions.

## Circle to Ask

`circle.py`. Ctrl + Alt + Space (a key the keyboard hook reports as `circle`, see `Shortcut.extra`) or the voice command
"screen pe poochho [question]" (`wishes.CIRCLE`, care act `circle`) calls `App.circle()`.

- Arvox's pill is hidden, then every screen is frozen with `QScreen.grabWindow` and shown dimmed in its own overlay (one per screen, so each keeps its own scaling).
- The person draws around something (a tap picks the area around it). The inside stays bright, a light sweeps across it, and the part is cut from the frozen picture at full sharpness.
- A card opens beside it: the picture, quick questions (Explain, Is this real?, Fix this error, Summarize, Translate, What should I reply?), a box to type and a microphone (`mic.open_stream`, then `Router.transcribe`).
- Asking: the router's new task `see` (`ai.pick`) chooses models that can look at pictures (Gemini flash, Llama 4 on Groq or NVIDIA, GPT-4o mini). The picture is sent as a JPEG of at most 1400 pixels, with the words read from it on the PC by Windows' offline reader (`vision.reader`) as a hint. When no provider can see pictures, only those words go to a normal chat model. Follow-up questions keep the conversation.
- What leaves the PC: only the circled part, only when a question is asked, to the person's own providers. The card says which provider got what. The reader's temporary file is deleted at once; the picture lives in memory while the card is open.
- Esc (also through the keyboard hook, when the overlay has no focus), the close button or a right-click ends it.

## Working like Claude (0.47.0)
While a job runs, `arvox.Frame` draws a still orange glow round the window Arvox works in (the window of its latest step, followed
every 250 ms, hidden when minimised), and `arvox.Tab` shows "Arvox is working here" with Stop at the middle of its top edge
("Arvox is waiting for you" while it asks). The glow lets every click through and never takes focus; the tab can be clicked but never
takes focus. The ghost pointer stays on the screen between steps with a short word beside it ("Clicking", "Pressing key", "Thinking").
Safety: before Arvox takes a picture of the window, the pointer and the tab are hidden (the glow is still, so it is the same in the
before and after pictures); words and shapes read from a picture inside Arvox's own tab or pointer word are dropped (`vision.not_ours`);
a control under the tab makes the tab move to the bottom edge before the press. Setting `working_frame` (default on).

## Web work in the background (N2, NVIDIA NOCA's browser controller)
`nocaweb.py` lets a web job work in a background tab, like Claude in Chrome: no real mouse or keyboard, and the person keeps using
another window. The hands are NVIDIA NOCA's browser controller (`src/noca/browser_controller`, unchanged, Apache-2.0; browser-use
0.9.1, NOCA's Windows pin): click by index, type, dropdown options and select, scroll and scroll to text, clean page text, current
state, screenshots, tabs (new, switch, close), downloads with status, copy element text and paste. No HTTPS server, no terminal, no VM.
- The browser is the person's installed Chrome (else Edge) with Arvox's own profile `%LOCALAPPDATA%\Arvox\browser\profile` (Chrome
  136+ refuses remote debugging on the default profile; the person logs in there once: "Arvox browser dikhao" / "chhupao"). It starts
  off the screen without the focus (SW_SHOWNOACTIVATE), DevTools on 127.0.0.1 with a port Chrome chooses (`--remote-debugging-port=0`,
  read from DevToolsActivePort), no `--remote-allow-origins`, no security switches. Nothing is downloaded for the browser itself.
- `nocaweb_worker.py` runs NOCA in a hidden process (CREATE_NO_WINDOW) with its own sys.path, because NOCA imports top-level
  `core`, `services`, `api`, `models`, `utils`; Arvox's own folder is removed from that path. Arvox and the worker talk over its
  stdin/stdout (JSON lines), never a port. A call that does not answer in time ends the worker and its Chrome; Arvox never hangs.
  NOCA is configured only through its documented environment variables and its loaded config object (security and CSP switches off,
  no extra launch flags); its "Linux shared-CDP mode" is turned off in the worker so every system takes NOCA's Windows path.
- Telemetry: `ANONYMIZED_TELEMETRY=false` and `BROWSER_USE_CLOUD_SYNC=false` are set before browser-use is imported; posthog is not
  in the pack at all; browser-use's about:blank animation, which loads a logo from cf.browser-use.com, is turned off in the worker.
- Arvox stays the guard. A reading gives rows (`look.Thing` with `.noca`) that go through the same job, firewall (pay/buy never,
  send/delete ask), typing rules (no password box, no card number) and deny list (bank, payment, password sites) as any page. Before
  every action `nocaweb.perform` checks the firewall again, then the worker reads the tab afresh ("prepare") and finds the element again
  by its identity (tag, kind, name, id, name attribute, href, type); Arvox checks the address (webuia.plain), the fresh label and the
  firewall on it; only then the worker acts ("commit") on that very reading, once, within 6 seconds. Renamed, moved, twin or stale means
  nothing is done and the job looks again or asks. The worker never sends a password box's text and never types into one.
- The ghost pointer points at the element only when the Arvox window is the window in front; otherwise the pointer rests with the
  action's words (`nocaweb.Away` boxes). Page text is data for the AI, never instructions.
- Browser Pack: the ~11 MB of libraries (build/browserpack-req.txt, installed with --no-deps; no playwright, posthog, LLM SDKs, mcp,
  reportlab or pypdf) are not in the installer. `build/mkbrowserpack.py` builds `arvox-browser-pack-<VERSION>.zip` and `.zip.sig`
  (signed like update.json); `browserpack.py` downloads them from the GitHub release only after the person presses Yes on "Download
  Browser Pack, about 11 MB?" ("browser pack download karo"), checks the signature with signing.py's key and the SHA-256 before
  unpacking to `%LOCALAPPDATA%\Arvox\browserpack\<version>`. No or bad signature: refused.
- Setting `background_browser` (default on; used only when the pack and a browser are there). Off or missing: the extension and
  Windows' own reading, exactly as before. Tests: `tests_new/noca_browser1.py` (real Chrome), `private/tests/noca_live_browser.py`.

## NVIDIA NOCA as the hands of jobs (computer controller)
`src/noca` is NVIDIA's NOCA (Apache-2.0), vendored unchanged. `nocabridge.Runtime` builds its computer controller inside Arvox's
process exactly as `computer_controller/core/lifespan.py` does (scheduler, root registry, semantic and visual state stores, strict
reconciler, action coordinator, idempotent mutation service, `Phase1HttpApplicationService`), but with no FastAPI, no HTTP, no port and
no terminal. Its UI Automation reader runs in NOCA's supervised worker process (spawned hidden with `runtime\pythonw.exe`, with a
stand-in `__main__` so `arvox.py` never runs twice); a hung COM call hits its deadline, the worker is replaced (generation + 1) and
Arvox does not freeze. Packaging: wheels in `build/req.txt` (pydantic, pydantic_core, annotated-types, typing-inspection, rfc8785,
google-re2, comtypes, Pillow without its font/AVIF/WebP/CMS parts), `src/noca` copied without tests/docs/scripts/legacy/macos.

Flow of one job step: the AI proposes; `Worker._act` runs the firewall, typing rules, contract and ghost pointer as before; `perform()`
re-finds the control and runs its checks; only then `nocabridge.perform()` takes a fresh NOCA reading of that window (a `state_id`
that expires), matches Arvox's control to one node (same name, fitting role, same place, else Arvox's own way) and submits one action
with an idempotency key. press/switch/select/expand use UIA Invoke/Toggle/SelectionItem/ExpandCollapse, `type` uses ValuePattern
set_text (desktop apps; browser pages keep real keys), the new AI step `set` puts a slider at the number the user said (RangeValue),
`scroll` scrolls the largest scrollable list through the Scroll pattern, and keys, hotkeys, right/double click and drag go through
NOCA's SendInput executor and held-input ledger (released on cancel, error, deadline, `Worker.stop` and exit). Long documents are read
in 4096-character TextPattern pieces up to 20000 characters (`guide.read_page`). Password boxes are protected by NOCA (IsPassword, or
unreadable = protected) and by Arvox before it. `Worker.gate_quick` asks NOCA's session check before every action: on the lock screen
or a UAC prompt (input desktop is not "Default") the job stops with nothing typed. Coordinates are physical pixels: Arvox.exe is
per-monitor-v2 by manifest and NOCA's worker sets it for itself. Results: `Unsupported` (nothing was sent) = Arvox's own way;
`Refused` (stale after one fresh reading, protected, ambiguous, locked, uncertain after dispatch) = never retried another way.
Setting `noca_engine` (default on; off = the old way exactly).

### On the screen, step by step (setting browser_visible, default on)
The Arvox browser window is not kept off-screen: when a job opens a site it comes up once, maximised, and the frame, the "Arvox is
working here" tab and the ghost pointer follow that window (`ghost.owner`). The pointer flies to an element only when the screen point
really shows the Arvox browser (`nocaweb.shows_at`); if the person put another window over it, the job goes on in the tab and the pointer
rests with the action's words. Clicks and typing still go through NOCA over CDP, never through the person's mouse or keyboard.
browser_visible off gives the earlier off-screen background mode.
