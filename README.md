# CampusAccompany AI

**Discipline:** AI & Data Science

CampusAccompany AI is an early-warning and response-planning web app for South African universities. It analyzes public student discussions to spot rising frustration early, giving university leadership and student representatives a shared view of emerging grievances—such as NSFAS delays, fee blocks, or housing shortages—before disputes escalate into campus shutdowns.

Live demo: https://campusaccompany-ai.netlify.app

## What it does

- **Historical Timeline (2015–2016):** Scrubs day-by-day through historical dates, including `#RhodesMustFall` and `#FeesMustFall`, or jumps to key events to replay how risk scores, maps, and response plans shift over time.
- **Campus Traffic Light & Risk Scoring:** Monitors 11 South African universities (including Wits, UCT, UNISA, UKZN, UJ, UP, UWC, and CPUT) with a 0–100 risk score, the top active grievance topic, and a Green / Amber (respond within 24–48 hours) / Red (same-day leadership and SRC meeting) status.
- **Campus & Surrounds Map:** Plots all 11 institutions with quick zoom views for Gauteng, the Western Cape, and a 2 km surrounding-area view. Highlights nearby roads, transit routes, shops, and off-campus residences (such as Braamfontein and Jan Smuts Ave near Wits, or Symphony Way between UWC and CPUT) as Safe, Caution, or In Danger, and flags spillover risk at neighboring campuses.
- **3-Step Response Plan:** Pairs the primary grievance with a direct fix (such as opening an NSFAS clearance desk or pausing fee blocks during talks), assigns tasks across University Leaders, SRC, and Support & Safety, and lists relief desks and safe commuter access options.
- **Action Board ("Who Does What"):** Tracks joint tasks across `New`, `Talking`, `Action Underway`, and `Resolved` stages for University Management, Student Affairs, SRC, Campus Safety, Sasria, and DHET.
- **Student Rights & Support Directory:** Includes a peaceful assembly readiness checklist (peer marshals, designated memorandum recipient, 24–48 hour written reply commitment) and links to NSFAS/debt desks, emergency housing, food relief, 24/7 trauma counselling, and university ombud/legal clinics.
- **Technical & NLP Views (`For Technical Users` menu):**
  - **GIS & Risk Dashboard:** Ranks all 11 campuses, breaks down the 0–100 score (`escalation words + post volume spike + negative sentiment + recent protest history`), tracks sentiment after official announcements, plots a 75-day trend, and displays anonymized sample posts.
  - **Live NLP & Tweet Lab:** Tests custom text or replays threads post-by-post to show context-aware classification over simple keyword matching (e.g., ignoring `"Wi-Fi shutdown tonight for maintenance"` while flagging `"Block the main gate tomorrow morning"`).

## Validation

The escalation model was validated against **803,563 South African protest tweets** and **1,133 historical conflict records**. Across the historical data, High and Critical alerts correspond to an **8x higher likelihood of campus disruption within the next 3 days** if no intervention occurs.

## Stack

- **Frontend:** JavaScript, HTML, CSS (`index.html`, `static/`)
- **Data:** Static dataset files (`data/`)
- **Hosting:** Static deployment on Netlify (`_redirects`)

## Running locally

There is no build step or package installation required. Serve the repository root over a local HTTP server so the browser can load files from `data/` and `static/`:

```bash
python3 -m http.server 8000
```

Then open `http://localhost:8000` in your browser.
