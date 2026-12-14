# Assistant Professor (English) vacancy tracker: North India

Every morning (06:00 IST) a GitHub Action runs `scraper.py`. It checks about 50 sources in `sources.json`:
the central and state universities of Delhi, Uttar Pradesh, Uttarakhand, Haryana, Punjab, Chandigarh,
Himachal Pradesh, Jammu & Kashmir and Rajasthan, the commissions that recruit college Assistant Professors
(UPESSC, HPSC, RPSC), and the major private universities of Delhi NCR, Lucknow and Meerut. It reads new notices (including
PDFs), keeps the ones for **Assistant Professor in English** (including guest/contract posts), saves them to `data/jobs.json`, and sends you a Telegram
message. `index.html` shows two sections, **Government universities & commissions** and **Private universities**.
In each, notices from the **priority cities** come first: Delhi NCR (Delhi, Noida, Greater Noida, Gurugram,
Faridabad, Ghaziabad, Sonipat), Lucknow and Meerut. Telegram alerts list them first too, marked ⭐.
To change the priority cities, edit `PRIORITY_CITIES` near the top of `scraper.py`.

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

Sources marked `"enabled": false` (BHU, Central University of Kashmir, DTU, Kurukshetra, MDU, HPU, JNVU, UPPSC,
Shiv Nadar, Manav Rachna, Integral) block automated reading or need a browser. Check them by hand; the `note` field says why.
The site footer ("Sources checked") shows which sources worked. A source that fails three days running sends a Telegram alert.

## Run locally
`pip install -r requirements.txt && python scraper.py && python -m http.server`, then open http://localhost:8000
