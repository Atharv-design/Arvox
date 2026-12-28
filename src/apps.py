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
    "Google Jobs": (JOBS, "Jobs from all sites in one search", "https://www.google.com", "https://accounts.google.com", "https://www.google.com/search?q={ql}&ibp=htl;jobs"),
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
    "YouTube":    (WEB, "Videos", "https://www.youtube.com", "https://accounts.google.com", ""),
    "Gmail web":  (WEB, "Email in the browser", "https://mail.google.com", "https://accounts.google.com", ""),
    "Outlook web": (WEB, "Email in the browser", "https://outlook.live.com", "https://login.live.com", ""),
    "Discord":    (WEB, "Servers and chats", "https://discord.com/app", "https://discord.com/login", ""),
    "ChatGPT":    (WEB, "AI chat", "https://chatgpt.com", "https://chatgpt.com/auth/login", ""),
    "Canva":      (WEB, "Designs and posters", "https://www.canva.com", "https://www.canva.com/login", ""),
    "Figma":      (WEB, "UI design", "https://www.figma.com", "https://www.figma.com/login", ""),
    "Trello":     (WEB, "Boards and tasks", "https://trello.com", "https://trello.com/login", ""),
    "Zoom":       (WEB, "Meetings", "https://zoom.us", "https://zoom.us/signin", ""),
    "Google Meet": (WEB, "Meetings", "https://meet.google.com", "https://accounts.google.com", ""),
    "Amazon":     (WEB, "Shopping", "https://www.amazon.in", "https://www.amazon.in/ap/signin", ""),
    "Flipkart":   (WEB, "Shopping", "https://www.flipkart.com", "https://www.flipkart.com/account/login", ""),
    "Swiggy":     (WEB, "Food delivery", "https://www.swiggy.com", "https://www.swiggy.com", ""),
    "Zomato":     (WEB, "Food delivery", "https://www.zomato.com", "https://www.zomato.com", ""),
    "Spotify web": (WEB, "Music", "https://open.spotify.com", "https://accounts.spotify.com/login", ""),
    "Netflix":    (WEB, "Films and shows", "https://www.netflix.com", "https://www.netflix.com/login", ""),
    # the agents' data apps: connected by the agent engine on the Data sources page (its own names for them)
    "Gmail":      (DATA, "Agents read and sort your email", "gmail", "", ""),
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
