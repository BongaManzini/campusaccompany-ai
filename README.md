<p align="center">
  <img src="app/static/logo.png" alt="CampusAccompany AI — Student Dialogue & Early Insights" width="280">
</p>

# CampusAccompany AI (DIRISA Student Datathon 2026 · Team Overfitters)

**Live Public Site:** https://campusaccompany-ai.netlify.app

From Student Grievances to Constructive Institutional Action — an ethics-by-design student protest intelligence, early-intervention, education, and stakeholder decision-support platform.

## Quick Start
```bash
.venv/bin/python app/app.py
# Open http://127.0.0.1:5000
```
*(To set up from scratch: `python3 -m venv .venv && .venv/bin/pip install -r app/requirements.txt`)*

## Platform Modules
1. **Early Warning (`/` · Tab 1):** Interactive South Africa campus risk map (11 universities), historical wave presets, transparent 4-factor breakdown (`0.40E + 0.25V + 0.20N + 0.15H`), 75-day risk & incident timeline, 7-axis emotion radar, scannable 3-tile decision brief, and anonymised signal feed.
2. **Live Lab & NLP (Tab 2):** Real-time animated conversation thread simulator scored live by the calibrated Linear SVM model, plus a Context-Aware NLP Sandbox comparing ML vs. naive keyword false alarms with word-level attribution.
3. **Protest Intelligence (Tab 3):** Empirical SASM (803,563 tweets, Oct 2015 72h surge) & SCAD (1,133 events) audit visuals, 2015–2016 monthly campaign wave explorer, grievance theme matrix, and 8.0× early-warning lift validation.
4. **Stakeholder Hub (Tab 4):** Interactive 4-stage Grievance-to-Action Kanban board connecting Students, SRCs, and University Management with 24h constructive response SLAs.
5. **Rights & Support (Tab 5):** Section 17 peaceful assembly distinction spectrum (HSRC 2025), interactive peaceful protest readiness checklist, Omodan (2023) constructive engagement guide, and filterable student support directory.
6. **Ethics & Research (Tab 6):** Privacy-by-design guardrails (16 PII fields stripped, campus-day aggregation), auditable data cleaning funnel, documented limitations, and peer-reviewed literature links.

## Repository Layout
- `notebook/CampusAccompany_AI.ipynb` — Full data-science lifecycle notebook (Restart & Run All to reproduce artefacts).
- `src/campus_lib.py` & `src/synth.py` — Shared cleaning, spell-fixing, lexicon, risk aggregation, and synthetic SASM-schema generator.
- `app/` — Flask web application (`app.py`, `scenarios.py`, `templates/index.html`, `static/styles.css`, `static/app.js`).
- `artifacts/` — Trained calibrated Linear SVM, word-level surrogate explainer, vocabulary, config, and aggregated campus-day feeds.
- **Real Data Drop-In:** Place `SASM2015_16.sav`/`.csv` (and optional `campus_events.csv`) in `data/`, delete `artifacts/`, and re-run the notebook (`python app/rebuild_artifacts.py`).
