# Arvox by Atharv Gupta
Say it. It's written. Voice typing for Windows 10 and 11, in Hinglish, Hindi, English and more.

## Install
Run `Arvox Setup.exe`. Arvox opens by itself and shows three steps: mic, AI key, try it.

## Use
Click in any text box, hold Right Ctrl, wait for the bars, speak, release.

- Works with Groq, Google AI Studio, NVIDIA, OpenAI and any OpenAI-style provider.
- Models are found automatically. If one fails, Arvox tries the next, then your other saved keys.
- Fetch models shows every model your key can use. Auto picks for you, or choose your own.
- Drag the pill to move it. Click it to switch Chill, Clean, Boss. Right click for Settings, Try again and Quit.

## Privacy
Your keys are kept in Windows Credential Manager. The mic is on only while you hold the key or test it. Audio is not saved on this PC, but it is sent to the AI providers whose keys you add.

## For developers
`Start Arvox.bat` runs the source with your own Python. The installer files are in `build/`. Design: `SYSTEM_DESIGN.md`.
