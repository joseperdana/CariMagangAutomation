#!/usr/bin/env python3
"""
daily_job_search_email_with_sheets.py — Render-ready version
Automated pipeline:
- Fetch remote entry-level/intern Data Science job postings
- Append NEW ones to a Google Sheet (service account)
- Send Gmail digest (top N new jobs) using Gmail API (OAuth token cached)
"""

import os, sys, requests, base64, xml.etree.ElementTree as ET
from datetime import datetime
from bs4 import BeautifulSoup
import gspread
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from email.mime.text import MIMEText

# ----- CONFIG -----
SERVICE_ACCOUNT_FILE = os.getenv("SERVICE_ACCOUNT_FILE", "service_credentials.json")
OAUTH_CLIENT_FILE = os.getenv("OAUTH_CLIENT_FILE", "client_secret.json")
TOKEN_FILE = os.getenv("TOKEN_FILE", "token.json")
SHEET_NAME = os.getenv("SHEET_NAME", "Cari Magang Automation")
TARGET_EMAIL = os.getenv("TARGET_EMAIL", "joseperdanat@gmail.com")
MAX_EMAIL_ITEMS = int(os.getenv("MAX_EMAIL_ITEMS", "10"))

KEYWORDS = [
    "data scientist", "data science", "intern", "internship",
    "entry level", "junior", "graduate"
]
# ------------------

# ---------- Google Sheets setup ----------
def open_sheet():
    try:
        gc = gspread.service_account(filename=SERVICE_ACCOUNT_FILE)
        sh = gc.open(SHEET_NAME)
        return sh.sheet1
    except Exception as e:
        print("ERROR: could not open Google Sheet. Check service account file and sharing. ->", e)
        sys.exit(1)

# ---------- Gmail setup ----------
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

def get_gmail_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, GMAIL_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(OAUTH_CLIENT_FILE, GMAIL_SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)

def send_email_via_gmail(to_email, subject, message_text):
    try:
        service = get_gmail_service()
        msg = MIMEText(message_text, "html")
        msg["to"] = to_email
        msg["subject"] = subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        print(f"✅ Email sent successfully to {to_email}")
    except Exception as e:
        print(f"❌ Failed to send email: {e}")

# ---------- Helpers ----------
def normalize_url(url):
    from urllib.parse import urlparse, urlunparse
    if not url: return ""
    try:
        p = urlparse(url)
        return urlunparse((p.scheme or "https", p.netloc, p.path.rstrip('/'), "", "", ""))
    except Exception:
        return url.split('?')[0]

# ---------- Job Fetchers ----------
def fetch_remoteok():
    out = []
    try:
        r = requests.get("https://remoteok.com/api", headers={"User-Agent":"job-aggregator"}, timeout=15)
        data = r.json()
        for item in data:
            if not isinstance(item, dict): continue
            title = item.get("position") or item.get("title","")
            company = item.get("company","")
            desc = item.get("description","") or ""
            link = item.get("url") or item.get("link") or ("https://remoteok.com"+str(item.get("slug","")))
            text = (title+" "+company+" "+desc).lower()
            if any(k in text for k in KEYWORDS):
                out.append({
                    "source":"RemoteOK","title":title,"company":company,
                    "url":link,"description":BeautifulSoup(desc,"html.parser").get_text()[:800]
                })
    except Exception as e:
        print("RemoteOK fetch error:", e)
    return out

def fetch_remotive():
    out=[]
    try:
        r = requests.get("https://remotive.io/api/remote-jobs?search=data+scientist", timeout=15)
        data = r.json()
        for job in data.get("jobs",[]):
            title = job.get("title","")
            comp = job.get("company_name","")
            desc = job.get("description","")
            link = job.get("url") or job.get("job_link") or ""
            text = (title+" "+comp+" "+desc).lower()
            if any(k in text for k in KEYWORDS):
                out.append({"source":"Remotive","title":title,"company":comp,"url":link,"description":BeautifulSoup(desc,"html.parser").get_text()[:800]})
    except Exception as e:
        print("Remotive fetch error:", e)
    return out

def fetch_weworkremotely():
    out=[]
    try:
        r = requests.get("https://weworkremotely.com/categories/remote-data-science-jobs.rss", timeout=15)
        root = ET.fromstring(r.content)
        for item in root.findall(".//item"):
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            desc = item.findtext("description") or ""
            text = (title+" "+desc).lower()
            if any(k in text for k in KEYWORDS):
                out.append({"source":"WeWorkRemotely","title":title,"company":"","url":link,"description":BeautifulSoup(desc,"html.parser").get_text()[:800]})
    except Exception as e:
        print("WeWorkRemotely fetch error:", e)
    return out

def fetch_indeed_rss():
    out=[]
    try:
        q = "data+scientist+intern+remote"
        rss = f"https://www.indeed.com/rss?q={q}&l=Remote"
        r = requests.get(rss, timeout=15)
        root = ET.fromstring(r.content)
        for item in root.findall(".//item"):
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            desc = item.findtext("description") or ""
            text = (title+" "+desc).lower()
            if any(k in text for k in KEYWORDS):
                out.append({"source":"Indeed (RSS)","title":title,"company":"","url":link,"description":BeautifulSoup(desc,"html.parser").get_text()[:800]})
    except Exception as e:
        print("Indeed RSS fetch error (expected sometimes):", e)
    return out

# ---------- Main ----------
def main():
    print(f"🚀 Running job fetcher at {datetime.now().isoformat()}")
    ws = open_sheet()

    # read existing links
    try:
        col8 = ws.col_values(8)
        existing_links = set(normalize_url(v) for v in col8[1:]) if len(col8) > 1 else set()
    except Exception as e:
        print("Error reading existing links:", e)
        existing_links = set()

    items = []
    items += fetch_remoteok()
    items += fetch_remotive()
    items += fetch_weworkremotely()
    items += fetch_indeed_rss()

    seen, unique = set(), []
    for it in items:
        norm = normalize_url(it.get("url","")) or (it.get("title","")+it.get("company",""))
        if norm not in seen:
            seen.add(norm)
            unique.append(it)

    new_items = [it for it in unique if normalize_url(it.get("url","")) not in existing_links]
    print(f"Found total {len(items)} raw items, {len(unique)} unique, {len(new_items)} new to add.")

    if new_items:
        rows = []
        today = datetime.now().strftime("%Y-%m-%d")
        for it in new_items:
            rows.append([today, it.get("source",""), it.get("title",""), it.get("company",""),
                         "Remote", "Intern/Entry-level", it.get("description",""), it.get("url","")])
        ws.append_rows(rows, value_input_option='USER_ENTERED')
        print(f"✅ Appended {len(rows)} rows to sheet.")

        to_send = new_items[:MAX_EMAIL_ITEMS]
        html = "<h3>New Remote Data Science Intern/Entry-Level Jobs</h3><ol>"
        for it in to_send:
            html += f"<li><b>{it['title']}</b> — {it['company']}<br>Source: {it['source']}<br><a href='{it['url']}'>Apply / View</a><br><small>{it['description'][:300]}...</small></li><br>"
        html += f"</ol><p>Logged to Google Sheet: <b>{SHEET_NAME}</b></p>"
        subject = f"Daily Job Digest — {datetime.now().strftime('%Y-%m-%d')}"
        send_email_via_gmail(TARGET_EMAIL, subject, html)
    else:
        print("No new items -> not sending email.")

if __name__ == "__main__":
    main()
