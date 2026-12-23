# Arvox: System Design
by Atharv Gupta. Draft 1, 24 December 2026.

"DML p.803" ka matlab hai Developer's Master Library ka PDF page 803.
Library web apps ke liye likhi hai. Tauri, installer aur code signing usme nahi hain, isliye wo hisse is project ke liye alag se decide kiye gaye hain.

## 1. Kya bana rahe hain
Key dabakar bolo, chhodo, aur saaf text wahin likh jaye jahan cursor hai.

| Zaroorat | Target |
|---|---|
| Speed | Key chhodne ke baad 1 second mein text (5 second ki speech) |
| Accuracy | 20 test sentences mein kam se kam 18 sahi |
| Kharcha | Hamara server zero, user ki apni API key |
| Privacy | Audio disk par save nahi hoga |
| Platform | Pehle Windows |

**Version 1 mein nahi hai:** login, cloud sync, history, mobile app, offline mode, team features.

## 2. Bada decision: apna server nahi
App seedha user ke AI provider se baat karega.

- Koi monthly server bill nahi, aur user ki awaaz hamare paas aati hi nahi.
- Ek hi app, andar alag modules. Library bhi yahi kehti hai: monolith se shuru karo (DML p.685).
- Nuksaan: user ko khud key leni padegi, aur hum usage dekh nahi sakte.

## 3. Data ka raasta
```mermaid
flowchart LR
  U((User)) --> K[Hotkey]
  U --> M[Mic + voice check]
  K --> C[Controller]
  M --> C
  C --> P[Cloud pill]
  V[(Windows Credential Manager)] --> A[AI client]
  C --> A
  A -->|HTTPS| S[Speech to text]
  S --> A
  A -->|HTTPS| L[AI cleanup]
  L --> A
  A --> G[Safety check]
  G --> T[Paste at cursor]
```
**Trust boundary:** HTTPS wali do lines. Sirf wahan data PC se bahar jata hai.

## 4. Modules
| Module | Kaam | Kya kabhi nahi karega |
|---|---|---|
| Hotkey | Chuni hui key pakadna | Baaki keys ko save ya log karna |
| Recorder | Mic, awaaz ka level | Key dabaye bina mic kholna |
| AI client | Provider se baat | Key ko log mein likhna |
| Cleanup rules | Chill, Clean, Boss | Provider ki detail jaanna |
| Paster | Clipboard aur Ctrl+V | Galat window mein paste |
| Pill | Har state dikhana | Cursor ka focus lena |
| Settings | Provider, key, shortcut | Key ko file mein likhna |

Provider ek plug ki tarah rahega (ports and adapters, DML p.687). Naya provider jodne par baaki app nahi badlega.

## 5. States
```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Listening: key down
  Listening --> Idle: Esc
  Listening --> Working: key up
  Listening --> Working: 2 minute limit
  Working --> Idle: koi awaaz nahi
  Working --> Done: text paste
  Working --> Error: problem
  Done --> Idle: 0.9 s
  Error --> Idle: 3 s
```
Rule: ek time par ek hi state. Working mein key dobara dabane se naya recording shuru nahi hota.

**Pill ki animation asli data se chalti hai:**
1. Bolte waqt: teri asli awaaz ki wave, recording light aur timer.
2. Key chhodne par: roshni wave ko padhkar text ki lines banati hai.
3. Whisper ka text aate hi: kachche words dikhte hain, "umm" gayab hote hain, roshni upar se guzarti hai.
4. Aakhir mein: green tick aur saaf words ek ek karke. Paste animation ka intezaar nahi karta.
Windows mein animations band hon toh Arvox bhi kam hilta hai.

## 6. Speed budget
Ye andaza hai, 5 second ki speech aur 10 Mbps upload par. Asli number test se bharna hai.

| Kadam | Budget |
|---|---|
| Mic band, audio pack | 50 ms |
| Upload (160 KB) | 130 ms |
| Speech to text | 250 ms |
| AI cleanup | 350 ms |
| Check aur paste | 70 ms |
| Bachat | 150 ms |
| **Total** | **1000 ms** |

Speed ke tareeke:
1. Bolte waqt hi connection khol lena. Bana hua hai.
2. 3 word tak ke text mein cleanup skip, agar style Boss na ho aur script badalni na ho. Bana hua hai.
3. Audio ko FLAC mein chhota karna. Slow internet par upload sabse bada delay banega. Baaki hai.
4. Average ke saath p95 bhi naapna, yaani 100 mein se 95 baar kitna time laga (DML p.674).

## 7. Kuch toote toh
Rule: **user ki boli hui baat kabhi na khoye** (graceful degradation, DML p.692).

| Problem | App kya karega | Status |
|---|---|---|
| AI cleanup fail | Whisper wala seedha text paste | Bana hai |
| AI ne jawab de diya | Bahut lamba output reject, seedha text paste | Bana hai |
| User ne window badli | Text clipboard mein, "Press Ctrl+V" | Bana hai |
| Key galat, limit khatam, internet nahi | Pill par chhota message | Bana hai |
| Provider atak gaya | Timeout | Bana hai |
| Speech to text fail | Agla model, phir agla provider. Sab fail toh audio memory mein, right click mein "Try again" | Bana hai |

### Automatic models aur fallback
1. Har provider ki model list khud fetch hoti hai aur din mein ek baar refresh hoti hai.
2. App khud sahi models chunta hai (Auto). "Fetch models" button se user list dekh kar apna model bhi chun sakta hai. Chuna hua model fail ho toh fallback phir bhi chalta hai.
3. Ek model fail ho toh usi provider ka agla model, phir doosri saved key wala provider.
4. Limit khatam ho toh wo model thodi der ruk jata hai. Jo model chal gaya, agli baar wahi pehle try hota hai.
5. Galat key par us provider ke baaki models try nahi hote.

| Provider | Awaaz | Text |
|---|---|---|
| Groq | whisper-large-v3, phir turbo | gpt-oss, phir llama |
| Google | Gemini Flash-Lite, phir Flash | Wahi |
| NVIDIA | Hosted Whisper (gRPC), phir omni model | gpt-oss, phir llama |
| OpenAI | gpt-transcribe | mini models |

Google ki free key par Google data ko apne products sudharne mein use kar sakta hai. Ye baat setup window mein likhi hai.

### Accuracy
- Key dabane ke baad pill par grey dots dikhte hain. Wave wali lines aane ka matlab mic on hai.
- Key chhodne ke baad 0.2 second aur sunte hain, taaki aakhri word na kate.
- Dheemi awaaz ko bhejne se pehle tez karte hain.
- User apne naam aur khaas words likh sakta hai.

## 8. Security (STRIDE, DML p.803-804)
| Khatra | Arvox mein matlab | Bachav |
|---|---|---|
| Spoofing | Nakli Arvox download | Signed installer, sirf official link |
| Tampering | Update mein milawat | Signed updates, dependency versions pinned |
| Repudiation | Kaunsa build tha, pata nahi | Har release ka GitHub tag |
| Information disclosure | API key ya awaaz leak | Credential Manager, HTTPS only, log mein text nahi |
| Denial of service | Limit ya bill udd jana | 2 minute cap, chup ho toh call nahi |
| Elevation | App ko zyada power | Admin rights kabhi nahi maangna |

**Prompt injection (DML p.789):** boli hui baat ko AI ke liye data maana jata hai, order nahi. AI ke paas koi tool nahi hai, isliye wo sirf text de sakta hai. Phir bhi output user ke document mein jata hai, toh length check lagta hai.

**Keyboard hook:** shortcut ke liye app ko key events milte hain. Antivirus ise shak se dekh sakta hai, isliye code open source hona aur README mein saaf likhna zaroori hai.

**Clipboard:** paste ke time text kuch der clipboard mein rehta hai. Uske baad purana text ya image wapas rakh dete hain.

## 9. Privacy
- **PC par:** settings file, aur key alag se Credential Manager mein. Audio sirf memory mein.
- **Bahar:** awaaz aur text user ke chune hue provider ko. Backup on ho toh fail hone par doosri saved key wale provider ko bhi.
- **Hamare paas:** kuch nahi.
- Launch par simple privacy page chahiye. "100% private" nahi likhna. Data minimisation: DML p.872.

## 10. Testing
| Level | Kya | Tool |
|---|---|---|
| Unit | Style rules, skip rule, length check | pytest, baad mein cargo test |
| Integration | Nakli AI server ke saath poora flow | Fake server |
| Evals | 20 sentences, model ya prompt badalne par har baar (DML p.716) | Eval script |
| Manual | WhatsApp, Gmail, Word, VS Code, Chrome | Asli laptop |

## 11. Tech aur installer
| Hissa | Kya use hua |
|---|---|
| App | Python 3.12, Qt (PySide6 6.8 LTS), Nunito font |
| Launcher | `Arvox.exe`, chhota C program. App isi ke andar chalti hai, isliye Windows mein naam "Arvox" dikhta hai |
| Installer | NSIS. Ek file, admin rights nahi, internet nahi chahiye |
| Kahan install hota hai | `%LOCALAPPDATA%\Programs\Arvox` |
| Settings | `%LOCALAPPDATA%\Arvox\settings.json`. Keys Credential Manager mein |

Installer ka raasta: double click, files copy, shortcuts, app apne aap khulti hai. Update par purana Arvox khud band hota hai. Uninstall poochta hai ki settings aur keys hatani hain ya nahi.

Files: `arvox.py` (window aur pill), `ai.py` (providers aur fallback), `rules.py` (styles), `mic.py` (mic), `build/` (installer).

Tauri abhi zaroori nahi. Installer 23 MB ka hai aur app soft dikhti hai. Mac version ya bahut chhota size chahiye tab sochenge.

## 12. Khule sawaal
1. Hinglish accuracy: kya whisper-large-v3-turbo kaafi hai? Jawab 20 sentences se aayega.
2. "Arvox" naam ka ek Windows voice app pehle se hai (arvox.pro). Launch se pehle naam dobara dekhna hai.
3. Code signing ka kharcha.
4. Google, NVIDIA aur OpenAI ko asli key se check karna baaki hai.
