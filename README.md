# CampusAccompany AI

**Live Demo:** [https://campusaccompany-ai.netlify.app](https://campusaccompany-ai.netlify.app)

> **CampusAccompany AI** is an early-warning and peace-building tool for South African universities — it listens to public student conversations online, spots rising frustration early, and gives university leaders and student leaders a clear plan to talk and fix problems before protests turn into campus shutdowns, injuries, or property damage.

---

## 💡 The Big Idea: Why It Exists

Most campus protests do not happen overnight. Students usually complain for days about real problems — delayed NSFAS allowances, fee blocks, nowhere to sleep, or long registration queues — and only shut down gates when they feel ignored.

Instead of waiting for a crisis (or sending in heavy security), **CampusAccompany AI** acts like a smoke alarm for student frustration, giving everyone time to sit down and solve the real issue early.

---

## 🧭 Everything Inside the App

### 1. Everyday Screens (Main Navbar)

#### 🕒 The Time Bar (Top of the Home Screen)
* **What it does:** Lets you move forward and backward through real historical dates (2015–2016, including `#RhodesMustFall` and `#FeesMustFall`) or jump to key moments in one click.
* **Why it’s there:** Shows how the warning light, map, and action plan react day-by-day as tension rises or calms down.

#### 🚦 The Campus Traffic Light (Home — Left Panel)
Pick any of the **11 monitored South African universities** (such as Wits, UCT, UNISA, UKZN, UJ, UP, and others) and immediately see a glowing Traffic Light, a **worry score out of 100**, and the **#1 issue** students are talking about (*NSFAS funding, Tuition fees, Historical debt, Registration, Residence housing, Food, Safety*, etc.):

| Status | Meaning | Recommended Response |
| :--- | :--- | :--- |
| 🟢 **Green (All calm)** | Normal everyday campus chatter. | Keep listening. |
| 🟠 **Amber (Getting heated)** | Students are getting frustrated. | Explain what is being done or meet within **24–48 hours**. |
| 🔴 **Red (Talk right now)** | High tension and shutdown talk. | Leaders and student reps meet **today** and open emergency help desks. |

#### 🗺️ The Map & Surrounding Areas in Danger (Home — Middle Panel)
* **Interactive Campus View:** Shows all 11 universities on a map of South Africa, with quick zoom buttons for **Gauteng**, **Western Cape**, and **Surrounds** (a close-up 2 km neighbourhood view).
* **Surrounding Danger Zones:** When tension rises on a campus, nearby streets, bus routes, shops, and off-campus student residences are affected too (for example, *Braamfontein* and *Jan Smuts Ave* around Wits, or *Symphony Way* shared between UWC and CPUT). The map highlights which surrounding areas are **Safe**, need **Caution**, or are **In Danger**, and warns if a neighbouring university nearby is also heating up.

#### 🛠️ The 3-Step Solution Plan (Home — Right Panel)
Right next to the traffic light and map, the app provides a plain-English response plan broken into `1 → 2 → 3` so nobody has to guess what to do:
1. **Step 1 — Fix the Main Issue Early:** A practical fix matched to the exact problem students are upset about (e.g., opening a fast-track NSFAS clearance desk or pausing fee blocks during talks).
2. **Step 2 — Who Works Together:** Assigns clear jobs side-by-side to **University Leaders**, **Student Leaders (SRC)**, and **Support & Safety** so nobody works alone.
3. **Step 3 — Direct Student Help & Safe Access:** Shows which student relief desk to open right now and how to keep commuters and surrounding roads safe.

#### 📋 Action Board ("Who Does What" Tab)
* **Shared Workflow:** Moves tasks across stages (`New` → `Talking` → `Action Underway` → `Resolved`).
* **Multi-Stakeholder Coordination:** Connects all six groups involved in campus stability:
  1. University Management
  2. Student Affairs
  3. SRC (Student Leaders)
  4. Campus Safety
  5. Sasria (public risk insurer)
  6. DHET (Department of Higher Education)
* **One-Click Creation:** Add new joint action items directly from the Home solution panel.

#### ⚖️ Student Rights & Help Tab
Reminds everyone that **peaceful, unarmed protest is a protected constitutional right in South Africa** — anger or criticism online is never treated as a crime.
* **Peaceful Assembly Readiness Checklist:** Ensures peer marshals, a designated leader to receive student memorandums, and a **24–48 hour written reply promise** are in place.
* **Student Support Directory:** Connects struggling students directly to real help:
  * NSFAS & Debt Desks
  * Emergency Housing
  * Food Relief
  * 24/7 Trauma Counselling
  * University Ombud / Legal Clinic

---

### 2. Behind-the-Scenes Proof (`For Technical Users ▾` Menu)

Kept neatly tucked in the navbar so everyday users aren't overwhelmed, while technical judges, researchers, and analysts can inspect the methodology and data:

* **📊 GIS & Risk Dashboard:** The full analyst view showing all 11 universities ranked by risk, active alerts, a plain breakdown of how the **0–100 score** is calculated (*escalation words + jump in post volume + negative mood + recent protest history*), student sentiment reactions to official university announcements, a 75-day trend line, and sample anonymous posts.
* **🧪 Live NLP & Tweet Lab (Smart Post Tester):** Paste any message or press **Play Thread** to watch a real campus story unfold post-by-post. Proves the model understands context rather than simple keyword matching:
  * *"Wi-Fi shutdown tonight for maintenance"* → Correctly ignored as harmless.
  * *"Block the main gate tomorrow morning"* → Triggers an early dialogue alert.
* **📈 Model Proof & Statistics:** Validated on **803,563 real South African protest tweets** and **1,133 historical conflict records**, showing that when the tool raises a **High/Critical** alert, real campus disruptions are **8× more likely within the next 3 days** unless leaders intervene.
* **🛡️ Data Audit &
