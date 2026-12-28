"""Apps Arvox can work in, apart from the AI providers: job portals, everyday websites and the agents' data apps.

Websites have no keys here. The person signs in on the website in their own browser, by themselves; Arvox only opens
pages and works on them like a person would, and asks before it applies, sends or posts anything. Arvox never reads
the browser's passwords or cookies, so "signed in" is what the person told Arvox, shown as such.
The agents' data apps (Gmail, Calendar, Slack and so on) connect through the agent engine, on the Data sources page.
"""
import re
from urllib.parse import quote, quote_plus

JOBS, WEB, DATA = "Job portals", "Websites", "Agent data"
GROUPS = (JOBS, WEB, DATA)

# name: (group, what it is for, home page, sign-in page, job search address with {q} and {l}, or "")
CATALOG = {
    # job portals: a search address where the site has a plain one, otherwise its jobs page
    "Naukri":     (JOBS, "India's biggest job site", "https://www.naukri.com", "https://www.naukri.com/nlogin/login", "naukri"),
    "LinkedIn":   (JOBS, "Jobs and your professional profile", "https://www.linkedin.com", "https://www.linkedin.com/login", "https://www.linkedin.com/jobs/search/?keywords={q}&location={l}"),
    "Indeed":     (JOBS, "Jobs from many companies", "https://in.indeed.com", "https://secure.indeed.com/auth", "https://in.indeed.com/jobs?q={q}&l={l}"),
    "Internshala": (JOBS, "Internships and fresher jobs", "https://internshala.com", "https://internshala.com/login/user", "internshala"),
    "Foundit":    (JOBS, "Jobs (earlier Monster India)", "https://www.foundit.in", "https://www.foundit.in/rio/login", "https://www.foundit.in/srp/results?query={q}&locations={l}"),
    "Glassdoor":  (JOBS, "Jobs with company reviews and salaries", "https://www.glassdoor.co.in", "https://www.glassdoor.co.in/profile/login_input.htm", "https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={q}&locKeyword={l}"),
    "Google Jobs": (JOBS, "Jobs from all sites in one search", "https://www.google.com", "", "https://www.google.com/search?q={ql}&ibp=htl;jobs"),
    "Wellfound":  (JOBS, "Startup jobs", "https://wellfound.com/jobs", "https://wellfound.com/login", ""),
    "Instahyre":  (JOBS, "Tech jobs", "https://www.instahyre.com", "https://www.instahyre.com/login/", ""),
    "Cutshort":   (JOBS, "Tech and startup jobs", "https://cutshort.io/jobs", "https://cutshort.io/login", ""),
    "Hirist":     (JOBS, "IT jobs", "https://www.hirist.tech", "https://www.hirist.tech/login", ""),
    "Unstop":     (JOBS, "Jobs, internships and competitions", "https://unstop.com/jobs", "https://unstop.com/auth/login", ""),
    "Apna":       (JOBS, "Local and entry-level jobs", "https://apna.co/jobs", "https://apna.co", ""),
    "Shine":      (JOBS, "Jobs across India", "https://www.shine.com", "https://www.shine.com/myshine/login/", ""),
    "TimesJobs":  (JOBS, "Jobs across India", "https://www.timesjobs.com", "https://www.timesjobs.com", ""),
    # everyday websites
    "WhatsApp Web": (WEB, "Chats on the computer", "https://web.whatsapp.com", "https://web.whatsapp.com", ""),
    "Telegram Web": (WEB, "Chats on the computer", "https://web.telegram.org", "https://web.telegram.org", ""),
    "Instagram":  (WEB, "Photos, reels and messages", "https://www.instagram.com", "https://www.instagram.com/accounts/login/", ""),
    "Facebook":   (WEB, "Posts and messages", "https://www.facebook.com", "https://www.facebook.com/login", ""),
    "X":          (WEB, "Posts (Twitter)", "https://x.com", "https://x.com/i/flow/login", ""),
    "YouTube":    (WEB, "Videos", "https://www.youtube.com", "https://accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/", ""),
    "Gmail web":  (WEB, "Email in the browser", "https://mail.google.com", "https://accounts.google.com/ServiceLogin?service=mail&continue=https://mail.google.com/mail/", ""),
    "Outlook web": (WEB, "Email in the browser", "https://outlook.live.com", "https://outlook.live.com/owa/?nlp=1", ""),
    "Discord":    (WEB, "Servers and chats", "https://discord.com/app", "https://discord.com/login", ""),
    "ChatGPT":    (WEB, "AI chat", "https://chatgpt.com", "https://chatgpt.com/auth/login", ""),
    "Canva":      (WEB, "Designs and posters", "https://www.canva.com", "https://www.canva.com/login", ""),
    "Figma":      (WEB, "UI design", "https://www.figma.com", "https://www.figma.com/login", ""),
    "Trello":     (WEB, "Boards and tasks", "https://trello.com", "https://trello.com/login", ""),
    "Zoom":       (WEB, "Meetings", "https://zoom.us", "https://zoom.us/signin", ""),
    "Google Meet": (WEB, "Meetings", "https://meet.google.com", "https://accounts.google.com/ServiceLogin?continue=https://meet.google.com/", ""),
    "Amazon":     (WEB, "Shopping", "https://www.amazon.in", "https://www.amazon.in/ap/signin", ""),
    "Flipkart":   (WEB, "Shopping", "https://www.flipkart.com", "https://www.flipkart.com/account/login", ""),
    "Swiggy":     (WEB, "Food delivery", "https://www.swiggy.com", "https://www.swiggy.com", ""),
    "Zomato":     (WEB, "Food delivery", "https://www.zomato.com", "https://www.zomato.com", ""),
    "Spotify web": (WEB, "Music", "https://open.spotify.com", "https://accounts.spotify.com/login", ""),
    "Netflix":    (WEB, "Films and shows", "https://www.netflix.com", "https://www.netflix.com/login", ""),
    # the agents' data apps: connected by the agent engine on the Data sources page (its own names for them)
    "Gmail":      (DATA, "Agents read your email", "gmail_imap", "", ""),
    "Google Calendar": (DATA, "Agents see your events", "gcalendar", "", ""),
    "Google Drive": (DATA, "Agents search your files", "gdrive", "", ""),
    "Google Contacts": (DATA, "Agents know your contacts", "gcontacts", "", ""),
    "Google Tasks": (DATA, "Agents see your tasks", "google_tasks", "", ""),
    "Outlook":    (DATA, "Agents read Outlook email", "outlook", "", ""),
    "Slack":      (DATA, "Agents read your channels", "slack", "", ""),
    "Notion":     (DATA, "Agents search your pages", "notion", "", ""),
    "GitHub":     (DATA, "Agents see your notifications", "github_notifications", "", ""),
    "Dropbox":    (DATA, "Agents search your files", "dropbox", "", ""),
    "WhatsApp":   (DATA, "Agents read your chats", "whatsapp", "", ""),
    "Spotify":    (DATA, "Agents see what you listen to", "spotify", "", ""),
    "Weather":    (DATA, "Agents know the weather", "weather", "", ""),
    "Obsidian":   (DATA, "Agents search your notes", "obsidian", "", ""),
    "Strava":     (DATA, "Agents see your workouts", "strava", "", ""),
}

SAID = {"naukri": "Naukri", "naukri.com": "Naukri", "linkedin": "LinkedIn", "linked in": "LinkedIn", "indeed": "Indeed", "internshala": "Internshala",
        "intern shala": "Internshala", "foundit": "Foundit", "found it": "Foundit", "monster": "Foundit", "glassdoor": "Glassdoor", "glass door": "Glassdoor",
        "google jobs": "Google Jobs", "wellfound": "Wellfound", "well found": "Wellfound", "angellist": "Wellfound", "instahyre": "Instahyre", "insta hire": "Instahyre",
        "cutshort": "Cutshort", "cut short": "Cutshort", "hirist": "Hirist", "unstop": "Unstop", "apna": "Apna", "apna app": "Apna", "shine": "Shine", "timesjobs": "TimesJobs", "times jobs": "TimesJobs"}
FIRST = ("Naukri", "LinkedIn", "Indeed")          # "sab job sites pe": the three with the most jobs
CITIES = (r"(?:navi mumbai|mumbai|bombay|thane|pune|bangalore|bengaluru|delhi|new delhi|delhi ncr|noida|gurgaon|gurugram|hyderabad|chennai|kolkata|ahmedabad|"
          r"jaipur|indore|lucknow|chandigarh|kochi|coimbatore|nagpur|surat|vadodara|bhopal|patna|bhubaneswar|mysore|mysuru|visakhapatnam|nashik|prayagraj|allahabad|kanpur|varanasi|dehradun|goa)")


def in_group(group): return [n for n, v in CATALOG.items() if v[0] == group]


def slug(text): return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def job_url(name, what, where=""):
    """The page with jobs for these words on this portal; its jobs page when the site has no plain search address."""
    group, _, home, _, how = CATALOG[name]
    what, where = " ".join(what.split()), " ".join(where.split())
    if not what: return home
    if how == "naukri": return f"https://www.naukri.com/{slug(what)}-jobs" + (f"-in-{slug(where)}" if where else "")
    if how == "internshala":
        kind = "internships" if re.search(r"\binternships?\b", what) else "jobs"; what = " ".join(re.sub(r"\binternships?\b", " ", what).split())
        return f"https://internshala.com/{kind}/" + (f"keywords-{slug(what)}/" if what else "") + (f"location-{slug(where)}/" if where else "")
    if not how: return home
    ql = quote_plus(f"{what} jobs" + (f" in {where}" if where else ""))
    return how.format(q=quote(what), l=quote(where), ql=ql)


def portal_in(t):
    for k in sorted(SAID, key=len, reverse=True):
        if re.search(rf"\b{re.escape(k)}\b", t): return SAID[k], k
    return None, None


def job_wish(t):
    """'naukri pe python developer jobs dhoondo mumbai me', 'sab job sites pe data analyst jobs dikhao'. Opens search pages; never applies."""
    if not re.search(r"\b(jobs?|naukri|naukriyan|internships?|vacanc(?:y|ies)|openings?)\b", t): return None
    if not re.search(r"\b(dhoondo|dhundo|dhoond do|dhund do|dhoondho|search|khojo|dikhao|dikha do|batao|find|show|look for|open|kholo)\b", t): return None
    if re.search(r"\b(apply|bhejo|send|submit)\b", t): return None          # applying needs the person's eyes: the normal steps ask first
    name, said = portal_in(t)
    every = bool(re.search(r"\b(sab|saare|sare|sabhi|all|har|every)\b.*\b(job )?(sites?|portals?|apps?)\b", t))
    if not name and not every: return None
    rest = re.sub(rf"\b{re.escape(said)}\b", " ", t) if said else t
    rest = re.sub(r"\b(sab|saare|sare|sabhi|all|har|every)\b|\b(job )?(sites?|portals?|apps?)\b", " ", rest)
    where = ""
    m = re.search(rf"\b(?:in|at) (?P<l>{CITIES})\b|\b(?P<h>{CITIES}) (?:me|mein|mai|ke liye|wali|wale)\b|\b(?P<c>{CITIES})\b", rest)
    if m:
        where = (m.group("l") or m.group("h") or m.group("c")).strip(); rest = rest[:m.start()] + " " + rest[m.end():]
    rest = re.sub(r"\b(pe|par|per|on|at|se|ki|ka|ke|ko|wali|wale|wala|mujhe|mere liye|meri|liye|please|bhai|bro|arvox|jobs?|naukri|naukriyan|vacanc(?:y|ies)|openings?|dhoondo|dhundo|dhoond do|dhund do|dhoondho|search|karo|kar do|khojo|dikhao|dikha do|batao|find|show|look for|open|kholo|me|mein|in|for|the|kuch|koi|achhi|acchi|new|nayi|naye|latest)\b", " ", rest)
    what = " ".join(rest.split())
    if re.search(r"\binternships?\b", t) and "intern" not in what: what = (what + " internship").strip()
    names = list(FIRST) if every else [name]
    return [("url", job_url(n, what, where), 0) for n in names]


# How each agent data app connects, in one step from its Connect button: (way, page that opens to help, what to ask)
#   password: the email and an app password (no Google or Microsoft app registration needed)
#   token:    a token the person creates on the page that opens
#   oauth:    the browser asks the person to allow access (needs the provider's client ID once; Google's covers all its apps)
#   folder:   a folder on this PC
GOOGLE_SETUP = "https://console.cloud.google.com/apis/credentials"
CONNECT = {
    "Gmail": ("password", "https://myaccount.google.com/apppasswords", "Gmail address"),
    "Outlook": ("password", "https://account.microsoft.com/security", "Outlook email address"),
    "GitHub": ("token", "https://github.com/settings/tokens/new?description=Arvox%20agents&scopes=notifications", "GitHub token"),
    "Notion": ("token", "https://www.notion.so/profile/integrations", "Notion integration secret"),
    "Slack": ("token", "https://api.slack.com/apps", "Slack user token (starts with xoxp-)"),
    "Weather": ("token", "https://home.openweathermap.org/api_keys", "OpenWeather API key"),
    "Strava": ("oauth", "https://www.strava.com/settings/api", ""),
    "Spotify": ("oauth", "https://developer.spotify.com/dashboard", ""),
    "Dropbox": ("oauth", "https://www.dropbox.com/developers/apps", ""),
    "Google Calendar": ("oauth", GOOGLE_SETUP, ""), "Google Drive": ("oauth", GOOGLE_SETUP, ""),
    "Google Contacts": ("oauth", GOOGLE_SETUP, ""), "Google Tasks": ("oauth", GOOGLE_SETUP, ""),
    "WhatsApp": ("folder", "", "the folder with your exported WhatsApp chats"),
    "Obsidian": ("folder", "", "your Obsidian vault"),
}

# Websites: Arvox knows a sign-in happened when the browser showed the site's sign-in page and then the site without it.
# It reads only window titles (as Windows shows them), never pages, passwords or cookies.
TITLE = {"Google Jobs": "google", "Gmail web": "gmail", "Outlook web": "outlook", "Telegram Web": "telegram", "WhatsApp Web": "whatsapp",
         "Spotify web": "spotify", "Google Meet": "meet", "X": r"(?:/ x\b|\bx\b)"}
LOGIN_WORDS = r"\b(log[ -]?in|sign[ -]?in|sign[ -]?up|register|create (?:an )?account|verify|verification|otp|password|two-step|2-step|authenticat\w*|accounts?|auth)\b"
SHARED_LOGIN = {"accounts.google.com": r"google accounts|sign in . google", "login.live.com": r"microsoft account|sign in to your account"}
NO_TITLE_CHANGE = {"WhatsApp Web", "Telegram Web", "Swiggy", "Zomato", "Apna", "TimesJobs"}          # their titles look the same before and after


def site_word(name):
    return TITLE.get(name) or re.escape(name.lower().split()[0])


def is_address(title): return " " not in title.split(" - ")[0].strip() and ("/" in title or "." in title.split(" - ")[0])


def sign_in_seen(name, new_titles, saw_login=False):
    """(saw_login, signed_in) from browser window titles that came up after Connect was pressed. Signed in: the site showed
    up without a sign-in page, either after its sign-in page or straight away (when the person was already signed in)."""
    word = site_word(name); login = shared = False
    host = CATALOG[name][3].split("/")[2] if CATALOG[name][3].count("/") >= 2 else ""
    for t in (x.lower() for x in new_titles):
        if is_address(t): continue                                         # a page still loading shows its address
        if SHARED_LOGIN.get(host) and re.search(SHARED_LOGIN[host], t): login = True; continue
        if not re.search(word, t): continue
        if re.search(LOGIN_WORDS, t): login = True
        else: return saw_login or login, True
    return saw_login or login, False


def permissions(name):
    """(what Arvox may do, what it never does) with this app, for the Authorize screen."""
    group, what = CATALOG[name][:2]
    if group == DATA:
        reads = what.replace("Agents ", "").rstrip(".")
        return ([f"{reads[0].upper() + reads[1:]}, so your agents can use it", "Keep the connection on this PC only"],
                ["Send, delete or change anything there without asking you", "Show your password or token to anyone",
                 "Share it with anyone except the AI provider you chose for agents"])
    can = ["Open " + name + " in your own browser", "Search, click and type there when you ask"]
    if group == JOBS: can.insert(1, "Find jobs for you and read the job lists on the page")
    return (can, ["See or keep your password: you sign in on " + name + " yourself",
                  "Apply, send, post or pay without asking you first", "Read your browser's saved passwords or cookies"])


def next_step(name):
    """What happens after Authorize."""
    group = CATALOG[name][0]
    if group != DATA:
        return (f"After Allow Access, {name} opens in your browser. Sign in there; Arvox shows it connected once you are in."
                if CATALOG[name][3] else f"{name} needs no sign-in: it connects at once.")
    way = CONNECT.get(name, ("oauth",))[0]
    return {"password": f"After Allow Access, the page for an app password opens, and Arvox asks for your email and that password.",
            "token": f"After Allow Access, the {name} page for a token opens, and Arvox asks you to paste it.",
            "folder": "After Allow Access, you choose the folder.",
            "oauth": f"After Allow Access, {name} asks you in your browser to allow access."}[way]
