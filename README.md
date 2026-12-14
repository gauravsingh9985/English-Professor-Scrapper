# Assistant Professor (English) vacancy tracker: all India

Every morning (06:00 IST) a GitHub Action runs `scraper.py`. It checks about 450 sources listed in `sources.json`:

- all central universities, and state universities that teach humanities (from UGC's official lists);
- the IITs and NITs (their humanities departments hire English faculty);
- the state service commissions that recruit college Assistant Professors;
- major private and deemed universities (Ashoka, Jindal, Shiv Nadar, Amity, Christ, Manipal, Symbiosis, VIT, SRM, LPU, ...).

It keeps only **open Assistant Professor posts in English** (including guest/contract posts), saves them to
`data/jobs.json`, and sends a Telegram message. The website has three tabs: **Government**, **Private** and
**Sources checked**.

## Priority cities
Notices from priority cities are shown first. Two ways to change the list:
- **On the website**: click *⚙ Edit priority cities* (or *edit* next to the list at the top) and add or remove cities.
  This is saved in your browser only.
- **For everyone, including Telegram alert order**: edit `config.json` on GitHub
  (`"priority_cities": [...]`). The site uses this list as its default.

## Adding universities
`sources.json` has two kinds of entries:
- hand-checked entries (pointing straight at a recruitment page), and
- `"auto": true` entries made by `python tools/build_sources.py` from UGC's lists. These point at the homepage, and the
  scraper finds the careers / recruitment page by itself (`"follow": true`).

Run `python tools/build_sources.py` now and then to pick up new universities. Hand-checked entries are never overwritten.
To make a university more reliable, replace its `url` with its real recruitment page and remove `"auto": true`.

## Folder layout (important)
GitHub only runs the workflow if the files are in exactly these places:

```
.github/workflows/update.yml   <- the daily job (hidden folder; easy to lose when uploading)
data/jobs.json                 <- the results the site reads
index.html  scraper.py  sources.json  requirements.txt  README.md
```

If you upload through the GitHub website, drag the whole folder, or create
`.github/workflows/update.yml` by hand with *Add file → Create new file* and paste the contents in.
Folders whose names start with a dot are often skipped when you upload or zip.

## Set up (about 20 minutes, all free)
1. Create a GitHub account, then a new **public** repository, and upload everything in this folder (see above).
2. Settings → Pages → Source: *Deploy from a branch* → `main` / root. Your site appears at `https://<you>.github.io/<repo>/`.
3. Settings → Actions → General → Workflow permissions → **Read and write permissions** (so the job can save results).
4. Telegram alerts: message @BotFather → `/newbot` → copy the token. Message your new bot once, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
5. Repo → Settings → Secrets and variables → Actions → add `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.
6. Actions tab → *Update vacancies* → **Run workflow**. The first time a source is read, its existing notices
   are saved silently; alerts begin from the next run.

## How notices are judged
- **English**: the title or the notice text names English as the subject (also अंग्रेजी), for a teaching post.
  Boilerplate like "form can be filled in Hindi or English" or "Language: English" is ignored.
- **Check notice**: a scanned PDF for a teaching post that the scraper cannot read. Open it yourself.
- Notices only for Professor or Associate Professor are skipped.
- **Only open opportunities**: follow-ups of a closed process (document verification, screening, shortlists, results,
  interview schedules, admit cards, postponements, cancellations) are skipped, and so are notices whose last date or
  walk-in date has passed. Stored notices disappear automatically once their last date passes.
- **Category**: each notice is tagged *UR seats* (general/unreserved seats mentioned), *Reserved categories only*
  (backlog posts or special drives for SC/ST/OBC/EWS/PwBD), or untagged (not stated). The site's default filter,
  *Open to General (UR)*, hides reserved-only notices, and they don't trigger Telegram alerts.
- Notices dated more than 150 days ago, non-teaching posts, JRF/project posts, tenders and admissions are skipped.

## Adding or fixing a source
Each entry in `sources.json` looks like this:

```json
{"name": "University X", "url": "https://x.ac.in/recruitment", "city": "Agra", "state": "Uttar Pradesh", "type": "State"}
```

Optional fields:
- `"urls": [...]` to read several pages.
- `"follow": true` when the URL is a homepage: the scraper finds the careers or recruitment links itself.
- `"listing": true` for pages that contain only teaching vacancies (every PDF there is considered).
- `"text_scan": true` for careers pages that list posts as text ("Assistant Professor – English") instead of PDFs.
- `"json": true` for sites built in JavaScript where the URL is the site's data API.
- `"enabled": false` to switch a source off.

Auto sources whose website was down or blocked when the list was built are marked `"enabled": false`, as are (BHU, Central University of Kashmir, DTU, Kurukshetra, MDU, HPU, JNVU, UPPSC,
Shiv Nadar, Manav Rachna, Integral) block automated reading or need a browser. Check them by hand; the `note` field says why.
The site footer ("Sources checked") shows which sources worked. A source that fails three days running sends a Telegram alert.

## Run locally
`pip install -r requirements.txt && python scraper.py && python -m http.server`, then open http://localhost:8000
