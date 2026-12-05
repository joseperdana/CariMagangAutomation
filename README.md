# CariMagangAutomation

A daily job-search pipeline. It pulls remote entry-level and intern Data Science
postings from four job boards, appends the ones it hasn't seen before to a Google
Sheet, and emails a digest of the top few.

Built to scratch my own itch: I was opening the same four boards by hand every
morning and re-reading postings I'd already dismissed.

## What it does

Each run, in order:

1. **Fetches from four sources.** Each fetcher is wrapped individually, so one
   board being down or rate-limited doesn't abort the run.

   | Source | Transport |
   |---|---|
   | RemoteOK | JSON API |
   | Remotive | JSON API (`?search=data+scientist`) |
   | WeWorkRemotely | RSS, remote-data-science-jobs category |
   | Indeed | RSS |

2. **Filters by keyword.** Keeps a posting if its title, company and description
   concatenated contain any of: `data scientist`, `data science`, `intern`,
   `internship`, `entry level`, `junior`, `graduate`.

3. **Deduplicates within the run** by URL normalised to scheme + host + path —
   query strings and trailing slashes dropped, so the same posting syndicated
   with different tracking parameters collapses to one row.

4. **Skips what's already logged.** Reads column H of the sheet and drops any
   posting whose normalised URL is already there, so re-running the same day is
   a no-op rather than a duplicate.

5. **Appends the rest** as 8-column rows: date, source, title, company,
   `Remote`, `Intern/Entry-level`, first 800 characters of the description, URL.

6. **Emails an HTML digest** of the first `MAX_EMAIL_ITEMS` new postings via the
   Gmail API. When nothing is new it sends nothing instead of an empty email.

## Running it

### Prerequisites

- Python 3
- A Google Cloud project with the **Sheets** and **Gmail** APIs enabled
- A Google Sheet named `Cari Magang Automation` with a header row (the code skips
  row 1 when reading column H)

### Install

```bash
git clone https://github.com/joseperdana/CariMagangAutomation.git
cd CariMagangAutomation

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

### Credentials

Three JSON files, none of them in this repo — `*.json` is gitignored on purpose.

| File | What it is | Where it comes from |
|---|---|---|
| `service_credentials.json` | Service-account key; `gspread` writes the sheet with it | Cloud console → service account → keys. **Then share the sheet with the service account's email address** — otherwise `open_sheet()` prints an error and exits 1. |
| `client_secret.json` | OAuth client ID, desktop-app type; used to send mail as you | Cloud console → credentials → OAuth client ID |
| `token.json` | Cached user token | Written automatically on first run. Don't create it by hand. |

### Run

```bash
python main.py
```

The first run opens a browser for the Gmail consent screen and writes
`token.json`. Subsequent runs refresh that token silently.

## Configuration

Everything is an environment variable with a default:

| Variable | Default |
|---|---|
| `SERVICE_ACCOUNT_FILE` | `service_credentials.json` |
| `OAUTH_CLIENT_FILE` | `client_secret.json` |
| `TOKEN_FILE` | `token.json` |
| `SHEET_NAME` | `Cari Magang Automation` |
| `TARGET_EMAIL` | my own address — **set this** |
| `MAX_EMAIL_ITEMS` | `10` |

## Known limitations

Listed plainly, because anyone running this will hit them:

1. **The Indeed fetch fails regularly.** Indeed throttles and reshapes that RSS
   endpoint; the code catches the failure and prints `expected sometimes`.
   Treat Indeed as a bonus source, not a dependency.

2. **The first run cannot be headless.** `InstalledAppFlow.run_local_server()`
   needs a browser, so despite the "Render-ready" note in the module docstring
   you have to generate `token.json` on a desktop and copy it to the server.

3. **Dependencies are unpinned.** No versions, no upper bounds, so an upstream
   breaking release breaks a fresh install. Nothing here has been version-tested.

4. **Keyword matching is substring-only.** A posting that says "this is not an
   entry level role" still matches `entry level`. There is no scoring and no
   ranking — the digest order is fetch order.

5. **No scheduling included.** No cron entry, no GitHub Action. Run it yourself
   or wire it up to something that does.

6. **No tests.** Every fetcher talks to a live third-party endpoint; none of them
   is behind an interface that could be faked.
