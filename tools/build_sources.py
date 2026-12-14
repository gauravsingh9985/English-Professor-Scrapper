#!/usr/bin/env python3
"""Rebuild the all-India part of sources.json from UGC's official university lists.

Usage:  python tools/build_sources.py            (downloads the UGC lists, writes sources.json)
Hand-curated entries already in sources.json (anything without "auto": true) are kept and win over
auto entries for the same website. Auto entries use "follow": true, so the scraper finds each
university's careers / recruitment page from its homepage by itself."""
import json, os, re, subprocess, sys
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "sources.json")
UGC = "https://www.ugc.gov.in/universitydetails/Getuniversity_details?unitypeID={}"   # 1 central 2 state 3 private 4 deemed

# state universities without an English department (specialised universities)
SPECIALISED = re.compile(
    r"agricult|krishi|veterinar|animal|fisher|horticult|forestry|dairy|medical|health|ayush|ayurved|homoeo|unani|"
    r"yoga|pharma|nursing|dental|technolog|technical|engineering|polytechnic|\blaw\b|legal|juridical|police|forensic|"
    r"defence|sports|physical education|music|fine arts|performing|sanskrit|veda|skill|maritime|aviation|"
    r"rail|planning|architecture|design|rehabilitation|petroleum|energy|mines|mining|tribal art|film|"
    r"\bdigital\b|informatics|information|data science|teacher education|shiksha|management|commerce|"
    r"cooperative|labour|nalanda|astronomy|science and technology|cancer|biotech|space|statistic", re.I)

PRIVATE_SPECIALISED = re.compile(r"agricult|skill|medical|health|pharma|dental|nursing|ayurved", re.I)

# major private / deemed universities (matched against UGC names)
MAJOR_PRIVATE = re.compile(
    r"ashoka|shiv nadar|jindal global|^amity|sharda|galgotias|bennett|bml munjal|manav rachna|lovely professional|"
    r"^chandigarh university|chitkara|thapar|petroleum and energy studies|graphic era|nirma|ahmedabad university|"
    r"flame|azim premji|krea|^jain|christ|alliance university|^pes university|presidency university|reva university|"
    r"manipal|vellore institute|^srm|amrita|kalinga institute of industrial|siksha .?o.? anusandhan|symbiosis|"
    r"narsee monjee|mit world peace|d\.?\s*y\.?\s*patil|bharati vidyapeeth|banasthali|jamia hamdard|birla institute of technology and science|"
    r"shanmugha|karunya|gla university|sri sri university|centurion|adamas|mahindra university|woxsen|plaksha|rishihood|"
    r"ganpat|parul|navrachana|jaypee institute|integral university|subharti|shobhit|mody university|ramaiah|"
    r"st\.? xavier|loyola|madras christian|hindustan institute|sathyabama|vit-ap|vit bhopal|kiit|nmims|"
    r"o\.?p\.? jindal|apeejay|g\.?d\.? goenka|k\.?r\.? mangalam|ncu|northcap|sgt university|lingaya", re.I)

NATIONAL = [  # Institutes of National Importance with Humanities departments (not in UGC lists)
 ("IIT Bombay","https://www.iitb.ac.in/","Mumbai","Maharashtra"),("IIT Delhi","https://home.iitd.ac.in/","Delhi","Delhi"),
 ("IIT Madras","https://www.iitm.ac.in/","Chennai","Tamil Nadu"),("IIT Kanpur","https://www.iitk.ac.in/","Kanpur","Uttar Pradesh"),
 ("IIT Kharagpur","https://www.iitkgp.ac.in/","Kharagpur","West Bengal"),("IIT Roorkee","https://www.iitr.ac.in/","Roorkee","Uttarakhand"),
 ("IIT Guwahati","https://www.iitg.ac.in/","Guwahati","Assam"),("IIT Hyderabad","https://www.iith.ac.in/","Hyderabad","Telangana"),
 ("IIT (BHU) Varanasi","https://www.iitbhu.ac.in/","Varanasi","Uttar Pradesh"),("IIT (ISM) Dhanbad","https://www.iitism.ac.in/","Dhanbad","Jharkhand"),
 ("IIT Ropar","https://www.iitrpr.ac.in/","Rupnagar","Punjab"),("IIT Bhubaneswar","https://www.iitbbs.ac.in/","Bhubaneswar","Odisha"),
 ("IIT Gandhinagar","https://iitgn.ac.in/","Gandhinagar","Gujarat"),("IIT Jodhpur","https://www.iitj.ac.in/","Jodhpur","Rajasthan"),
 ("IIT Patna","https://www.iitp.ac.in/","Patna","Bihar"),("IIT Indore","https://www.iiti.ac.in/","Indore","Madhya Pradesh"),
 ("IIT Mandi","https://www.iitmandi.ac.in/","Mandi","Himachal Pradesh"),("IIT Palakkad","https://iitpkd.ac.in/","Palakkad","Kerala"),
 ("IIT Tirupati","https://www.iittp.ac.in/","Tirupati","Andhra Pradesh"),("IIT Jammu","https://www.iitjammu.ac.in/","Jammu","Jammu & Kashmir"),
 ("IIT Dharwad","https://www.iitdh.ac.in/","Dharwad","Karnataka"),("IIT Bhilai","https://www.iitbhilai.ac.in/","Bhilai","Chhattisgarh"),
 ("IIT Goa","https://iitgoa.ac.in/","Goa","Goa"),
 ("NIT Tiruchirappalli","https://www.nitt.edu/","Tiruchirappalli","Tamil Nadu"),("NIT Warangal","https://www.nitw.ac.in/","Warangal","Telangana"),
 ("NIT Karnataka (Surathkal)","https://www.nitk.ac.in/","Surathkal","Karnataka"),("NIT Calicut","https://nitc.ac.in/","Kozhikode","Kerala"),
 ("NIT Rourkela","https://www.nitrkl.ac.in/","Rourkela","Odisha"),("MNNIT Allahabad","https://www.mnnit.ac.in/","Prayagraj","Uttar Pradesh"),
 ("MNIT Jaipur","https://www.mnit.ac.in/","Jaipur","Rajasthan"),("MANIT Bhopal","https://www.manit.ac.in/","Bhopal","Madhya Pradesh"),
 ("VNIT Nagpur","https://vnit.ac.in/","Nagpur","Maharashtra"),("NIT Durgapur","https://nitdgp.ac.in/","Durgapur","West Bengal"),
 ("NIT Jalandhar","https://www.nitj.ac.in/","Jalandhar","Punjab"),("NIT Kurukshetra","https://nitkkr.ac.in/","Kurukshetra","Haryana"),
 ("NIT Hamirpur","https://nith.ac.in/","Hamirpur","Himachal Pradesh"),("NIT Srinagar","https://nitsri.ac.in/","Srinagar","Jammu & Kashmir"),
 ("NIT Patna","https://www.nitp.ac.in/","Patna","Bihar"),("NIT Raipur","https://www.nitrr.ac.in/","Raipur","Chhattisgarh"),
 ("NIT Jamshedpur","https://www.nitjsr.ac.in/","Jamshedpur","Jharkhand"),("NIT Silchar","https://www.nits.ac.in/","Silchar","Assam"),
 ("SVNIT Surat","https://www.svnit.ac.in/","Surat","Gujarat"),("NIT Delhi","https://nitdelhi.ac.in/","Delhi","Delhi"),
 ("NIT Uttarakhand","https://nituk.ac.in/","Srinagar (Garhwal)","Uttarakhand"),("NIT Goa","https://www.nitgoa.ac.in/","Goa","Goa"),
 ("NIT Puducherry","https://www.nitpy.ac.in/","Karaikal","Puducherry"),("NIT Agartala","https://www.nita.ac.in/","Agartala","Tripura"),
 ("NIT Meghalaya","https://www.nitm.ac.in/","Shillong","Meghalaya"),("NIT Mizoram","https://www.nitmz.ac.in/","Aizawl","Mizoram"),
 ("NIT Manipur","https://www.nitmanipur.ac.in/","Imphal","Manipur"),("NIT Andhra Pradesh","https://nitandhra.ac.in/","Tadepalligudem","Andhra Pradesh"),
]
COMMISSIONS = [  # recruit Assistant Professors for government colleges
 ("MP Public Service Commission","https://mppsc.mp.gov.in/","Indore","Madhya Pradesh"),
 ("Bihar State University Service Commission","https://bsusc.bihar.gov.in/","Patna","Bihar"),
 ("Bihar Public Service Commission","https://www.bpsc.bihar.gov.in/","Patna","Bihar"),
 ("West Bengal College Service Commission","https://wbcsc.org.in/","Kolkata","West Bengal"),
 ("Teachers Recruitment Board, Tamil Nadu","https://trb.tn.gov.in/","Chennai","Tamil Nadu"),
 ("Karnataka Public Service Commission","https://kpsc.kar.nic.in/","Bengaluru","Karnataka"),
 ("Kerala Public Service Commission","https://www.keralapsc.gov.in/","Thiruvananthapuram","Kerala"),
 ("Andhra Pradesh Public Service Commission","https://psc.ap.gov.in/","Vijayawada","Andhra Pradesh"),
 ("Telangana Public Service Commission","https://www.tspsc.gov.in/","Hyderabad","Telangana"),
 ("Gujarat Public Service Commission","https://gpsc.gujarat.gov.in/","Gandhinagar","Gujarat"),
 ("Odisha Public Service Commission","https://www.opsc.gov.in/","Cuttack","Odisha"),
 ("Jharkhand Public Service Commission","https://www.jpsc.gov.in/","Ranchi","Jharkhand"),
 ("Chhattisgarh Public Service Commission","https://psc.cg.gov.in/","Raipur","Chhattisgarh"),
 ("Assam Public Service Commission","https://apsc.nic.in/","Guwahati","Assam"),
 ("Punjab Public Service Commission","https://www.ppsc.gov.in/","Patiala","Punjab"),
 ("Himachal Pradesh Public Service Commission","https://www.hppsc.hp.gov.in/","Shimla","Himachal Pradesh"),
 ("Uttarakhand Public Service Commission","https://psc.uk.gov.in/","Haridwar","Uttarakhand"),
 ("J&K Public Service Commission","https://jkpsc.nic.in/","Jammu","Jammu & Kashmir"),
 ("Maharashtra Public Service Commission","https://mpsc.gov.in/","Mumbai","Maharashtra"),
 ("Goa Public Service Commission","https://gpsc.goa.gov.in/","Panaji","Goa"),
]

def fetch(n):
    out = subprocess.run(["curl", "-s", "-A", "Mozilla/5.0", "-H", "X-Requested-With: XMLHttpRequest",
                          "--max-time", "120", UGC.format(n)], capture_output=True, check=True).stdout
    return json.loads(out)["List"]

def clean_state(s):
    s = re.sub(r"\bAnd\b", "&", " ".join((s or "").split()).title())
    return {"Delhi (Nct)": "Delhi", "Nct Of Delhi": "Delhi", "Orissa": "Odisha", "Pondicherry": "Puducherry"}.get(s, s)

def city_of(addr):
    parts = [p.strip(" .-") for p in re.split(r"[,\n]", addr or "") if p.strip(" .-")]
    for p in reversed(parts):
        p = re.sub(r"\b(dist(rict)?|pin|pincode)\b.*$", "", re.sub(r"[-–]?\s*\d{6}", "", p), flags=re.I).strip(" .-")
        if p and not re.search(r"\d", p) and len(p) < 30:
            return p.title()
    return ""

def site(url):
    url = (url or "").strip()
    if not url or " " in url:
        return None
    if not url.startswith("http"):
        url = "https://" + url.lstrip("/")
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc.lower()}/" if "." in p.netloc else None

def host(u):
    return re.sub(r"^www\.", "", urlsplit(u).netloc.lower())

def main():
    cur = json.load(open(SRC, encoding="utf-8"))
    curated = [s for s in cur if not s.get("auto")]
    taken = {host(u) for s in curated for u in (s.get("urls") or [s["url"]])}
    taken |= {host(s.get("home", "")) for s in curated if s.get("home")}
    new = []
    def add(name, url, city, state, typ):
        h = host(url)
        if not h or h in taken:
            return
        taken.add(h)
        new.append({"name": name, "url": url, "city": city, "state": state, "type": typ,
                    "follow": True, "verified": False, "auto": True})
    for n, typ in ((1, "Central"), (2, "State"), (4, "Deemed (private)"), (3, "Private")):
        for u in fetch(n):
            name = " ".join(u["uni_name"].split())
            url = site(u.get("url"))
            if not url:
                continue
            if typ in ("State", "Central") and SPECIALISED.search(name):
                continue
            if typ in ("Private", "Deemed (private)"):
                if not MAJOR_PRIVATE.search(name) or PRIVATE_SPECIALISED.search(name):
                    continue
                typ = "Private"
            add(name, url, city_of(u.get("address")), clean_state(u.get("state")), typ)
    for name, url, city, state in NATIONAL:
        add(name, url, city, state, "National Institute")
    for name, url, city, state in COMMISSIONS:
        add(name, url, city, state, "Commission")
    json.dump(curated + new, open(SRC, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"{len(curated)} curated + {len(new)} auto sources")

if __name__ == "__main__":
    main()
