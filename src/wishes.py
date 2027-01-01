# Copyright (C) 2026 Atharv Gupta
# SPDX-License-Identifier: GPL-3.0-only
"""Recognises what is said about the screen: a question, "where is it", "how do I", or a mark to draw. No AI is needed for this."""
import re

from roman import romanize

DRAW = r"(?P<shape>circle|gola|ghera|box|arrow|teer|highlight|mark|underline)"
MARK = [rf"(?P<what>.+?) (?:pe|par|pr|ko|ke upar|ke aas paas|ke around) (?:ek )?{DRAW}(?: (?:bana\w*|draw|laga\w*|karo|kar do|kardo|kar|do))*",
        rf"(?:draw |put |make )?(?:a |an )?{DRAW}(?: around| on| to| at| over)(?: the)? (?P<what>.+?)"]
NOTE = [r"(?P<what>.+?) (?:pe|par|pr|ke paas|ke bagal me|ke upar) (?:ek )?note (?:likho|likh do|lagao|laga do|karo|daalo)(?: ki)? (?P<text>.+)",
        r"(?:add|put|write|stick) (?:a )?note (?:on|at|near|next to|to)(?: the)? (?P<what>.+?) (?:saying|that says|with) (?P<text>.+)"]
NOTE_TEXT = r"(?i)\bnote\b[\s,]*(?:likho|likh do|lagao|laga do|karo|daalo)(?:\s+ki\b)?[\s,:]*|\b(?:saying|that says)\b[\s,:]*"
CLEAR = (r"(?:(?:sab|saare|saari|sabhi|all|ye|the) )*(?:marks?|circles?|notes?|nishan|arrows?|highlights?|gola|ghera|drawings?)(?: ko)? (?:hata\w*|clear|remove|mita\w*|saaf)(?: (?:kar|karo|kar do|do))*"
         r"|(?:clear|remove|hatao)(?: (?:the|all|sab))* (?:marks?|circles?|notes?|arrows?|highlights?|drawings?)|screen saaf karo")
WHERE = [r"(?:mujhe |zara )?(?P<what>.+?) (?:kahan|kahaan|kaha|kidhar)(?: (?:pe|par|pr))?(?: (?:hai|he|h|hoga|hogi|milega|milegi|milta hai))?(?: (?:dikha\w*|bata\w*|do))*",
         r"(?:mujhe )?(?:dikha\w*|bata\w*) (?:ki )?(?P<what>.+?) (?:kahan|kaha|kidhar) (?:hai|he|h)", r"(?:where is|wheres|where are|where can i find)(?: the| my)? (?P<what>.+)",
         r"(?:show|tell) me where(?: the)? (?P<what>.+?) (?:is|are)", r"(?:point (?:to|at)|show me)(?: the)? (?P<what>.+? (?:button|option|icon|menu|setting|settings))"]
HOW = (r"(?:.+ )?kaise (?!ho\b|hai\b|hain\b|he\b|h\b|tha\b|the\b)\w+.*|(?:how (?:do|can|to|should)|help me|teach me|guide me|mujhe sikha\w*|step by step)\b.*"
       r"|.+ (?:sikha\w*|step by step.*|guide kar\w*)")
SEEN = (r"\b(screen|(?:is|iss|ye|yeh|this|the) (?:page|document|pdf|mail|email|error|message|button|icon|chart|table|website|app|window|file|article|slide|question|code|option|line|paragraph)|isme|isme[in]|yahan|yaha|ye kya|yeh kya"
        r"|what is this|whats this|isko samjha\w*|ise samjha\w*|explain this|read this|ye padh\w*|ise padh\w*|isko padh\w*|summari[sz]e|summary|saransh)\b")
ASKS = (r"\b(kya|what|whats|kaun|konsa|kaunsa|which|kab|when|kitna|kitne|kitni|how many|how much|kaisa|samjha\w*|explain|summar\w*|saransh|padh\w*|read|bata\w*|tell|matlab|meaning|translate|likha|check|dekh\w*|kis|who|kyu\w*"
        r"|kyon|why)\b")
MINE = r"\b(order|delivery|parcel|package|shipment|schedule|meetings?|class|lecture|events?|calendar|time ?table|appointment)\b"
SURELY = r"\bscreen (?:pe|par|me|mein|ko|ka)\b|\bon (?:my|the) screen\b|\bguide me\b|\bstep by step (?:sikha|bata|guide)|\bmujhe sikhao\b"
FILE = r"\b(files?|folders?|pdfs?|documents?|resume|cv|photos?|images?|pictures?|screenshots?|downloads?|notes|assignments?|ppts?)\b"
SHAPES = {"gola": "circle", "ghera": "circle", "circle": "circle", "arrow": "arrow", "teer": "arrow"}
teaching = {"on": False}                # a lesson is running, so "next" and "stop" belong to it



CIRCLE = (r"(?:circle (?:to|and) ask|circle (?:karke|kar ke|kr ke|krke) (?:poochho|pucho|puchho|poocho|batao)|"
          r"screen (?:pe|par|pr) (?:se )?(?:poochho|pucho|puchho|poocho)|screen (?:ke|ka) (?:baare|bare) (?:me|mein|mai) (?:poochho|pucho|puchho|batao)|"
          r"ask about (?:the |my |this )?screen|open circle to ask)(?:[,:]? (?!(?:mat|nahi|nhi|na|mt|don't|dont|not)\b)(?P<q>(?:\S+ ?){1,15}))?")
OUTREACH = (r"(?:(?:is|iss|ye|yeh|this) )?(?:job|naukri|role)(?: ke liye| ka| for)? (?:(?:hiring manager|recruiter|hr) (?:ko )?)?(?:cold )?(?:email|mail) "
            r"(?:likho|likh do|bana do|banao|write|draft karo|draft)"
            r"|(?:write|draft) (?:a |an )?(?:cold )?(?:email|mail) (?:for|to the hiring manager for) (?:this|the) (?:job|role)"
            r"|job outreach(?: (?:kholo|khol do|open|chalu karo|start karo|shuru karo))?|open job outreach")

def about_screen(t, raw, site="", writing=False):
    """The steps for a wish about the screen, or None. t is raw in plain small letters. In a text box these words are usually
    a message to somebody, so there only very clear ones count."""
    if teaching["on"]:
        if re.fullmatch(r"(next|next step|aage|aage badho|aage chalo|agla|agla step|ho gaya|hogaya|kar diya|kardiya|done|ok next|phir|ab kya|now what)( (karo|bata\w*|kya))?", t): return [("step", "next", 0)]
        if re.fullmatch(r"(stop|band karo|bas|bas karo|rehne do|cancel|ruk jao|exit|khatam)( (guide|karo|it))?", t): return [("clear", "", 0)]
    if re.fullmatch(CLEAR, t): return [("clear", "", 0)]
    if writing and not re.search(SURELY, t): return None
    for p in NOTE:
        m = re.fullmatch(p, t)
        if m: return [("mark", ("note", m.group("what"), re.split(NOTE_TEXT, romanize(raw), maxsplit=1)[-1].strip() or m.group("text")), 0)]
    for p in MARK:
        m = re.fullmatch(p, t)
        if m and len(m.group("what").split()) < 7 and not re.search(r"\b(khol\w*|open|email|mail)\b", m.group("what")): return [("mark", (SHAPES.get(m.group("shape"), "box"), m.group("what"), ""), 0)]
    labelled = re.search(r"\b(button|option|icon|menu|settings?)\b", t)
    if not re.search(r"\b(tu|tum|aap|main|hum|ho|bhai log)\b", t) and (labelled or not re.search(FILE, t)):
        for p in WHERE:
            m = re.fullmatch(p, t)
            if m and len(m.group("what").split()) < 8:
                what = " ".join(re.sub(r"\b(ka|ki|ke|wala|wali|button|option|icon|the|ye|yahan|isme|is app me|pe|par)\b", " ", m.group("what")).split())
                return [("show", what or m.group("what"), 0)]
    if re.search(SEEN, t) and re.search(ASKS, t) and not re.fullmatch(HOW, t): return [("ask", raw, 0)]
    if site not in ("YouTube", "Google"):
        if re.search(MINE, t) and re.search(ASKS, t) and re.search(r"\b(mera|meri|mere|my|aaj|kal|today|tomorrow|next|agla|agli|is|ye|the)\b", t): return [("ask", raw, 0)]
        if re.fullmatch(HOW, t): return [("guide", raw, 0)]
    elif re.search(r"\b(guide me|sikha\w*|step by step|yahan|isme|is (?:page|app|site|website))\b", t) and re.fullmatch(HOW, t): return [("guide", raw, 0)]
    return None


# ---------------------------------------------------------------- more than a click
KAR = r"(?: (?:kar|karo|kardo|karde|kr|kro|krdo|kar do|do|de|dena|please|bhai|yaar|zara|na))*"
PE = r"(?: (?:pe|par|pr|ko|wale|wala|wali|button|icon))*"
RIGHT = [rf"(?P<what>.+?){PE} (?P<how>right|double) ?click{KAR}", r"(?:please )?(?P<how>right|double) ?click(?: (?:on|the|karo|kar))* (?P<what>.+?)" + PE + KAR]
UNIT = r"(?P<unit>word|shabd|line|sentence|paragraph|para)"
SELECT = r"(?:select|highlight|mark)"
RANGE = [rf"(?:text )?(?P<a>.+?) se (?:lekar |le kar |leke )?(?P<b>.+?) tak(?: ka| ki| ke| sab| pura| poora| text)*(?: ko)? {SELECT}{KAR}", rf"{SELECT} (?:the )?(?:text )?from (?P<a>.+?) (?:to|till|until|up to) (?P<b>.+)"]
WORDS = [rf"(?:word|text|line|shabd) (?P<what>.+?)(?: ko)? {SELECT}{KAR}", rf"(?P<what>.+?) (?:word|text|shabd|wala text|likha hua|wali line)(?: ko)? {SELECT}{KAR}", rf"{SELECT} the (?:words?|text) (?P<what>.+)"]
ON, OFF = r"(?:on|enable|chalu|chaalu|start|activate)", r"(?:off|disable|bandh?|deactivate)"
SWITCH = [rf"(?P<what>.+?)(?: ko)? (?P<how>{ON}|{OFF}){KAR}", rf"(?:please )?(?:turn |switch )(?P<how>on|off)(?: the| my)? (?P<what>.+)", rf"(?:please )?(?P<how>enable|disable)(?: the| my)? (?P<what>.+)", r"(?:please )?(?:turn|switch)(?: the| my)? (?P<what>.+?) (?P<how>on|off)"]
KNOWN = r"(?:bluetooth|wi ?fi|night light|airplane mode|flight mode|(?:mobile )?hotspot|dark mode|dark theme|light mode|light theme|do not disturb|battery saver|energy saver|location|notifications|transparency effects|game mode|clipboard history|captions?|subtitles?|autoplay)"
NOT_HERE = r"\b(pc|laptop|computer|system|phone|mobile|tv|fan|ac|light|lights|bulb|geyser|gas|motor|camera|screen|file|files|folder|tab|window|app|gate|darwaza|music|song|gaana|video|sound|awaaz|arvox|alarm|timer|recording|meeting|call)\b"
LEVEL = [rf"(?P<what>brightness|volume|awaaz|sound|roshni)(?: ko)? (?P<n>\d{{1,3}})(?: (?:percent|pe|par|pr|tak|parcent))*{KAR}", rf"(?:set |put |make )(?:the )?(?P<what>brightness|volume|sound)(?: to| at)? (?P<n>\d{{1,3}})(?: percent)?"]
FULL = rf"(?P<what>brightness|volume|awaaz|sound|roshni)(?: ko)? (?P<how>full|maximum|max|poora|puri|poori|aadha|aadhi|half|minimum|min){KAR}"
MORE = rf"(?P<what>brightness|roshni)(?: ko)?(?: thoda| thodi)? (?P<how>badha\w*|zyada|increase|up|tez|kam|ghata\w*|decrease|down|low){KAR}|(?P<how2>increase|decrease|lower|raise)(?: the)? (?P<what2>brightness)"
HERE = r"(?:(?:is|iss|ye|yeh|this|the|current) )?(?:page|website|site|webpage|screen|window|app|email|mail|article|tab)"
TAKE = [rf"{HERE} (?:se|par se|pe se|me se|mein se|ka|ki|ke) (?P<what>.+?)(?: ko)? copy{KAR}", rf"yahan se (?P<what>.+?)(?: ko)? copy{KAR}", rf"copy (?:the |all the |all )?(?P<what>.+?) (?:from|on|of) (?:here|{HERE})", rf"(?P<what>(?:.+ )?(?:email(?: id| address)?|phone number|mobile number|contact number|address|price|otp|tracking number|order number|order id|table|heading|title|code))(?: ko)? copy{KAR}"]
MENU = [rf"(?P<a>\w+(?: \w+)?) menu (?:me|mein|se|ke andar)(?: jaa?o| jaake| jaakar| jakar| ja ke| aur)? (?P<b>.+?)(?: (?:pe|par|pr|ko))?(?: (?:click|jao|chalo|khol\w*|open|daba\w*|press|select|chuno)){KAR}", r"(?:from |in )(?:the )?(?P<a>\w+(?: \w+)?) menu (?:click|choose|select|open|press)(?: on)?(?: the)? (?P<b>.+)", r"(?:click|choose|select|open|press)(?: on)?(?: the)? (?P<b>.+?) (?:from|in) (?:the )?(?P<a>\w+(?: \w+)?) menu"]
LONG = r"\b(aur|and|phir|then|uske baad)\b"
TALK = r"\b(kab|kya|kyu\w*|kyon|kaise|kahan|kaun|hai|hain|tha|thi|hoga|hogi|raha|rahi|rahe|gaya|gayi|main|tumne|maine|usne|kal)\b"
SELF = rf"(?P<what>.+?) (?:khud(?: se)?|apne aap|automatically|khudse) (?:kar\w*|kr\w*|kho?l\w*|dhoondh?\w*|chala\w*|bana\w*|laga\w*){KAR}"

THAT = (r"(?:(?:now|ab|ok|please) )*(?:turn |switch )?(?P<how>enable|disable|on|off|click|press|open)(?: on)? (?:it|this|that)(?: (?:now|please))*"
        rf"|(?:(?:ab|now|ok) )*(?:isko|ise|usko|use|ye|yeh|it)(?: ko)? (?P<how2>{ON}|{OFF}|click|press|daba\w*|khol\w*|open){KAR}")


CAL_WORDS = r"\b(calendar|calender|event|meeting|appointment|reminder|schedule|standup|interview|call|class|lecture|exam|birthday|party|deadline)\b"
CAL_MAKE = r"\b(daal\w*|dal do|ad|add\w*|set\w*|laga\w*|bana\w*|create|schedule\w*|book|rakh\w*|save|fix kar\w*)\b"
CAL_SEE = r"\b(?:calendar|calender)\b.*\b(?:dikha\w*|khol\w*|open|show|pe jao|par jao|me jao|dekh\w*)\b|\b(?:dikha\w*|open|show|khol\w*)\b.*\b(?:calendar|calender)\b"


SOCIAL_SITE = r"\b(linkedin|instagram|insta|facebook|fb|twitter|threads)\b"


RESUME = re.compile(r"\b(?:jahan|jaha|jidhar) (?:ruka|ruki|ruke|chhoda|choda) (?:tha|thi|the)\b|\b(?:pichhla|pichla|pichhle|purana|adhura|adhoora|aadha|ruka hua|ruka huwa) (?:kaam|task)\b.*\b(?:pura|poora|continue|karo|kar do|chalu|shuru|wapas|aage)\b|\b(?:continue|resume|finish) (?:the |my )?(?:last|previous|stopped|unfinished) (?:task|job|work)\b|\bresume (?:the |my )?(?:last )?(?:task|job)\b|\bwhere (?:you|it|we) (?:stopped|left off)\b|\b(?:kaam|task) (?:wahin|wahi|waha) se (?:aage|continue|shuru)\b")
RESUME_FORGET = re.compile(r"\b(?:pichhla|pichla|adhura|adhoora|ruka hua) (?:kaam|task)\b.*\b(?:bhool jao|bhul jao|cancel|chhod do|hata do|mat karo|rehne do)\b")


FLOW = r"(?:workflow|work flow|routine|flow)"
FLOW_RUN = r"(?:chalao|chala do|chalana|run karo|run kar do|start karo|shuru karo|karo)"


def flow_values(rest, flow):
    """ "topic python" or "python" for a workflow that needs {topic}. """
    import flows
    need, _ = flows.variables(flow["steps"]); rest = (rest or "").strip(); out = {}
    rest = re.sub(r"^(?:with|ke saath|ke sath|jisme|where|ke liye)\s+", "", rest)
    if not need or not rest: return out
    names = "|".join(map(re.escape, need))
    for m in re.finditer(rf"\b({names})\b\s*(?:=|is|hai|:)?\s*(.+?)(?=\s+\b(?:{names})\b|$)", rest): out[m.group(1)] = m.group(2).strip()
    if not out and len(need) == 1: out[need[0]] = rest
    return out


def flow_wish(t, raw):
    """Workflows: make one, run it, list, history, older version, remove, schedule."""
    import flows
    words = " ".join(romanize(raw).lower().split())
    m = re.match(rf"(?:ek |a |new |naya )?{FLOW} (?:banao|bana do|create karo|save karo|bnao)\s+(?P<n>.+?)\s*(?::|-|\bjisme\b|\bwhich\b|\bthat\b)\s*(?P<s>.+)$", words) \
        or re.match(rf"(?P<n>.+?) naam se (?:ek )?{FLOW} (?:banao|bana do|save karo)\s*(?::|-|\bjisme\b)?\s*(?P<s>.+)$", words) \
        or re.match(rf"(?:create|make|save) (?:a |the )?(?:new )?{FLOW} (?:called|named) (?P<n>.+?)\s*(?::|,|-|\bthat\b|\bwhich\b)\s*(?P<s>.+)$", words)
    if m: return [("flow", ("make", (m.group("n").strip(" ."), m.group("s"))), 0)]
    if re.search(rf"\b(?:mere|my|saare|sab|kaunse|konse|list|show)\b.*\b{FLOW}s?\b|\b{FLOW}s? (?:dikhao|batao|list)\b", t) and not re.search(r"\b(chalao|run|banao|hatao|delete)\b", t):
        return [("flow", ("list", ""), 0)]
    mine = [flows.key(n) for n in flows.names()]
    known = sorted(set(mine) | set(flows.TEMPLATES), key=len, reverse=True)
    name = next((n for n in known if re.search(rf"\b{re.escape(n)}\b", t)), None)
    if not name: return None
    k = re.escape(name); said_flow = re.search(rf"\b({FLOW}|template)\b", t)
    if name not in mine:                                                         # a template only when the word is said: "youtube chalao" still opens YouTube
        m = re.search(rf"\b{k} (?:{FLOW}|template) {FLOW_RUN}\b(?P<v>.*)$|^(?:run|start|use)(?: the)? {k} (?:{FLOW}|template)(?P<w>.*)$", t)
        if not m: return None
        return [("flow", ("run", (name, flow_values(m.group("v") or m.group("w") or "", flows.get(name)))), 0)]
    import commands
    app_like = name in commands.APPS or name in ("youtube", "google", "gmail", "whatsapp", "music", "video", "news")
    if re.search(r"\b(history|itihaas|kab kab|runs)\b", t): return [("flow", ("history", name), 0)]
    if re.search(r"\b(pichla|purana|previous|old|older|last) version\b", t): return [("flow", ("older", name), 0)]
    if re.search(r"\bschedule\b.*\b(hatao|band|cancel|remove|delete)\b|\b(stop|cancel) (?:the )?schedule\b", t): return [("flow", ("unschedule", name), 0)]
    if re.search(rf"\b{FLOW}\b.*\b(hatao|delete|mita do|remove|hata do)\b|\b(delete|remove) (?:the )?{k}\b", t): return [("flow", ("remove", name), 0)]
    if re.search(r"\b(roz|rozana|har|every|daily|kal|tomorrow|baje|o'?clock|ghante|hourly)\b", t) and re.search(r"\b(chalao|chala do|run|karo|kar do|start)\b", t):
        when = flows.when_of(words)
        if when: return [("flow", ("schedule", (name, when)), 0)]
    m = re.search(rf"\b{k}\b(?: {FLOW})?(?: (?:ko|wala|wali))? {FLOW_RUN}\b(?P<v>.*)$|^(?:run|start|do)(?: the| my)? {k}(?: {FLOW})?(?P<w>.*)$", t)
    if m and (said_flow or not app_like):                                         # "chrome chalao" stays Chrome unless "workflow" is said
        flow = flows.get(name); return [("flow", ("run", (flows.get(name)["name"], flow_values(m.group("v") or m.group("w") or "", flow))), 0)]
    return None


def care_wish(t, raw):
    """Health, diagnostics, reading aloud, command history, the person's own words (aliases) and accessibility, by voice."""
    words = " ".join(romanize(raw).lower().split()).strip(" .!?")
    m = re.match(r"(?:hey |ok |hi )?agents?[,:.!]? (?:se )?(?:(?:poochho|pucho|puchho|bolo|kaho|ask|tell|please) )?(?P<q>.+)", raw.strip(), re.I)
    if m and len(m.group("q").split()) >= 2 and not re.fullmatch(r"(?:kholo|khol do|open|dikhao|show|band karo|close)", m.group("q").strip(" .!?").lower()):
        return [("care", ("ask_agent", m.group("q").strip()), 0)]
    if re.fullmatch(OUTREACH, words):
        return [("care", ("outreach", ""), 0)]                                   # the copied job link is used when there is one
    m = re.fullmatch(CIRCLE, words)
    if m: return [("care", ("circle", (m.group("q") or "").strip()), 0)]        # Circle to Ask, with the question when one was said
    if re.fullmatch(r"(?:arvox )?(?:gmail|g mail|email|mail)(?: account)? (?:jodo|jod do|connect karo|connect|link karo|setup karo|set up karo)|connect (?:my )?gmail", words):
        return [("care", ("gmail", ""), 0)]                                     # drafts into Gmail: the address and an app password, asked privately
    if re.fullmatch(r"(?:arvox )?(?:gmail|g mail|email|mail) (?:hatao|disconnect karo|bhool jao|disconnect)|disconnect (?:my )?gmail", words):
        return [("care", ("gmail_off", ""), 0)]
    if re.fullmatch(r"(?:arvox )?(?:google )?(?:calendar|calender)(?: ka link)? (?:jodo|jod do|connect karo|connect|link karo|setup karo)|connect (?:my )?calendar", words):
        return [("care", ("calendar_link", ""), 0)]
    if re.fullmatch(r"(?:arvox (?:ka )?)?(?:chrome |edge |browser )?(?:extension|extention|exten?sion)(?: ko)? (?:jodo|jod do|lagao|laga do|install karo|install|setup karo|set up karo|connect karo|add karo)|(?:install|add|connect|set up) (?:the )?(?:arvox )?(?:browser |chrome |edge )?extension|(?:arvox )?(?:browser|chrome|edge) (?:extension )?(?:jodo|connect karo)", words):
        return [("care", ("extension", ""), 0)]                                 # Arvox's own extension, loaded once from the install folder
    if re.fullmatch(r"(?:arvox )?browser pack(?: ko)? (?:download karo|download kar do|install karo|lagao|laga do|chahiye)|(?:download|install|get) (?:the )?(?:arvox )?browser pack", words):
        return [("care", ("browser_pack", ""), 0)]                              # asks first, with the size; downloads only after Yes (browserpack.py)
    if re.fullmatch(r"arvox (?:ka )?browser (?:dikhao|kholo|show karo|samne lao)|show (?:the )?arvox browser", words):
        return [("care", ("browser_show", ""), 0)]
    if re.fullmatch(r"arvox (?:ka )?browser (?:chhupao|chupao|chhupa do|hide karo|peeche karo)|hide (?:the )?arvox browser", words):
        return [("care", ("browser_show", "off"), 0)]
    if re.fullmatch(r"(?:arvox )?(?:extension|browser extension)(?: ka)? (?:status|chal raha hai\??|connected hai\??|juda hai\??)|is (?:the )?extension connected\??", words):
        return [("care", ("extension_status", ""), 0)]
    m = re.fullmatch(r"(?:(?:agents?|agent ka|agents ka) ?)?(?P<p>chat|agents?|providers?|apps|jobs|data sources?|logs?|engine|briefing|research)(?: (?:page|wala page|section))? (?:kholo|khol do|dikhao|open|show|open karo)|(?:open|show) (?:the )?(?:agents? )?(?P<q>chat|agents?|providers?|apps|data sources?|logs?|engine)(?: page)?|agents? (?:kholo|khol do|open|dikhao|open karo)", words)
    if m:
        page = (m.group("p") or m.group("q") or "agents").replace("agent", "Agent")
        page = {"chat": "Chat", "Agents": "Agents", "Agent": "Agents", "provider": "Providers", "providers": "Providers", "apps": "Apps", "jobs": "Jobs", "data source": "Data sources", "data sources": "Data sources", "log": "Logs", "logs": "Logs",
                "engine": "Engine", "briefing": "Engine", "research": "Engine"}.get(page, "Agents")
        return [("care", ("agents", page), 0)]
    m = re.fullmatch(r"(?:alias|shortcut) (?:banao|bana do|bnao|create karo) (?P<x>.+?) (?:matlab|means|ka matlab|=) (?P<y>.+)|jab (?:main|mai|mein|bhi main) (?P<a>.+?) (?:bolu|bolun|bolu to|kahu|kahun|bolunga)(?: to| toh)? (?P<b>.+?)(?: karna| karo| kar do| kar dena)?|when(?:ever)? i say (?P<c>.+?),? (?:do|then do|you should do|then) (?P<d>.+)", words)
    if m:
        x = (m.group("x") or m.group("a") or m.group("c")).strip(" ,'\""); y = (m.group("y") or m.group("b") or m.group("d")).strip(" ,'\"")
        if x and y and len(x.split()) <= 6: return [("care", ("alias", (x, y)), 0)]
    m = re.fullmatch(r"(?P<x>.+?) (?:alias|shortcut) (?:hatao|hata do|delete karo|remove karo|mita do)", t)
    if m: return [("care", ("unalias", m.group("x")), 0)]
    if re.search(r"\b(?:mere|my|saare|list|show)\b.*\b(?:aliases|shortcuts)\b|\baliases? (?:dikhao|batao)\b", t): return [("care", ("aliases", ""), 0)]
    if re.search(r"\bcommand history\b.*\b(?:saaf|clear|delete|hatao|mita)\b|\b(?:clear|delete) (?:my )?command history\b", t): return [("care", ("forget_history", ""), 0)]
    if re.search(r"\b(?:pichle|pichhle|last|recent|purane)\b.*\bcommands?\b|\bcommand history\b|\bmaine (?:kya kya|abhi) (?:bola|kaha)\b", t): return [("care", ("history", ""), 0)]
    if re.search(r"\b(?:padh(?:ke|kar)? sunao|padh ke sunao|zor se padho|read (?:this |the )?(?:page |screen |it )?(?:out )?a?loud|read (?:this|the) page|is page ko padho|ye page padho|screen padh(?:o| ke sunao)|bol ke sunao)\b", t): return [("care", ("read", ""), 0)]
    if re.fullmatch(r"(?:padhna|bolna|reading) (?:band karo|band kar do|rok do|roko)|stop reading|chup ho jao|chup karo|be quiet", t): return [("care", ("quiet", ""), 0)]
    if re.search(r"\b(?:arvox )?(?:speed|kitna fast|kitni fast|kitna tez|latency|response time)\b.*\b(?:batao|dikhao|kya hai|check|kitni|kitna|hai)\b|\bkitna fast (?:hai|chal raha)\b|\bhow fast\b", t): return [("care", ("speed", ""), 0)]
    if re.search(r"\b(?:diagnostic|diagnostics)\b|\breport banao\b.*\b(?:arvox|problem|error)\b|\b(?:problem|error) report\b", t): return [("care", ("report", ""), 0)]
    if re.search(r"\b(?:mic|microphone|maaik|maik)\b.*\b(?:test|check|jaanch|jaach|theek hai|kaam kar raha)\b|\b(?:noise|shor|awaaz)\b.*\b(?:test|check|kitna|kitni)\b", t): return [("care", ("mic", ""), 0)]
    if re.search(r"\b(?:internet|net|connection|providers?|api)\b.*\b(?:check|status|chal raha|theek|working|test)\b", t): return [("care", ("net", ""), 0)]
    if re.search(r"\b(?:system|pc|computer|laptop)\b.*\b(?:health|status|haal|halat|kaisa chal raha|kitna busy|slow kyu)\b|\bhealth check\b|\b(?:cpu|ram|processor|disk|storage)\b.*\b(?:kitna|kitni|usage|check|batao|status|use)\b|\barvox\b.*\b(?:kitni ram|kitna memory|resource|usage)\b", t): return [("care", ("health", ""), 0)]
    if re.search(r"\bhigh contrast\b", t):
        if re.search(r"\b(?:off|band|hatao|disable|nahi)\b", t): return [("care", ("contrast", False), 0)]
        if re.search(r"\b(?:on|chalu|karo|kar do|enable|laga\w*)\b", t): return [("care", ("contrast", True), 0)]
    if re.search(r"\b(?:padhne|bolne|reading|speech|awaaz)\b.*\b(?:speed|raftaar)\b|\b(?:dheere|tez|slow|fast|jaldi)\b (?:padho|bolo|read|speak)\b", t):
        return [("care", ("rate", -3 if re.search(r"\b(?:dheere|slow|kam)\b", t) else 3 if re.search(r"\b(?:tez|fast|jaldi|zyada)\b", t) else 0), 0)]
    if re.fullmatch(r"(?:arvox (?:ka |ki )?(?:window|settings|setting|preferences)|arvox) (?:kholo|khol do|open karo)|open arvox(?: settings| window| preferences)?", t): return [("care", ("window", ""), 0)]
    return None


def learn_wish(t, raw):
    """Teaching Arvox a task, running a taught task by its name, listing and forgetting learned tasks."""
    import learn
    c = care_wish(t, raw) or flow_wish(t, raw)
    if c: return c
    if RESUME_FORGET.search(t): return [("learn", ("resume_forget", ""), 0)]
    if RESUME.search(t) and not re.search(r"\b(mat|nahi|na)\b", t): return [("learn", ("resume", ""), 0)]
    if re.search(r"\b(dekh|dekho|dekhte raho|dekhte rehna)\b.*\b(seekh\w*|sikh\w*|learn)\b|\bwatch (?:and|&) learn\b|\bmujhse seekh\w*\b|\bmain (?:dikhata|dikhati|sikhata|sikhati) (?:hu|hoon|hun)\b|\bseekhne ka mode\b", t) and not re.search(r"\b(mat|band|nahi|cancel)\b", t):
        return [("learn", ("watch", ""), 0)]
    m = re.search(r"\b(?:iska|is kaam ka|is task ka|isko|iske|is ka)\s+naam\s+(?P<n>.+?)\s+(?:rakho|rakh do|rakhna|rakh de|save karo|hai|kar do)\b|\b(?:yaad rakho|seekh lo|save kar lo|save karo)\s+(?:naam se|is naam se|naam)\s+(?P<m>.+)$|\bnaam\s+(?P<o>.+?)\s+(?:se save karo|se yaad rakho)\b", t)
    if m and not re.search(r"\b(click|menu|button|tab|press|dabao)\b", t): return [("learn", ("save", next(g for g in m.groups() if g).strip()), 0)]
    if re.search(r"\b(seekhna|sikhna|learning|dekhna)\b.*\b(band|cancel|stop|ruk\w*|chhod\w*)\b|\bmat seekh\w*\b", t) and not re.search(r"\b(pc|computer|laptop|scan|index|history|bookmarks?)\b", t):
        return [("learn", ("cancel", ""), 0)]
    if re.search(r"\b(seekhe hue|sikhe hue|seekha hua|learned)\b.*\b(wapas|vapas|restore|back)\b", t): return [("learn", ("restore", ""), 0)]
    if re.search(r"\b(kya kya|kaunse|konse|kon se|kaun se|which|what)\b.*\b(seekha|sikha|seekhe|sikhe|learned|learnt)\b|\b(seekhe|sikhe) hue (?:kaam|tasks?)\b|\blearned tasks\b", t):
        return [("learn", ("list", ""), 0)]
    if re.search(r"\b(seekha hua|sikhaya hua|seekhe hue|sikhe hue|learned|learnt)\b", t) and re.search(r"\b(bhool jao|bhul jao|bhoolo|forget|delete|hata do|mita do)\b", t):
        name = re.sub(r"\b(sab|saare|sare|all|seekha hua|sikhaya hua|seekhe hue|sikhe hue|learned|learnt|tasks?|kaam|bhool jao|bhul jao|bhoolo|forget|delete|hata do|mita do|wala|wali|ko|karo|kar do)\b", " ", t)
        return [("learn", ("forget", " ".join(name.split())), 0)]
    if re.search(r"\bmemory\b.*\block\b|\block\b.*\bmemory\b", t):
        if re.search(r"\b(band|off|hata\w*|disable|nikal\w*)\b", t): return [("learn", ("lock_off", ""), 0)]
        if re.search(r"\b(on|laga\w*|chalu|enable|kar do|karo)\b", t): return [("learn", ("lock_on", ""), 0)]
    got = learn.taught(t)
    if got and learn.goal_key(re.sub(r"\b(sikha hua|sikhaya hua|seekha hua|learned|wala kaam|wala task|chalao|chala do|run|karo|kar do)\b", " ", t)) == learn.goal_key(got[1]):
        return [("learn", ("run", got), 0)]
    return None


def index_wish(t, raw):
    """What Arvox knows about this PC: learning on or off, where something is, apps, downloads, the memory and its size."""
    pc = r"(?:computer|pc|laptop|system|mere pc|mera pc|is pc)"
    if re.search(rf"\b{pc}\b.*\b(scan|index|seekh\w*|samajh\w*|learn)\b|\b(scan|index) (?:karo|kar do|start karo|on karo)\b.*\b{pc}\b|\bsystem index on\b", t) and not re.search(r"\b(band|off|stop|mat)\b", t): return [("index", ("on", ""), 0)]
    if re.search(rf"\b(scan|index|seekhna|learning)\b.*\b(band|off|stop)\b", t) and re.search(rf"\b{pc}|scan|index\b", t): return [("index", ("off", ""), 0)]
    m = re.fullmatch(rf"(?:{pc} (?:me|mein|main) )(?P<x>.+?) (?:kahan|kaha|kidhar) (?:hai|he|h|pada hai|rakha hai|save hai|install hai)\W*|(?P<y>.+?) (?:kahan|kaha) (?:install|save|pada|rakha|stored)(?: hai| he| h| hua hai| kiya hai)?\W*|where is (?P<z>.+?) on (?:my |this )?(?:pc|computer|laptop)\W*|{pc} (?:me|mein) (?P<w>.+?) (?:dhoondh\w*|dhundh\w*|find karo|search karo)\W*", t)
    if m:
        what = re.sub(r"^(?:mera|meri|mere|my|the|wo|woh)\s+", "", next(g for g in m.groups() if g)).strip()
        if what: return [("index", ("where", what), 0)]
    m = re.search(r"\b(?P<x>pdf|docx?|xlsx?|pptx?|txt|jpg|png|mp4|mp3|zip|html|photo|image|video|song|word|excel|ppt|text)\b(?: files?)? (?:kis|kaunse|konse|which)(?: app)?(?: se| me| mein)? (?:khulti|khulta|khulte|open hoti|open hota|opens)", t) or re.search(r"\bwhat opens (?P<x>\w+) files\b", t)
    if m: return [("index", ("assoc", m.group("x")), 0)]
    m = re.fullmatch(r"(?P<x>.+?) (?:ka|ki|ke) (?:data|settings files?|config) (?:kahan|kaha|folder)(?: hai| he| h)?\W*", t)
    if m and not re.search(r"\b(page|site|website)\b", m.group("x")): return [("index", ("appdata", m.group("x").strip()), 0)]
    if re.search(r"\b(partitions?|drives?|disks?)\b", t) and re.search(r"\b(dikhao|batao|list|kitni|kaunsi|konsi|kya kya|show|space)\b", t) and not re.search(r"\b(google drive|kholo|open|format)\b", t): return [("index", ("volumes", ""), 0)]
    if re.search(r"\b(aaj|is hafte|today|this week)?\s*(kya kya kiya|kya kiya|task history|kaam ki history|what did you do)\b", t) and re.search(r"\b(kiya|history|did)\b", t): return [("index", ("tasks", t), 0)]
    if re.search(r"\bhistory\b", t) and re.search(r"\b(seekho|seekh lo|yaad rakho|allow|on karo)\b", t) and not re.search(r"\b(mat|band|nahi|forget|bhool)\b", t): return [("index", ("history_on", ""), 0)]
    if re.search(r"\bhistory\b", t) and re.search(r"\b(mat seekho|band karo|bhool jao|forget|delete|off karo)\b", t): return [("index", ("history_off", ""), 0)]
    m = re.fullmatch(r"(?:browser )?history (?:me|mein) (?P<x>.+?) (?:dhoondh?\w*|dhundh?\w*|search karo|find karo|dikhao)\W*|(?P<y>.*?\b(?:kal|aaj|is hafte)\b.*?) (?:kaunsi|konsi|kaun si|kon si) (?:site|website|page) (?:dekhi|kholi|khola|dekha) thi\W*", t)
    if m: return [("index", ("history", (m.group("x") or m.group("y") or "").strip()), 0)]
    m = re.fullmatch(r"(?P<x>.+?) (?:ko |file ko )?sandbox (?:me|mein) (?:check karo|kholo|chalao|test karo|dekho)\W*", t)
    if m: return [("index", ("sandbox", re.sub(r"^(?:is|ye|yeh|this) ", "", m.group("x")).strip()), 0)]
    if re.search(r"\bbookmarks?\b", t) and re.search(r"\b(seekho|seekh lo|yaad rakho|allow|index|scan)\b", t) and not re.search(r"\b(mat|band|nahi|forget|bhool)\b", t): return [("index", ("bookmarks_on", ""), 0)]
    if re.search(r"\bbookmarks?\b", t) and re.search(r"\b(mat seekho|band karo|bhool jao|forget|nahi)\b", t): return [("index", ("bookmarks_off", ""), 0)]
    when = r"\b(aaj|kal|yesterday|today|is hafte|pichle hafte|this week|last week|is mahine|pichle mahine|this month|last month|is saal|this year)\b"
    kind = r"\b(pdfs?|word|docs?|excel|sheets?|ppts?|presentations?|photos?|images?|pics?|tasveer|videos?|songs?|gaana|audio|zip|notes|resume|setup|installer|files)\b"
    if re.search(kind, t) and (re.search(when, t) or re.search(r"\b(badi|bade|bada|big|large|heavy|bhaari)\b", t) or re.search(r"\b(downloads|desktop|documents|pictures|videos) (?:ki|ke|me|mein|wali|wale)\b", t) and re.search(r"\b(dikhao|batao|list|kahan|kaha|dhoondh?\w*|find|show)\b", t)) and re.search(r"\b(dikhao|batao|list|kahan|kaha|dhoondh?\w*|find|show|konsi|kaunsi|which)\b", t) and not re.search(r"\b(kholo|open|delete|hatao|move|bhejo|rename)\b", t):
        return [("index", ("context", raw), 0)]
    if re.search(r"\b(kaunse|konse|kon se|kaun se|which|list|sare|saare|installed)\b.*\bapps?\b|\bapps?\b.*\b(install hai|installed|list)\b", t) and not re.search(r"\b(kholo|band|delete|hatao)\b", t): return [("index", ("apps", ""), 0)]
    if re.search(r"\b(naye|nayi|new|latest|recent|last|pichle)\b.*\bdownloads?\b|\bdownloads?\b.*\b(dikhao|batao|list|check)\b", t) and not re.search(r"\b(kholo|open|folder)\b", t): return [("index", ("downloads", ""), 0)]
    if re.search(r"\b(arvox )?memory\b", t):
        if re.search(r"\b(wapas|vapas|restore|undo|back)\b", t): return [("index", ("restore", ""), 0)]
        if re.search(r"\b(safe|surakshit|secure|protected|encrypt\w*|suraksha)\b", t): return [("index", ("protection", ""), 0)]
        if re.search(r"\block\b", t): return None
        if re.search(r"\b(compress|chhota|choti|kam karo|compact)\b", t): return [("index", ("compress", ""), 0)]
        if re.search(r"\b(delete|mita\w*|hata\w*|reset|clear|saaf)\b", t): return [("index", ("forget", ""), 0)]
        if re.search(r"\b(kitni|size|kitna|status|dikhao|batao)\b", t): return [("index", ("size", ""), 0)]
    return None


SHOP_WORDS = r"\b(amazon|flipkart|myntra|meesho|ajio|nykaa|croma|snapdeal|jiomart|bigbasket|blinkit)\b"


def shop_wish(t, raw):
    """Shopping steps go to the worker, which stops before payment: ("work", raw)."""
    import auto
    if re.search(auto.CART, t) or re.search(auto.CHECKOUT, t) or auto.qty_of(raw) and re.search(r"\b(kar do|karo|kardo|set|badal\w*|change)\b", t): return [("work", raw, 0)]
    if re.search(r"\bfilters?\b", t) and re.search(r"\b(laga\w*|on|karo|kar do|select|apply)\b", t): return [("work", raw, 0)]
    if re.search(r"\b(compare|tulna|sabse sasta|sabse saste|cheapest|sasta kaunsa)\b", t) and re.search(r"\b(products?|items?|kaunsa|konsa|wala)\b", t) and not re.search(r"\btabs?\b", t): return [("work", raw, 0)]
    if re.search(r"\b(product|item|isk[aie]|iska)\b", t) and len([k for k, (ask, _) in auto.DETAILS.items() if re.search(rf"\b(?:{ask})\b", t)]) >= 2 and re.search(r"\b(batao|bata do|tell me|kya hai)\b", t): return [("work", raw, 0)]
    if re.search(SHOP_WORDS, t) and re.search(r"\b(search|dhoondh?\w*|dhundh?\w*|khoj\w*|dikhao|find)\b", t): return [("work", raw, 0)]
    if re.search(r"\b(address|pincode|pin code)\b", t) and re.search(r"\b(bhar\w*|likh\w*|daal\w*|fill)\b", t) and re.search(r"\b(delivery|order|checkout|shipping)\b", t): return [("work", raw, 0)]
    return None


def social_wish(t, raw):
    """Profiles and posts go to the worker, which shows everything before it goes out: ("work", raw)."""
    import auto
    if auto.bulk(raw): return [("work", raw, 0)]                                                     # the worker says why it does not do this
    if re.search(r"\b(?:post|caption|tweet)\s+(?:\w+\s+){0,2}?(?:likh\w*|kar\w*|bana\w*|daal\w*|edit\w*|badal\w*|share|publish|write|create|update|sudhar\w*)\b|\b(?:post|caption)\s*[:\-]|\b(?:likho|likh do|write)\s*[:\-]", t) and not re.search(r"\bpost office\b", t): return [("work", raw, 0)]
    if auto.target_of(raw): return [("work", raw, 0)]
    if re.search(r"\b(follow|unfollow|connect)\b", t) and re.search(r"\b(karo|kar do|kardo|karna|request bhejo)\b", t): return [("work", raw, 0)]
    if re.search(r"\b(profile|bio|headline|intro)\b", t) and re.search(r"\b(bhar\w*|likh\w*|update|edit|badal\w*|change|daal\w*)\b", t): return [("work", raw, 0)]
    if re.search(SOCIAL_SITE, t) and re.search(r"\b(reels?|explore|messages?|inbox|notifications?|feed|dashboard|analytics|insights|profile|settings|stories|story|jobs|network|my network|saved)\b", t) and re.search(r"\b(kholo|khol do|dikhao|dikha do|pe jao|par jao|open|dekho|chalo)\b", t): return [("work", raw, 0)]
    if re.search(SOCIAL_SITE, t) and re.search(r"\b(private|public|activity status|visibility|privacy|setting\w*)\b", t) and re.search(r"\b(on|off|band|chalu|karo|kar do)\b", t): return [("work", raw, 0)]
    return None


def calendar_wish(t, raw):
    """("event", raw) for a new entry, ("cal_view", raw) for a date to look at, or None."""
    import cal
    if re.search(r"\b(kab|kya|kaun|kitne|when|what)\b|\?", t): return None                        # a question, not an entry
    if re.search(CAL_MAKE, t) and (re.search(CAL_WORDS, t)) and cal.event(raw) and not re.search(r"\b(edit|badal\w*|change|shift|move|hata\w*|delete|cancel)\b", t): return [("event", raw, 0)]
    if re.search(CAL_SEE, t) and not re.search(CAL_MAKE, t) and re.search(r"\b(aaj|kal|parso|today|tomorrow|week|hafta|hafte|din|day|date|mahina|month|agle|next|pichle|last|this|is|somvar|mangal\w*|budh\w*|guru\w*|shukra\w*|shani\w*|ravi\w*|monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may|june|july|august|september|october|november|december|\d+)\b", t): return [("cal_view", raw, 0)]
    return None


NOTE_IT = rf"(?:(?:is|iss|ye|yeh|this|the|current) )?(?:page|website|site|article|chapter|pdf|lecture|video|screen|topic|lesson)?(?: (?:ka|ke|ki|se|from|of))? ?(?P<kind>short notes|notes|note|revision (?:notes|sheet|document|doc)|revision)(?: (?:bana\w*|likh\w*|tayyar kar\w*|nikaal\w*|create|make|karo|kar do|do))+{KAR}|(?:make|create|write)(?: me)? (?:a )?(?P<kind2>notes|revision (?:notes|sheet|document)|revision document)(?: (?:of|from|for|on) (?:this|the) (?:page|website|site|article|chapter|pdf|lecture|topic|lesson))?"


CARRY_TO = re.compile(r"(?P<src>.+?) (?:ko )?copy(?: (?:karke|kar ke|karo|kar|kar do|kardo|karkr))?(?: (?:aur|and|phir|then|fir))? (?:(?:usko|use|ise|isko|it|wo|woh|that) )?(?:(?:in|into|to) )?(?P<app>[a-z0-9][a-z0-9 ]{1,28}?) ?(?:me|mein|main|mai|pe|par|in|into|to)? (?:paste|likh\w*|daal\w*|dal do|dal de|chipka\w*|write|type|put)(?: (?:it|karo|kar do|kardo|karde|do|de|dena|please|there|wahan))*")
CARRY_EN = re.compile(r"copy (?P<src>.+?) and (?:paste|write|type|put) (?:it )?(?:in|into|to) (?P<app>[a-z0-9][a-z0-9 ]{1,28})")
NOT_APPS = r"\b(folder|desktop|downloads?|documents?|drive|pendrive|usb|pictures|music|videos|file|files|pdf|photos?|this|is|yahan|here|box|search|address bar|chat|message|whatsapp|email|mail|gmail)\b"


PLACE_WORDS = {"pehla": 1, "pehli": 1, "pehle": 1, "first": 1, "1st": 1, "ek": 1, "dusra": 2, "doosra": 2, "dusri": 2, "doosri": 2, "dusre": 2, "second": 2, "2nd": 2,
               "teesra": 3, "tisra": 3, "teesri": 3, "third": 3, "3rd": 3, "chautha": 4, "chauthi": 4, "fourth": 4, "4th": 4, "paanchva": 5, "fifth": 5, "5th": 5,
               "last": -1, "aakhri": -1, "akhri": -1, "aakhiri": -1, "top": 1}
RESULT_THING = r"(?:search )?(?:link|result|website|site|webpage|web page|page)"
RESULT_DO = r"(?:kholo|khol do|khol de|kholna|open(?: karo| kar do| kardo)?|click(?: karo| kar do| kardo)?|pe click karo|par click karo|pe jao|par jao|dabao|daba do|chalao|visit karo|pe chalo)"
RESULT_ES = [re.compile(rf"(?:(?:is|iss|ye) )?(?:search )?(?:me |mein |ka |ki |ke )?(?P<n>\w+) {RESULT_THING}(?: (?:ko|pe|par))? {RESULT_DO}(?: (?:please|bhai|na))*"),
             re.compile(rf"(?:open|click|click on|go to|visit|tap|tap on|press)(?: the)? (?P<n>\w+) (?:search )?(?:link|result|website|site)"),
             re.compile(rf"(?P<w>[a-z0-9][a-z0-9 .]{{1,30}}?) (?:wala|wali|wale|ka|ki) {RESULT_THING}(?: (?:ko|pe|par))? {RESULT_DO}(?: (?:please|bhai|na))*"),
             re.compile(rf"(?:open|click|click on|go to|visit)(?: the)? (?P<w>[a-z0-9][a-z0-9 .]{{1,30}}?) (?:link|result|website)")]


def result_wish(t):
    """A result of the search page in front: by its place ("pehla link kholo", "open the second result") or its words ("wikipedia wala link kholo")."""
    for e in RESULT_ES:
        m = e.fullmatch(t)
        if not m: continue
        if "n" in m.groupdict() and m.group("n"):
            n = PLACE_WORDS.get(m.group("n"))
            if n is None and m.group("n").isdigit() and 0 < int(m.group("n")) < 20: n = int(m.group("n"))
            if n is None: continue
            return [("result", "", n)]
        w = re.sub(r"^(?:the|is|ye|wo|woh)\s+", "", (m.group("w") or "").strip())
        if w and w not in PLACE_WORDS and not re.search(r"\b(this|is|ye|is page|current|naya|new|next|agla|pichla|previous)\b", w): return [("result", w, 0)]
    return None


def carry_wish(t):
    """A fact from the page that is open, written into another app: [("fact", what), ("app", name), ("write", "")]."""
    m = CARRY_TO.fullmatch(t) or CARRY_EN.fullmatch(t)
    if not m: return None
    app = re.sub(r"^(?:the|my|a|new|naya|nayi|ek)\s+|\s+(?:app|me|mein|main|file)$", "", m.group("app").strip()).strip()
    src = re.sub(r"^(?:(?:is|iss|ye|yeh|this|the|current|yahan|here) )?(?:page|website|site|screen|tab|window)?\s*(?:se|ka|ki|ke|par se|pe se|from)?\s+", "", m.group("src").strip()).strip()
    src = re.sub(r"\s+(?:from|on) (?:this|the) (?:page|website|site|screen)$", "", src).strip()
    if not src or not app or len(app.split()) > 3 or re.search(NOT_APPS, app) or re.search(r"\b(file|files|folder|pdf|photo|photos|image)\b", src): return None          # files go to the file steps
    return [("fact", src, 0), ("app", app, 0), ("write", "", 0)]


def by_hand(t, raw, writing=False):
    """The steps for a right click, a selection, a switch, a level, a menu, or something to copy. None when it is none of these."""
    t = re.sub(r"^(?:(?:bhai|bro|please|zara|arvox|hey|ok) )+", "", t)
    if not writing:
        c = carry_wish(t) or result_wish(t)
        if c: return c
    import apps
    c = apps.job_wish(t)                                                          # a job search, even with the cursor in a box: it names a portal and says find
    if c: return c
    if re.fullmatch(OUTREACH, t): return [("care", ("outreach", ""), 0)]            # "is job ke liye email likho", even in a box
    m = re.fullmatch(CIRCLE, t)
    if m: return [("care", ("circle", (m.group("q") or "").strip()), 0)]          # "screen pe poochho", even in a box
    if not writing:
        c = learn_wish(t, raw) or index_wish(t, raw)
        if c: return c
    if not writing and len(t.split()) <= 40:
        c = social_wish(t, raw) or shop_wish(t, raw)
        if c: return c
    if len(t.split()) > 18 or re.search(LONG, t) and not re.search(CAL_WORDS, t): return None
    if not writing:
        c = calendar_wish(t, raw)
        if c: return c
    m = re.fullmatch(NOTE_IT, t)
    if m and not writing: return [("notes", "revision" if "revision" in (m.group("kind") or m.group("kind2")) else "notes", 0)]
    if re.fullmatch(rf"(?:yahan |yaha |here |iss? pe |ispe |isko )?(?P<how>right|double) ?click(?: (?:here|yahan|karo))*{KAR}", t): return [("click", ("double" if "double" in t else "right", ""), 0)]
    for p in RIGHT:
        m = re.fullmatch(p, t)
        if m and not re.search(TALK, m.group("what")): what = m.group("what"); return [("click", (m.group("how"), "" if re.match(r"(?:is|iss|ye|yeh|this|yahan|here|it)\b", what) else what), 0)]
    m = re.fullmatch(rf"(?:(?:ye|yeh|is|iss|this|the|current|poori|puri|poora|pura|wali|wala) )*{UNIT}(?: ko)? {SELECT}{KAR}", t) or re.fullmatch(rf"{SELECT} (?:(?:this|the|current|whole) )*{UNIT}", t)
    if m: return [("select", {"shabd": "word", "sentence": "line", "para": "paragraph"}.get(m.group("unit"), m.group("unit")), 0)]
    for p in RANGE:
        m = re.fullmatch(p, t)
        if m: return [("select", m.group("a") + " | " + m.group("b"), 0)]
    for p in WORDS:
        m = re.fullmatch(p, t)
        if m and not re.fullmatch(r"(?:sab|saara|sara|poora|pura|all|ye|yeh|this|is|the|kuch|sab kuch|saari)", m.group("what")): return [("select", m.group("what"), 0)]
    lvl = re.sub(r"^(?:(?:windows |pc |system )?settings? (?:mein|me|main|mai|se|par|pe|pr|open karke|khol ?ke|kholkar) |in (?:the )?settings? )|(?: in (?:the )?(?:windows )?settings?| settings? (?:mein|me|main|mai|se) (?:jaake|ja ke|jakar))$", "", t).strip()          # "Settings mein volume 40 karo" is the same order: done directly, no screen work
    for p in LEVEL:
        m = re.fullmatch(p, t) or re.fullmatch(p, lvl)
        if m and int(m.group("n")) <= 100: return [("set", ("brightness" if m.group("what") in ("brightness", "roshni") else "volume", int(m.group("n"))), 0)]
    m = re.fullmatch(FULL, t) or re.fullmatch(FULL, lvl)
    if m: how = m.group("how"); return [("set", ("brightness" if m.group("what") in ("brightness", "roshni") else "volume", 50 if how in ("aadha", "aadhi", "half") else 0 if how in ("minimum", "min") else 100), 0)]
    m = re.fullmatch(MORE, t)
    if m: return [("set", ("brightness", "+" if re.match(r"badha|zyada|incr|up|tez|raise", m.group("how") or m.group("how2")) else "-"), 0)]
    for p in SWITCH:
        m = re.fullmatch(p, t)
        if not m or re.search(TALK, t): continue
        what = re.sub(r"^(?:mera|meri|mere|my|the|ye|is|laptop ka|pc ka|windows ka) ", "", m.group("what")); on = bool(re.fullmatch(ON, m.group("how")))
        inner = re.match(r"(?:\w+ ){0,2}(?:settings?|preferences?|privacy|account|options) (?:me|mein|main|pe|par|ke andar) (?P<x>.+)", what)
        if inner and re.fullmatch(KNOWN, inner.group("x")): what = inner.group("x")
        elif inner and not writing: return [("work", raw, 0)]          # a switch in a place that is to be opened first
        if re.fullmatch(KNOWN, what) and not (writing and len(t.split()) > 5): return [("set", (what.replace("wifi", "wi fi").replace("theme", "mode"), on), 0)]
        if m.group("how") in ("on", "off", "enable", "disable") and not writing and len(what.split()) < 5 and not re.search(NOT_HERE, what): return [("set", (what, on), 0)]
    if writing: return None
    for p in MENU:
        m = re.fullmatch(p, t)
        if m and m.group("a") not in ("start", "is", "the"): return [("tap", m.group("a"), 0), ("tap", m.group("b"), 0)]
    if re.fullmatch(rf"(?:{HERE} )?(?:ka |ki )?(?:link|url|address bar)(?: ko)? copy{KAR}|copy (?:the |this )?(?:page |site |website )?(?:link|url)", t): return [("link", "", 0)]
    if not re.search(FILE, t):
        for p in TAKE:
            m = re.fullmatch(p, t)
            if m and not re.fullmatch(r"(?:sab|sab kuch|all|everything|text|ye|this|it|selected.*)", m.group("what")): return [("take", raw, 0)]
    m = re.fullmatch(SELF, t)
    return [("work", raw, 0)] if m else None
