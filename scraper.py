#!/usr/bin/env python3
"""Daily scraper: English teaching vacancies at central and state universities in North India
(plus Lucknow/Noida/Delhi colleges and the state commissions that recruit college teachers).
Reads sources.json, writes data/jobs.json, sends Telegram alerts for new items."""
import concurrent.futures as cf, datetime as dt, hashlib, io, json, os, re, ssl, time, warnings
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
import requests, urllib3
from requests.adapters import HTTPAdapter
from bs4 import BeautifulSoup
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

warnings.filterwarnings("ignore")
urllib3.disable_warnings()
import logging; logging.getLogger("pypdf").setLevel(logging.ERROR)

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH, SRC_PATH = os.path.join(ROOT, "data", "jobs.json"), os.path.join(ROOT, "sources.json")
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8"}
TODAY = dt.date.today()
MAX_AGE_DAYS = 150          # notices dated older than this are ignored
MAX_FETCH_PER_SOURCE = 60   # PDFs/detail pages opened per source per run (rest wait for the next run)
MAX_FETCH_FIRST_RUN = 300   # higher limit the first time a source is read
OPEN_MAX_AGE = 60           # no last date stated: assume an ad older than this is closed
ALERT_MAX_AGE = 30          # don't send alerts for notices discovered late that were posted long ago
MAX_PAGES_PER_SOURCE = 8
WORKERS = 24
MAX_FETCH_AUTO_FIRST = 80   # auto-discovered sources: lower first-run limit
SOURCE_BUDGET = 480         # seconds per source per run; unfinished links are retried next run

# "English" as a subject. Boilerplate like "Hindi or English" / "English version" is stripped first.
ENG = re.compile(r"\benglish\b|\bELT\b|communicative english|communication skills|business communication|"
                 r"soft skills|अंग्रेजी|अंग्रेज़ी|आंग्ल", re.I)
ENG_NOISE = re.compile(r"(hindi|हिन्दी|हिंदी)[\s\W]{0,4}(and|or|एवं|या|अथवा)?[\s\W]{0,4}english|"
                       r"english[\s\W]{0,4}(and|or)?[\s\W]{0,4}(hindi|हिन्दी|हिंदी)|language\W{0,3}english|"
                       r"kb\W{0,4}english|english version|in english|english medium|\(english\)\s*$|english\s*-\s*click|"
                       r"english\s*(language)?\s*(proficiency|knowledge)|(read|write|speak)(,| and| or)* english|"
                       r"english (typing|stenograph|shorthand)|typing[^.]{0,40}english|knowledge of english|"
                       r"english and modern european languages|english newspaper|english daily", re.I)
# posts that are not Assistant Professor
NON_AP_POST = re.compile(r"registrar|controller|finance officer|librarian|library|section officer|officer|director|"
                         r"\bdean\b|vice[- ]chancellor|principal|consultant|mentor|academic associate|coordinator|"
                         r"coach|counsell?or|clerk|steno|typist|driver|technician|lab(oratory)? (assistant|attendant)|"
                         r"warden|engineer|manager|accountant|auditor|security|nurse|pharmacist|medical|"
                         r"कुलसचिव|परीक्षा नियंत्रक|वित्त अधिकारी|पुस्तकालय", re.I)
# context showing English is the subject of a teaching post
SUBJECT_CTX = re.compile(r"assistant\s*prof|asst\.?\s*prof|guest|lecturer|faculty|teacher|department|deptt?\.|subject|"
                         r"discipline|विषय|विभाग|सहायक आचार्य|प्रवक्ता", re.I)
# a teaching post must be involved
TEACH = re.compile(r"professor|lecturer|faculty|teacher|teaching|guest|atithi|adjunct|visiting|tutor|"
                   r"प्रोफेसर|प्राध्यापक|आचार्य|सहायक आचार्य|शिक्षक|प्रवक्ता|अतिथि", re.I)
# link titles that look like a job notice at all
JOB = re.compile(r"professor|associate|guest|contractual|visiting|lecturer|faculty|teacher|teaching|atithi|adjunct|"
                 r"vacanc|recruit|walk.?in|appointment|advertisement|advt|opening|position|post of|posts|interview|"
                 r"engagement|empanel|भर्ती|रिक्ति|विज्ञापन|नियुक्ति|प्रोफेसर|शिक्षक", re.I)
# never English-teaching notices
NEG_ALWAYS = re.compile(r"\bjrf\b|\bsrf\b|junior research|senior research|research (assistant|associate|fellow|scientist)|"
                        r"field (investigator|assistant)|project (assistant|associate|fellow|staff|manager|coordinator)|"
                        r"copy editor|tender|quotation|\bauction\b|admission|time ?table|date ?sheet|syllabus|"
                        r"exam(ination)? (form|schedule|result)|\bpost[- ]?doc|ph\.?d\.? (entrance|admission)", re.I)
# links that are site navigation, not notices
NAV = re.compile(r"guest ?house|faculty (of|members|directory|profiles?|search|login|portal|feedback|house|cultural|sports)|"
                 r"dean|directory|profile|login|portal|seniority|association|committee|publications?|feedback|"
                 r"teacher training|mmttc|hrdc|ncte|regulations|guidelines|roster|\bcas\b|career advancement|vidwan|"
                 r"practical exam|teaching (staff|details|units|learning|and research)|archive|^faculty$|award|emerit|"
                 r"ugc (notification|regulation)|minimum qualification|pay scale|of practice|कैरियर एडवान्समेंट|"
                 r"^(prof\.|dr\.|mr\.|ms\.)|professor,", re.I)
# never a vacancy, whatever else the title says
NAV_HARD = re.compile(r"roster|ugc (notification|regulation)|minimum qualification|pay scale|career advancement|"
                      r"कैरियर एडवान्समेंट|seniority|guest ?house|teacher training", re.I)
# notice-like wording (a bare "faculty" or "teacher" link is usually a menu item)
NOTICE = re.compile(r"professors?\b|lecturers?\b|advertis|advt|vacanc|recruit|walk.?in|interview|appointment|engagement|empanel|post of|posts|"
                    r"positions?|application|invit|guest (faculty|lecturer|teacher)|contractual|on contract|"
                    r"विज्ञापन|भर्ती|नियुक्ति|रिक्ति|आवेदन", re.I)
# follow-ups that only matter when they are known to be about English
FOLLOWUP = re.compile(r"corrigend|addend|postpone|cancel|document verification|schedule|result|shortlist|screening|"
                      r"selected|eligib|answer key|written (test|exam)|skill test|extension|extended|revised|"
                      r"clarification|reschedul", re.I)
# other subjects named in the title: an unreadable notice for these is not worth flagging
OTHER_SUBJ = re.compile(r"hindi|sanskrit|punjabi|urdu|persian|arabic|french|german|math|physics|chemistry|botany|zoology|"
                        r"commerce|economics|physical education|computer|\bcse\b|\bece\b|\bmca\b|b\.?tech|\bit\b|electronic|electrical|mechanical|civil|"
                        r"microbiology|biotech|biochem|management|\bmba\b|\blaw\b|music|fine arts?|geography|history|"
                        r"political|sociology|psychology|philosophy|journalism|mass comm|tourism|yoga|design|textile|"
                        r"statistics|pharma|nursing|medicine|agricultur|social work|library|home science|environment|"
                        r"geology|anthropology|defence|education\b|b\.?ed|m\.?ed|unani|ayurved", re.I)
# the post wanted: Assistant Professor (incl. guest / contractual / ad-hoc engagements at that level)
ROLE_AP = re.compile(r"assistant\s*prof|asst\.?\s*prof|guest|contract|ad[- ]?hoc|part[- ]?time|visiting|lecturer|"
                     r"teaching (assistant|associate|positions?|posts?)|faculty (positions?|posts?|recruitment)|"
                     r"various (teaching )?posts|सहायक (आचार्य|प्राध्यापक|प्रोफेसर)|अतिथि|प्रवक्ता|संविदा", re.I)
SENIOR_ONLY = re.compile(r"\b(associate\s+)?professors?\b|\bprof\.?\s|(सह-?\s*)?आचार्य|प्रोफेसर", re.I)
# private careers pages often list posts as text: "Assistant Professor – English"
AP_ENGLISH = re.compile(r"(assistant|asst\.?)\s*prof\w*[^.|\n]{0,60}?\benglish\b|\benglish\b[^.|\n]{0,40}?(assistant|asst\.?)\s*prof\w*|"
                        r"faculty\s*(positions?|openings?|members?)?\s*(in|for|[-–:])\s*english\b", re.I)
# priority cities come from config.json (editable); also editable per-browser on the website
def _priority_re():
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cities = json.load(f).get("priority_cities") or []
    except (OSError, ValueError):
        cities = []
    cities = [c.strip() for c in cities if c.strip()]
    return re.compile(r"\b(" + "|".join(map(re.escape, cities)) + r")\b", re.I) if cities else re.compile(r"(?!x)x")
PRIORITY_CITIES = _priority_re()
# follow-ups of a process that is already closed to new applicants
CLOSED = re.compile(r"document verification|deficient doc|verification of (documents|certificates)|screening|shortlist|"
                    r"short[- ]listed|list of (eligible|ineligible|candidates|selected|shortlisted)|eligib(le|ility) status|"
                    r"(eligible|ineligible) candidates|provisional(ly)? (list|selected)|result|selected candidates|selection list|"
                    r"final selection|merit list|waiting list|interview (schedule|notice|letter|programme|for (the )?shortlisted)|"
                    r"schedule (of|for) (the )?interview|call letter|admit card|written (test|exam)|presentation|skill test|"
                    r"answer key|reschedul|postpone|cancel|joining|appointment letter|regarding appointment|declared|discrepan|"
                    r"\binterviews?\b|selected list|api score|परीक्षणोपरांत|"
                    r"सत्यापन|परिणाम|चयनित|साक्षात्कार (सूची|कार्यक्रम)|प्रवेश पत्र", re.I)
CLOSED_HARD = re.compile(r"result|selected|document verification|deficient|merit list|shortlist|short[- ]listed|cancel|"
                         r"postpone|screening|eligib|परिणाम|चयनित|सत्यापन", re.I)
WALKIN = re.compile(r"walk.?in|वॉक इन|वाक इन", re.I)
LAST_DATE = re.compile(r"(last date|closing date|on or before|latest by|due date|अंतिम तिथि|अन्तिम तिथि)[^0-9]{0,45}", re.I)
# reservation category
UR = re.compile(r"\bUR\b|\bU\.R\.|un-?reserved|general\s*(category|\(?ur\)?\b|/\s*ews|/\s*ur)|\bGEN\b|अनारक्षित", re.I)
RES_ONLY = re.compile(r"backlog|special recruitment drive|reserved (for|category|categories)|"
                      r"for (SC|ST|OBC|EWS|PwBD|PwD)\b|\((SC|ST|OBC|EWS|PwBD|PwD)\)|बैकलॉग|विशेष भर्ती", re.I)
NONTEACH = re.compile(r"\bnon[- ]?teaching\b", re.I)
TEACH_AND_NON = re.compile(r"\bteaching\s*(and|&|/|,)\s*non[- ]?teaching", re.I)
# subjects that make an unreadable notice unlikely to be English
NEG_POSSIBLE = re.compile(r"\blaw\b|llb|b\.?sc|bba|bca|b\.?com|agricultur|pharm|medical|engineer|resident|nurs|"
                          r"result|answer key", re.I)
CAREER = re.compile(r"career|recruit|vacanc|\bjobs?\b|employment|faculty position|work with us|openings|rozgar|"
                    r"भर्ती|रिक्ति", re.I)
GENERIC = {"view", "download", "click here", "click here to view", "pdf", "view pdf", "read more", "details", "here",
           "apply", "open", "new", "more", "view details", "download pdf", "click", "link", "notice", "view notice"}
DOC = re.compile(r"\.(pdf|docx?)(\?|#|$)", re.I)
SKIP_LINK = re.compile(r"^(javascript|mailto|tel):|facebook\.com|twitter\.com|x\.com/|instagram\.com|youtube\.com|"
                       r"linkedin\.com|whatsapp|\.(jpe?g|png|gif|zip|rar|mp4)(\?|$)", re.I)
VOLATILE_Q = re.compile(r"^(x-amz-|expires|signature|token|_|v$|ver$|t$|ts$)", re.I)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
D_NUM = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2}|\d{2})(?!\d)")
D_ISO = re.compile(r"(?<!\d)(20\d{2})[./-](\d{1,2})[./-](\d{1,2})(?!\d)")
D_TXT1 = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?[\s.-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s.,-]*(20\d{2})", re.I)
D_TXT2 = re.compile(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s.-]+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", re.I)
D_URL8 = re.compile(r"(?<!\d)(\d{8})\d{0,10}(?!\d)")   # 20260925 / 25092026, optionally + time
YEAR = re.compile(r"(?<!\d)(20[12]\d)(?!\d)")


# ---------------------------------------------------------------- fetching
class LegacyTLS(HTTPAdapter):
    """Many .ac.in / .gov.in servers need legacy renegotiation or weak ciphers under OpenSSL 3."""
    def init_poolmanager(self, *a, **kw):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        try:
            ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
        except ssl.SSLError:
            pass
        kw["ssl_context"] = ctx
        return super().init_poolmanager(*a, **kw)


def session():
    s = requests.Session()
    s.headers.update(HEAD)
    s.mount("http://", HTTPAdapter(max_retries=1))
    s.mount("https://", HTTPAdapter(max_retries=1))
    return s


_legacy = requests.Session()
_legacy.headers.update(HEAD)
_legacy.mount("https://", LegacyTLS(max_retries=1))


def get(sess, url, timeout=40):
    """GET with fallbacks for broken certificates / old TLS, and follow <meta refresh> redirects."""
    for _ in range(3):
        try:
            r = sess.get(url, timeout=timeout)
        except requests.exceptions.SSLError:
            try:
                r = sess.get(url, timeout=timeout, verify=False)
            except requests.exceptions.SSLError:
                r = _legacy.get(url, timeout=timeout, verify=False)
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if "html" in ctype and len(r.content) < 4000:
            m = re.search(r"""http-equiv=["']?refresh["']?[^>]*content=["']?\s*\d+\s*;\s*url=([^"'>]+)""", r.text, re.I)
            if m:
                url = urljoin(r.url, m[1].strip())
                continue
        return r
    return r


def clean_url(url):
    """Drop volatile query parameters (signed S3 links etc.) so the same notice keeps the same id."""
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not VOLATILE_Q.match(k)]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, urlencode(q), ""))


def uid_of(url):
    return hashlib.sha1(clean_url(url).encode()).hexdigest()[:12]


# ---------------------------------------------------------------- parsing
def norm(t):
    return " ".join(str(t).split())


GENERIC_RE = re.compile(r"^(view|download|click|read|open|see|get|link)\b[\w\s().:-]{0,25}$|^(pdf|details?|here|new|more|apply|notice)$", re.I)


def is_generic(title):
    t = title.lower().strip(" .:»>|")
    return len(t) < 8 or t in GENERIC or bool(GENERIC_RE.match(t))


def extract(html, base):
    """Return (title, url, in_table_row) for every link on the page."""
    out, soup = [], BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        raw = a["href"].strip().replace("\\", "/")
        if not raw or raw.startswith("#") or SKIP_LINK.search(raw):
            continue
        href = urljoin(base, raw)
        if not href.startswith("http"):
            continue
        title = norm(a.get_text(" ", strip=True)) or norm(a.get("title", ""))
        row = a.find_parent("tr")
        if is_generic(title):
            # use the surrounding row / list item / card as the title
            node = row or a.find_parent("li") or a.find_parent("p")
            if node is None:
                node = a.parent
                for _ in range(4):
                    if node is None or len(norm(node.get_text(" ", strip=True))) >= 15:
                        break
                    node = node.parent
            ctx = norm(node.get_text(" ", strip=True)) if node is not None else ""
            if ctx and len(ctx) <= 700:
                title = ctx[:300]
            if is_generic(title) and DOC.search(href):     # last resort: the file name
                fn = requests.utils.unquote(urlsplit(href).path.rsplit("/", 1)[-1]).rsplit(".", 1)[0]
                title = re.sub(r"[_+-]+", " ", fn).strip() or title
        out.append((title, href, row is not None))
    return out


def extract_json(data, base, file_base=None):
    """Walk a JSON API response and pull (title, url, date) out of every object that has both."""
    out = []
    def walk(o):
        if isinstance(o, dict):
            title = next((o[k] for k in ("title", "heading", "name", "subject", "caption", "description")
                          if isinstance(o.get(k), str) and o[k].strip()), None)
            url = next((o[k] for k in ("url", "href", "link", "pdf_path", "pdf", "file", "file_url", "document", "path")
                        if isinstance(o.get(k), str) and o[k].strip()), None)
            date = next((o[k] for k in ("postedDate", "date", "created_at", "published_at", "updated_at")
                         if isinstance(o.get(k), str)), None)
            if title and url:
                url = url.strip()
                if file_base and not url.startswith("http"):
                    url = file_base.rstrip("/") + "/" + url.lstrip("/")
                out.append((norm(title)[:300], urljoin(base, url), (date or "")[:10]))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    return out


def _mk(y, m, d):
    try:
        y = int(y); y = y + 2000 if y < 100 else y
        x = dt.date(y, int(m), int(d))
        return x if dt.date(2010, 1, 1) <= x <= TODAY + dt.timedelta(days=60) else None
    except (ValueError, TypeError):
        return None


def dates_in(s, url_mode=False):
    s = s or ""
    found = [_mk(y, m, d) for d, m, y in D_NUM.findall(s)]
    found += [_mk(y, m, d) for y, m, d in D_ISO.findall(s)]
    found += [_mk(y, MONTHS[m[:3].lower()], d) for d, m, y in D_TXT1.findall(s)]
    found += [_mk(y, MONTHS[m[:3].lower()], d) for m, d, y in D_TXT2.findall(s)]
    if url_mode:
        for n in re.findall(r"(?<![\d])(\d{6})(?:\d{6})?(?!\d)", s):
            found.append(_mk(n[4:], n[2:4], n[:2]))          # DDMMYY (+ HHMMSS)
        for n in D_URL8.findall(s):
            found += [_mk(n[:4], n[4:6], n[6:]), _mk(n[4:], n[2:4], n[:2])]   # YYYYMMDD or DDMMYYYY
    return [d for d in found if d]


def notice_dates(title, url, text=""):
    """(posted, newest): posted = newest date in title/URL/opening text that is not in the future
    (future dates are usually last dates); newest is used to decide whether the notice is stale."""
    ds = dates_in(title) + dates_in(requests.utils.unquote(clean_url(url)) if url else "", url_mode=True) + dates_in((text or "")[:1500])
    if not ds:
        return None, None
    past = [d for d in ds if d <= TODAY]
    return (max(past) if past else min(ds)), max(ds)


def stale_by_year(title, url):
    """No full date, but the title/URL only mention years well in the past (e.g. 'Advt. 291/2021')."""
    ys = [int(y) for y in YEAR.findall(f"{title} {requests.utils.unquote(clean_url(url))}")]
    return bool(ys) and max(ys) < TODAY.year - 1


def is_english(s):
    return bool(ENG.search(ENG_NOISE.sub(" ", s or "")))


def english_post_in(text):
    """English appears in the text as the subject of a teaching post (not just anywhere in the PDF)."""
    t = ENG_NOISE.sub(" ", text or "")
    for m in ENG.finditer(t):
        w = t[max(0, m.start() - 200):m.end() + 200]
        if SUBJECT_CTX.search(w) and not NON_AP_POST.search(t[max(0, m.start() - 60):m.end() + 60]):
            return True
    return False


def doc_text(sess, url):
    """Text of a PDF (first pages). Returns '' when unreadable (scanned), None when the download failed."""
    if not PdfReader:
        return ""
    try:
        r = get(sess, url, 60)
        if len(r.content) > 12_000_000:
            return ""
        if not r.content[:1024].lstrip().startswith(b"%PDF"):
            return html_text(r.text) if "html" in r.headers.get("content-type", "") else ""
        return " ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages[:4])
    except requests.RequestException:
        return None
    except Exception:
        return ""


def html_text(html):
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "nav", "header", "footer"]):
        t.decompose()
    return norm(soup.get_text(" ", strip=True))


def page_text(sess, url, title):
    """For an HTML notice page: the text right around the notice title (avoids sidebar noise)."""
    try:
        r = get(sess, url, 40)
    except requests.RequestException:
        return None
    if DOC.search(r.url) or r.content[:5] == b"%PDF-":
        return doc_text(sess, r.url)
    txt, key = html_text(r.text), norm(title)
    # the text right after each exact occurrence of the title (heading, "Last updated: ..." etc.)
    wins = [txt[m.end():m.end() + 120] for m in re.finditer(re.escape(key), txt)] if len(key) >= 15 else []
    return " | ".join(wins[:6])


# ---------------------------------------------------------------- filtering
def candidate(title, url, in_row, src):
    if NEG_ALWAYS.search(title) or NAV_HARD.search(title) or len(title) < 8:
        return False
    if NAV.search(title) and not (NOTICE.search(title) and len(title) > 45):
        return False
    is_doc = bool(DOC.search(url))
    if src.get("listing"):
        return is_doc or (in_row and bool(JOB.search(title)))
    return bool(NOTICE.search(title) and (is_doc or in_row or is_english(title) or TEACH.search(title)))


def is_closed(title, text, newest):
    """True for notices about a process applicants can no longer enter."""
    t = title or ""
    if not t.strip() or is_generic(t):
        t = (text or "")[:300]
    if CLOSED.search(t) and not (WALKIN.search(t) and not CLOSED_HARD.search(t)):
        return True
    d = deadline(title, text, newest)
    if d:
        return d < TODAY
    return bool(newest) and (TODAY - newest).days > OPEN_MAX_AGE


def deadline(title, text, newest):
    """Last date to apply (or the walk-in date), if the notice states one."""
    lasts = []
    for m in LAST_DATE.finditer(f"{title} {(text or '')[:4000]}"):
        lasts += dates_in(m.string[m.end():m.end() + 30])[:1]
    if lasts:
        return max(lasts)
    t = title if (title or "").strip() and not is_generic(title) else (text or "")[:300]
    return newest if WALKIN.search(t) and newest else None


def category(title, text):
    both = f"{title} {(text or '')[:6000]}"
    if UR.search(both):
        return "general"                # unreserved / general seats mentioned
    if RES_ONLY.search(title) or RES_ONLY.search((text or "")[:1500]):
        return "reserved"               # backlog / special drive for reserved categories only
    return "unknown"


def title_rejects(title):
    """Title-only rules (also re-applied to stored notices on every run)."""
    t = title or ""
    if is_generic(t):
        return False
    if NEG_ALWAYS.search(t) or NAV_HARD.search(t) or (NONTEACH.search(t) and not TEACH_AND_NON.search(t)):
        return True
    if NON_AP_POST.search(t) and not ROLE_AP.search(t):
        return True
    if SENIOR_ONLY.search(t) and not ROLE_AP.search(t):
        return True
    if not is_english(t) and OTHER_SUBJ.search(t) and not re.search(r"various|all|multiple|different|विभिन्न", t, re.I):
        return True             # names another subject only (e.g. "Teaching posts for Management")
    if not (TEACH.search(t) or NOTICE.search(t) or DOC.search(t)) and len(t) > 40:
        return True             # a description, not a notice
    return bool(CLOSED.search(t) and not (WALKIN.search(t) and not CLOSED_HARD.search(t)))


def evaluate(title, url, text, src):
    """Return tier ('english' / 'possible') or None if the notice should be dropped."""
    if title_rejects(title):
        return None
    both = f"{title} {text or ''}"
    if NEG_ALWAYS.search(title) or NAV_HARD.search(title) or (NONTEACH.search(title) and not TEACH_AND_NON.search(title)):
        return None
    if DOC.search(url) and NEG_ALWAYS.search((text or "")[:300]):   # untitled PDF that is really a JRF/project post
        return None
    # only Professor / Associate Professor (no Assistant Professor or guest/contract post): not wanted
    if SENIOR_ONLY.search(title) and not ROLE_AP.search(title):
        return None
    # posts that are not Assistant Professor (Registrar, Librarian, Consultant, Academic Associate ...)
    if NON_AP_POST.search(title) and not ROLE_AP.search(title):
        return None
    if is_english(title):
        return "english" if TEACH.search(both) else None
    if english_post_in(text) and (ROLE_AP.search(title) or ROLE_AP.search(text or "") or src.get("listing")):
        return "english"
    unreadable = not (text or "").strip()
    if (unreadable and DOC.search(url) and not NEG_POSSIBLE.search(title) and not FOLLOWUP.search(title)
            and not OTHER_SUBJ.search(title) and (src.get("listing") or TEACH.search(title))):
        return "possible"   # scanned notice for a teaching post: a human should look
    return None


# ---------------------------------------------------------------- per source
def collect_links(sess, src):
    """Fetch the source's page(s); return list of (title, url, in_row, date_hint) and the pages actually read."""
    urls = src.get("urls") or [src["url"]]
    links, pages, errors, texts = [], [], [], []
    for u in urls:
        try:
            r = get(sess, u)
        except Exception as e:
            errors.append(f"{u}: {str(e)[:100]}")
            continue
        pages.append(r.url)
        if "json" in r.headers.get("content-type", "") or src.get("json"):
            links += [(t, h, True, d) for t, h, d in extract_json(r.json(), r.url, src.get("file_base"))]
            continue
        found = extract(r.text, r.url)
        links += [(t, h, row, "") for t, h, row in found]
        if src.get("text_scan"):
            texts.append((r.url, html_text(r.text)))
        if src.get("follow"):        # homepage: discover the careers/recruitment pages automatically
            seen = set(urls) | {r.url}
            for t, h, _ in found:
                if len(pages) >= (5 if src.get("auto") else MAX_PAGES_PER_SOURCE):
                    break
                if h in seen or DOC.search(h) or urlsplit(h).netloc.split(".")[-3:] != urlsplit(r.url).netloc.split(".")[-3:]:
                    continue
                if CAREER.search(t) or CAREER.search(urlsplit(h).path):
                    seen.add(h)
                    try:
                        sub = get(sess, h)
                        pages.append(sub.url)
                        links += [(a, b, row, "") for a, b, row in extract(sub.text, sub.url)]
                        if src.get("text_scan"):
                            texts.append((sub.url, html_text(sub.text)))
                    except Exception:
                        pass
    if not pages:
        raise RuntimeError("; ".join(errors) or "no page could be read")
    return links, pages, errors, texts


def text_posts(texts):
    """'Assistant Professor - English' written on a careers page itself (no separate notice link)."""
    out = []
    for page, txt in texts:
        for m in AP_ENGLISH.finditer(txt):
            if ENG_NOISE.search(txt[max(0, m.start() - 20):m.end() + 20]):
                continue
            st = max(0, m.start() - 60)
            st = txt.find(" ", st) + 1 if st else 0          # start on a word boundary
            snippet = norm(txt[st:m.end() + 100]).rsplit(" ", 1)[0]
            key = re.sub(r"\W+", " ", m.group(0).lower()).strip()
            out.append((snippet, page, hashlib.sha1(f"{clean_url(page)}|{key}".encode()).hexdigest()[:12]))
    return out


def is_priority(city, title, text=""):
    return bool(PRIORITY_CITIES.search(city or "") or PRIORITY_CITIES.search(title or ""))


def run_source(src, known, skipped, first_time=False):
    """Runs in a worker thread. Returns dict with status and new notices (does not touch the db)."""
    sess = session()
    links, pages, errors, texts = collect_links(sess, src)
    links.sort(key=lambda l: not is_english(l[0]))      # English in the title: look at these first
    cap = (MAX_FETCH_AUTO_FIRST if src.get("auto") else MAX_FETCH_FIRST_RUN) if first_time else MAX_FETCH_PER_SOURCE
    t0 = time.time()
    seen_ids, new, skip, fetched, dedup = [], [], [], 0, set()

    def add(uid, title, url, tier, posted, cat="unknown", last=None):
        new.append({"id": uid, "title": title[:300], "url": url, "source": src["name"],
                    "city": src.get("city", ""), "state": src.get("state", ""), "type": src.get("type", ""),
                    "priority": is_priority(src.get("city", ""), title), "tier": tier, "category": cat,
                    "posted": posted.isoformat() if posted else None,
                    "deadline": last.isoformat() if last else None,
                    "first_seen": TODAY.isoformat(), "last_seen": TODAY.isoformat()})

    for snippet, page, uid in text_posts(texts):
        if uid in dedup:
            continue
        dedup.add(uid)
        seen_ids.append(uid)
        if uid not in known and uid not in skipped:
            add(uid, snippet, page, "english", notice_dates(snippet, "")[0], category(snippet, ""))

    for title, url, in_row, hint in links:
        if time.time() - t0 > SOURCE_BUDGET:
            break
        if not candidate(title, url, in_row, src):
            continue
        uid = uid_of(url)
        if uid in dedup:
            continue
        dedup.add(uid)
        seen_ids.append(uid)
        if uid in known or uid in skipped:
            continue
        posted, newest = notice_dates(title, url)
        if not posted and _iso(hint):
            posted = newest = _iso(hint)
        if (newest and (TODAY - newest).days > MAX_AGE_DAYS) or (not newest and stale_by_year(title, url)):
            skip.append(uid)
            continue
        is_doc = bool(DOC.search(url))
        if not is_doc and not is_english(title):
            skip.append(uid)        # an HTML page can only qualify through its title
            continue
        need_text = is_doc or not is_english(title) or not posted or not TEACH.search(title)
        text = ""
        if need_text:
            if fetched >= cap:
                continue            # try again next run
            fetched += 1
            text = doc_text(sess, url) if is_doc else page_text(sess, url, title)
            if text is None:
                continue            # download failed: retry next run, don't mark as skipped
            if not posted:
                posted, newest = notice_dates("", "", text)
            if newest and (TODAY - newest).days > MAX_AGE_DAYS:
                skip.append(uid)
                continue
        tier = evaluate(title, url, text, src)
        if tier and is_closed(title, text, newest):
            tier = None
        if not tier:
            skip.append(uid)
            continue
        if len(title) < 15 and text and text.strip():
            title = norm(text)[:140]
        if len(title) < 8 or title.lower().strip(" .") in GENERIC:
            title = requests.utils.unquote(urlsplit(url).path.rsplit("/", 1)[-1]).rsplit(".", 1)[0].replace("_", " ") or title
        if re.search(r"x-amz-signature|[?&]signature=|[?&]expires=", url, re.I):
            url = src.get("page") or pages[0]      # signed link expires in minutes: point at the listing page
        add(uid, title, url, tier, posted, category(title, text), deadline(title, text, newest))
    return {"seen": seen_ids, "new": new, "skip": skip, "links": len(seen_ids), "pages": pages, "errors": errors}


def _iso(s):
    try:
        return dt.date.fromisoformat(s[:10]) if s else None
    except ValueError:
        return None


# ---------------------------------------------------------------- db / alerts
def load_db():
    if os.path.exists(DB_PATH):
        with open(DB_PATH, encoding="utf-8") as f:
            db = json.load(f)
    else:
        db = {}
    db.setdefault("meta", {}).setdefault("skipped", [])
    db["meta"].setdefault("ran", False)
    db.setdefault("sources", {})
    db.setdefault("items", {})
    for it in db["items"].values():       # migrate items written by the old version
        it.setdefault("state", "")
        it.setdefault("type", "")
        it.pop("loc_confirmed", None)
    return db


def telegram(msg):
    tok, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        print(msg)
        return
    for i in range(0, len(msg), 3800):
        try:
            requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": msg[i:i + 3800], "disable_web_page_preview": True}, timeout=30)
        except requests.RequestException as e:
            print("telegram failed:", e)


def main():
    db = load_db()
    with open(SRC_PATH, encoding="utf-8") as f:
        srcs = [s for s in json.load(f) if s.get("enabled", True)]
    items, skipped = db["items"], set(db["meta"]["skipped"])
    by_name = {s["name"]: s for s in srcs}
    for it in items.values():               # fill state/type for items stored by the old version
        s = by_name.get(it["source"], {})
        it["state"] = it.get("state") or s.get("state", "")
        it["type"] = it.get("type") or s.get("type", "")
        it["priority"] = is_priority(it.get("city", ""), it.get("title", ""))
    known = set(items)
    new, alerts = [], []

    with cf.ThreadPoolExecutor(WORKERS) as ex:
        futs = {ex.submit(run_source, s, known, skipped, not db["sources"].get(s["name"], {}).get("ok_once")): s
                for s in srcs}
        for fut in cf.as_completed(futs):
            src = futs[fut]
            prev = db["sources"].get(src["name"], {})
            first_time = not prev.get("ok_once")       # a source's first successful run is silent
            base = {"checked": TODAY.isoformat(), "verified": src.get("verified", False),
                    "state": src.get("state", ""), "url": src.get("url") or src["urls"][0]}
            try:
                res = fut.result()
            except Exception as e:
                streak = prev.get("fail_streak", 0) + 1
                db["sources"][src["name"]] = {**base, "ok": False, "error": str(e)[:160], "fail_streak": streak,
                                              "ok_once": prev.get("ok_once", False)}
                if streak == 3 and not src.get("auto"):
                    alerts.append(f"Source failing 3 days in a row: {src['name']} ({base['url']})")
                print(f"FAIL {src['name']}: {str(e)[:120]}")
                continue
            for uid in res["seen"]:
                if uid in items:
                    items[uid]["last_seen"] = TODAY.isoformat()
            skipped.update(res["skip"])
            for it in res["new"]:
                if it["id"] in items:
                    continue
                items[it["id"]] = it
                late = it["posted"] and (TODAY - dt.date.fromisoformat(it["posted"])).days > ALERT_MAX_AGE
                if not first_time and not late and it.get("category") != "reserved":
                    new.append(it)
            db["sources"][src["name"]] = {**base, "ok": True, "links": res["links"], "pages": len(res["pages"]),
                                          "fail_streak": 0, "ok_once": True,
                                          "warnings": res["errors"][:3]}
            print(f"ok   {src['name']}: {res['links']} candidate links, {len(res['new'])} new")

    # re-check stored notices with the current title rules (so rule fixes also clean old data)
    for uid in [u for u, it in items.items() if title_rejects(it["title"])]:
        del items[uid]
        skipped.add(uid)
    # closed: the last date has passed
    for uid in [u for u, it in items.items() if it.get("deadline") and it["deadline"] < TODAY.isoformat()]:
        del items[uid]
        skipped.add(uid)
    # forget notices that disappeared from their page long ago
    for uid in [u for u, it in items.items() if (TODAY - dt.date.fromisoformat(it["last_seen"])).days > 120]:
        del items[uid]
    db["meta"].update(ran=True, skipped=sorted(skipped))
    db["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes").replace("+00:00", "Z")
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with open(DB_PATH, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1, ensure_ascii=False)

    if new:
        new.sort(key=lambda i: (not i.get("priority"), i["type"] == "Private", i["tier"] != "english", i["source"]))
        lines = [f"{len(new)} new Assistant Professor (English) notice(s):"]
        for it in new:
            flag = "" if it["tier"] == "english" else " (check: English not confirmed)"
            star = "⭐ " if it.get("priority") else ""
            kind = " [Private]" if it["type"] == "Private" else ""
            lines.append(f"\n{star}• {it['title'][:160]}\n  {it['source']}{kind}, {it['city']}{flag}\n  {it['url']}")
        telegram("\n".join(lines))
    if alerts:
        telegram("\n".join(alerts))
    print(f"done: {len(new)} new alerts, {len(items)} notices stored")


if __name__ == "__main__":
    main()
