"""
synth.py - SYNTHETIC stand-in for the SASM 2015-16 tweet corpus (schema = official codebook, 27 columns)
plus a campus incident table (stand-in for SCAD / DHET damage records).

The real data was NOT supplied with the brief, so this generator lets the whole pipeline run end to end.
It deliberately injects the problems the cleaning section must solve: missing values, exact + near
duplicates, retweet copies, mixed timestamp formats and spelling errors / slang.
Numbers produced from it are ILLUSTRATIVE ONLY - re-run the notebook on real data before quoting any metric.
"""
import numpy as np, pandas as pd
from campus_lib import CAMPUSES, CAMPAIGNS

TOPIC_PHRASE = {
    "NSFAS / funding": ["NSFAS allowances", "NSFAS payments", "bursary payouts", "NSFAS funding"],
    "Registration": ["registration", "online registration", "the registration process", "admissions"],
    "Residence": ["residence allocation", "res placement", "accommodation", "the res waiting list"],
    "Historical debt": ["historical debt", "the financial exclusion list", "outstanding fees blocks", "debt clearance"],
    "Fees": ["the fee increase", "tuition fees", "fees", "free education"],
    "Outsourcing": ["outsourcing", "outsourced workers' pay", "insourcing of cleaners"],
    "Decolonisation": ["curriculum transformation", "the language policy", "decolonisation", "the statue debate"],
    "Safety & security": ["private security on campus", "police presence", "campus safety", "the arrests"],
    "Wi-Fi / ICT": ["the student portal", "campus wifi", "the network"],
    "Food": ["the dining hall food", "meal allowances", "cafeteria prices"],
    "Exams": ["the exam timetable", "supplementary exams", "deferred exams"],
}
TOPICS_L = list(TOPIC_PHRASE)
DEMANDS = ["fees fall", "management meets the SRC", "debt is cleared", "workers are insourced", "NSFAS pays", "the fee increase is scrapped", "residence is allocated"]
PLACES = ["admin block", "Senate House", "main gate", "registrar's office", "library", "Vice-Chancellor's office"]

COMPLAINT = [
    "{C} {T} still not sorted. Three weeks now. {H}",
    "Waited {n} hours in the queue at {C} and still nothing about {T}",
    "Why is {T} always a problem at {C}? @{O} please respond",
    "So tired of the delays with {T}. {C} students are stuck and nobody tells us anything",
    "{T} at {C} is unacceptable. Still waiting for a response from management {H}",
    "Another day, another delay with {T}. We are fed up at {C}",
    "No communication about {T} from {C} again. Students are anxious and angry",
    "My friends at {C} got blocked because of {T}. This is unfair",
]
ESCALATE = [
    "Shutdown {C} tomorrow. Nobody enters the gates until {D}. {H}",
    "Class boycott from Monday at {C} until {D}",
    "We will occupy the {P} until management listens. {D} {H}",
    "Block the gates at {C} tonight, no registration until {D}",
    "Enough is enough. Meet at the {P} at 5 tomorrow, we are shutting {C} down. {H}",
    "Everyone to the main gate at dawn. Wear your SRC colours. {C} stands together until {D}",
    "No lectures, no exams, no registration until {D}. {C} shutdown starts tomorrow",
    "We are locking down {C} tonight. Bring your friends. {D} or nothing {H}",
    "Barricade the entrance at {C} at 6am. We disrupt until {D}",
    "Tomorrow we boycott classes at {C}. Spread the word {H}",
    "If management ignores us again, {C} will not be the same on Monday. {D}",       # implicit: no lexicon keyword
    "Tell everyone: gates, 5am, {C}. Come ready. {H}",
    "Students at {C} are done asking nicely. See you at the {P} tomorrow until {D}",
    "No lectures will happen at {C} this week, we will make sure of it. {D}",
    "Enough is enough, {C}. Tomorrow nobody goes to class until {D} {H}",
]
HARD_NEG = [  # contain escalation keywords but are NOT disruption mobilisation
    "Wi-Fi shutdown at {C} tonight for maintenance, ICT apologises for the inconvenience",
    "March exam timetable for {C} is out, check the portal",
    "Fourth block of res at {C} has no hot water again",
    "Enough is enough with the loadshedding, my laptop battery is dead",
    "Study group will occupy the library 3rd floor tonight at {C}, bring snacks",
    "Peaceful sanctioned march at {C} approved by management, safety marshals in place {H}",
    "The council will not boycott the vote, the SRC election at {C} goes ahead",
    "Boycott the cafeteria coffee? Honestly the new prices are fine, I will just carry on",
    "Lecturers at {C} say the shutdown of the old lab is for renovations",
    "Enough is enough, {C} must fix {T}. Writing to the registrar today",                 # keyword, no mobilisation
    "I am so close to joining the boycott but I have a test at {C} tomorrow",
    "Honestly I would join a march if someone organised one at {C}",
    "Heard rumours of a shutdown at {C} but management says classes continue",
    "Management warns against any shutdown or occupation of {C} and urges dialogue",
    "Calls to occupy the {P} at {C} were condemned by the SRC, which urges talks on {T}",
    "Will the SRC boycott the graduation ceremony at {C}? Official answer expected Friday",
]
OFFICIAL = [
    "Management has met the SRC. Registration at {C} extended until Friday",
    "Statement: {C} is engaging student leaders on {T}. Updates will follow",
    "Notice: {T} queries can be directed to the helpdesk at {C}",
    "{C} confirms the academic calendar is unchanged. Classes continue",
]
HOPE = [
    "Thank you SRC for engaging, hopeful about the agreement on {T} at {C}",
    "Great news, {T} resolved at {C}. Relieved and grateful",
    "Looking forward to the dialogue between {C} management and students on {T}",
    "Progress at {C} today. {T} sorted for most students, I appreciate the effort",
]
NEWS = [
    "Students at {C} gathered peacefully today to raise concerns about {T} {H}",
    "{C} management says talks on {T} will continue this week",
    "Police were seen at the entrance of {C} as students discussed {T}",
    "Analysis: why {T} keeps surfacing at South African universities like {C}",
]
CHATTER = [
    "Cannot wait for the long weekend after these tests at {C}",
    "Anyone selling a second hand calculator at {C}? Pls DM",
    "Library at {C} is full again, where do you all study?",
    "Great turnout at the career fair today",
]

def _typo(word, rng):
    if len(word) < 5: return word
    i = int(rng.integers(1, len(word) - 2)); k = rng.integers(0, 3)
    if k == 0: return word[:i] + word[i + 1] + word[i] + word[i + 2:]      # swap
    if k == 1: return word[:i] + word[i + 1:]                              # drop
    return word[:i] + word[i] + word[i:]                                   # double

def _corrupt(text, rng):
    toks = text.split()
    cand = [j for j, t in enumerate(toks) if t.isalpha() and len(t) >= 5]
    for j in rng.choice(cand, size=min(len(cand), int(rng.integers(1, 3))), replace=False) if cand else []:
        toks[j] = _typo(toks[j], rng)
    t = " ".join(toks)
    for a, b in [("please", "pls"), ("tomorrow", "2morrow"), ("registration", "regstration")]:
        if a in t.lower() and rng.random() < 0.5: t = t.replace(a, b)
    return t

def make_synthetic(seed=2026, start="2015-03-01", end="2016-12-15"):
    rng = np.random.default_rng(seed)
    days = pd.date_range(start, end, freq="D"); T = len(days)
    camps = list(CAMPUSES)
    waves = [("2015-03-16", 18, 0.8), ("2015-10-20", 14, 1.0), ("2016-02-15", 10, 0.4), ("2016-09-20", 18, 1.0)]
    nat = np.zeros(T)
    for c, w, a in waves:
        nat += a * np.exp(-0.5 * ((np.arange(T) - (pd.Timestamp(c) - days[0]).days) / w) ** 2)
    # --- incidents (property-damage / disruption events) per campus ----------------------------
    events = []
    for c in camps:
        k = rng.poisson(5 + 4 * CAMPUSES[c]["mult"]); p = 0.1 + nat; p /= p.sum()
        picks = sorted(rng.choice(T, size=k, replace=False, p=p)); last = -99
        for d in picks:
            if d - last >= 6:
                events.append(dict(campus=c, date=days[d], damage=int(rng.random() < 0.45 + 0.25 * nat[d]),
                                   est_cost_rm=round(float(rng.lognormal(0.0, 1.0)) * (1.5 if rng.random() < 0.4 else 0.4), 2)))
                last = d
    ev = pd.DataFrame(events)
    ev.loc[ev["damage"] == 0, "est_cost_rm"] = 0.0
    # --- latent grievance g[c,t] -----------------------------------------------------------------
    g = {c: 0.30 * CAMPUSES[c]["mult"] * nat for c in camps}
    for _, e in ev.iterrows():
        di = (e["date"] - days[0]).days
        for dd in range(-5, 4):
            t = di + dd
            if 0 <= t < T:
                g[e["campus"]][t] += np.exp(-abs(dd) / 2.5) * (1.0 if dd <= 0 else 0.6)
    # --- tweets ------------------------------------------------------------------------------------
    rows = []; tid = 7.0e17
    for c in camps:
        for t in range(T):
            gg = min(g[c][t], 1.5)
            n = rng.poisson(0.9 * (0.5 + CAMPUSES[c]["mult"]) * (1 + 4.0 * gg))
            for _ in range(n):
                topic = TOPICS_L[int(rng.integers(len(TOPICS_L)))]
                m = days[t].month
                if m in (1, 2) and rng.random() < 0.35: topic = "Registration"
                if m in (3, 4) and rng.random() < 0.20: topic = "NSFAS / funding"
                p_esc = 0.03 + 0.42 * min(gg, 1.0)
                u = rng.random()
                if u < p_esc: kind = "esc"
                else:
                    kind = rng.choice(["complaint", "hard", "official", "hope", "news", "chat"], p=[.50, .14, .09, .09, .10, .08])
                lab = int(kind == "esc")
                if rng.random() < 0.07: lab = 1 - lab                                          # 7% label noise (annotation error)
                bank = dict(esc=ESCALATE, complaint=COMPLAINT, hard=HARD_NEG, official=OFFICIAL, hope=HOPE, news=NEWS, chat=CHATTER)[kind]
                camp_tag = c if rng.random() < 0.88 else ""
                text = bank[int(rng.integers(len(bank)))].format(
                    C=camp_tag or "campus", T=str(rng.choice(TOPIC_PHRASE[topic])), n=int(rng.integers(2, 9)),
                    D=str(rng.choice(DEMANDS)), P=str(rng.choice(PLACES)), O=f"{c}_official",
                    H=(str(rng.choice(CAMPAIGNS)) if rng.random() < 0.6 else ""))
                if not camp_tag: text = text.replace(" at campus", "").replace("campus ", "", 1) if rng.random() < .0 else text
                if rng.random() < 0.18: text = _corrupt(text, rng)
                if rng.random() < 0.10: text += "!" * int(rng.integers(1, 4))
                official = kind in ("official",) or rng.random() < 0.04
                ts = days[t] + pd.Timedelta(seconds=int(rng.integers(6 * 3600, 23 * 3600)))
                tid += int(rng.integers(1, 5e6))
                rt_ct = int(rng.negative_binomial(1, 0.35) * (1 + 2 * gg + (kind == "esc"))); 
                rows.append(dict(Timestamp=ts, Tweet_ID=int(tid), Actual_tweet=text.strip(), Retweets=rt_ct,
                                 Favorites=int(rt_ct * rng.uniform(0.8, 2.5)), Responses=int(rng.poisson(1 + 3 * gg)),
                                 User_verified=int(official), gt_escalation=lab, gt_campus=c, gt_kind=kind))
    df = pd.DataFrame(rows).sort_values("Timestamp").reset_index(drop=True)
    n = len(df)
    uid = rng.integers(1e6, 9e8, size=n)
    df["User_ID"] = uid; df["User_name"] = [f"user_{u % 100000:05d}" for u in uid]; df["User_screen_name"] = "Student " + (uid % 977).astype(str)
    df["Tweet_permalink_path"] = "/status/" + df["Tweet_ID"].astype(str)
    df["User_image_url"] = "https://example.invalid/img.png"
    df["User_followers"] = rng.lognormal(5.5, 1.6, n).astype(int); df["User_following"] = rng.lognormal(5.2, 1.2, n).astype(int)
    df["User_created"] = (pd.Timestamp("2009-01-01") + pd.to_timedelta(rng.integers(0, 2500, n), unit="D")).strftime("%Y-%m-%d")
    df["User_tweets"] = rng.lognormal(7, 1.4, n).astype(int)
    df["Source"] = rng.choice(["Twitter for Android", "Twitter for iPhone", "Twitter Web Client", "TweetDeck"], n, p=[.45, .3, .2, .05])
    df["Tweet_language"] = rng.choice(["en", "und", "af", None], n, p=[.93, .04, .01, .02])
    df["Media_link"] = np.where(rng.random(n) < 0.15, "https://example.invalid/media/" + df["Tweet_ID"].astype(str), None)
    df["Location_name"] = np.where(rng.random(n) < 0.07, df["gt_campus"], None)
    df["Location_fullname"] = np.where(df["Location_name"].notna(), df["Location_name"] + ", South Africa", None)
    locs = {c: [c, CAMPUSES[c]["full"], "South Africa"] for c in camps}
    df["User_location"] = [str(rng.choice(locs[c])) if rng.random() < 0.7 else None for c in df["gt_campus"]]
    df["User_timezone"] = np.where(rng.random(n) < 0.75, "Pretoria", None)
    df["Hashtags"] = df["Actual_tweet"].str.findall(r"#\w+").str.join(" ").replace("", None)
    df["Responses_to_tweeter"] = rng.poisson(3, n); df["Mentions_of_tweeter"] = rng.poisson(2, n)
    df["Campaign"] = df["Hashtags"].str.extract(r"(#\w+)")[0].fillna("Unlabelled")
    # --- retweet copies (near-duplicates with new IDs) ---------------------------------------------
    rt = df.sample(frac=0.08, random_state=seed).copy()
    rt["Actual_tweet"] = "RT @" + rt["User_name"] + ": " + rt["Actual_tweet"]
    rt["Tweet_ID"] = rt["Tweet_ID"] + rng.integers(1, 9999, len(rt))
    rt["Timestamp"] = rt["Timestamp"] + pd.to_timedelta(rng.integers(60, 36000, len(rt)), unit="s")
    rt["User_ID"] = rng.integers(1e6, 9e8, len(rt)); rt["User_name"] = [f"user_{u % 100000:05d}" for u in rt["User_ID"]]
    df = pd.concat([df, rt], ignore_index=True)
    # --- inject mess ------------------------------------------------------------------------------
    n = len(df)
    ts = df["Timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    alt = rng.random(n) < 0.04
    ts[alt] = df.loc[alt, "Timestamp"].dt.strftime("%d/%m/%Y %H:%M")
    df["Timestamp"] = ts
    for col, p in [("User_followers", .02), ("User_following", .02), ("User_tweets", .015), ("Retweets", .01), ("Favorites", .01)]:
        df[col] = df[col].astype("float"); df.loc[rng.random(n) < p, col] = np.nan
    df.loc[rng.random(n) < 0.004, "Actual_tweet"] = ""
    dup = df.sample(frac=0.015, random_state=1)                                  # exact duplicate rows
    dup2 = df.sample(frac=0.01, random_state=2).copy(); dup2["Responses"] = dup2["Responses"] + 1   # re-scrape: same ID
    df = pd.concat([df, dup, dup2], ignore_index=True).sample(frac=1, random_state=3).reset_index(drop=True)
    return df, ev
