"""
White Collar Realty - Lead Intelligence engine (rule-based, explainable).

Design rules (anti-hallucination):
1. Every extracted value must come from a regex match in the client's remarks
   (or, as a clearly labelled fallback, from a recorded column).
2. Every value keeps the exact sentence it came from as Evidence.
3. If nothing matches -> "Not Available". We never guess.
4. Latest remarks are read first; previous remarks are only a fallback.
   If both state something different, the latest wins AND a conflict note is kept.
5. A final verify() step checks every Evidence snippet really exists in the
   source text, so the tool cannot output evidence it made up.
"""
import re
from datetime import datetime, timedelta

NA = "Not Available"

# ---------------------------------------------------------------- helpers
def sentences(text):
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+", str(text).strip())
    return [p.strip() for p in parts if p.strip()]


def find(patterns, text, flags=re.I):
    """Return (match, sentence) for the first pattern that matches any sentence."""
    for sent in sentences(text):
        for pat in patterns:
            m = re.search(pat, sent, flags)
            if m:
                return m, sent
    return None, None


def norm_phone(p):
    digits = re.sub(r"\D", "", str(p or ""))
    return digits[-10:] if len(digits) >= 10 else digits


# ---------------------------------------------------------------- budget
MONEY = r"(₹\s?\d+(?:\.\d+)?(?:\s?[–-]\s?\d+(?:\.\d+)?)?\s?Cr|AED\s?\d+(?:\.\d+)?\s?M)"


def money_value(s):
    """Upper value in a comparable unit (INR Cr or AED M) - for conflict checks only."""
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    cur = "AED" if "AED" in s else "INR"
    return cur, float(nums[-1]) if nums else None


def extract_budget(prev, latest, recorded):
    qual = r"(?:(maximum|max|up to|upto|stretch to|around|about)\s+(?:\w+\s+){0,2})?"
    for src, text, conf in (("latest", latest, 92), ("previous", prev, 70)):
        m, sent = find([qual + MONEY], text)
        if m:
            amount = re.sub(r"\s+", " ", m.group(2))
            word = (m.group(1) or "").lower()
            label = {"maximum": "Max ", "max": "Max ", "up to": "Up to ", "upto": "Up to ",
                     "stretch to": "Up to ", "around": "~", "about": "~"}.get(word, "")
            if re.search(r"cannot stretch|can't stretch", text or "", re.I):
                label = "Max (fixed) "
            return label + amount, sent, conf, src
    if recorded:
        return f"{recorded} (recorded field only)", f"Recorded_Budget = {recorded}", 50, "recorded"
    return NA, "", 85, None


# ---------------------------------------------------------------- timeline
TIMELINE_RULES = [
    (r"not\s+(?:looking\s+)?to invest before ([A-Z][a-z]+ \d{4})", lambda m: f"Not before {m.group(1)}"),
    (r"call in ([A-Z][a-z]+ \d{4})", lambda m: f"Not before {m.group(1)} (callback requested)"),
    (r"no investment for at least (\d+ months)", lambda m: f"Not for at least {m.group(1)}"),
    (r"not to follow up for the next (\d+ months)", lambda m: f"Not for {m.group(1)} (no contact)"),
    (r"within (\d+\s?[–-]?\s?\d*\s?(?:days|months|weeks))", lambda m: f"Within {m.group(1)}"),
    (r"after Diwali, roughly (\d+ months)", lambda m: f"After Diwali (~{m.group(1)})"),
    (r"finalize .* this month", lambda m: "This month (if unit liked)"),
    (r"'?sometime next year'?", lambda m: "Vague: 'sometime next year' (no month given)"),
    (r"\b(?:maybe|probably|possibly)?\s*next year\b", lambda m: f"Vague: '{m.group(0).strip()}' (no month given)"),
    (r"no plan to buy anything right now", lambda m: "No current plan"),
    (r"reconnect after (\d+ weeks)", lambda m: f"Not stated (asked to reconnect after {m.group(1)})"),
    (r"(this quarter)", lambda m: "This quarter"),
]


def extract_timeline(prev, latest):
    for src, text, conf in (("latest", latest, 88), ("previous", prev, 60)):
        for pat, fn in TIMELINE_RULES:
            m, sent = find([pat], text)
            if m:
                c = conf - 25 if "Vague" in fn(m) or "Not stated" in fn(m) else conf
                return fn(m), sent, c, src
    return NA, "", 85, None


# ---------------------------------------------------------------- purpose
def extract_purpose(prev, latest):
    rules = [(r"end[\s-]use", "End Use"), (r"\binvest(?:ment|or)?\b", "Investment")]
    for src, text, conf in (("latest", latest, 90), ("previous", prev, 72)):
        for sent in sentences(text):
            for pat, label in rules:
                m = re.search(pat, sent, re.I)
                # skip negated mentions: "NOT looking to invest", "no investment"
                if m and not re.search(r"\b(not|no)\b[^.]{0,20}$", sent[: m.start()], re.I):
                    return label, sent, conf, src
    return NA, "", 85, None


# ---------------------------------------------------------------- projects / location
PROJECTS = [("M3M BRABUS", r"(?:M3M\s+)?BRABUS"), ("DLF Privana", r"DLF Privana")]
LOCATIONS = [("Golf Course Extension Road", r"Golf Course Extension Road"),
             ("Dwarka Expressway", r"Dwarka Expressway"),
             ("Dubai", r"\bDubai\b")]


def extract_list(items, prev, latest, recorded_fallback=None, label=""):
    found, ev = [], []
    for src, text in (("latest", latest), ("previous", prev)):
        for name, pat in items:
            m, sent = find([pat], text)
            if m and name not in found:
                found.append(name)
                ev.append(sent)
        if found:
            return ", ".join(found), " | ".join(dict.fromkeys(ev)), (90 if src == "latest" else 70), src
    if recorded_fallback:
        return f"{recorded_fallback} ({label} field only)", f"{label} = {recorded_fallback}", 50, "recorded"
    return NA, "", 85, None


# ---------------------------------------------------------------- site visit
VISIT_RULES = [
    (r"site visit completed", "Completed"),
    (r"site visit (?:is )?confirmed|confirmed (?:she|he) can visit", "Confirmed"),
    (r"tentative", "Tentative"),
    (r"(?:brother|wife|husband|family) may visit", "Tentative (family member, client not confirmed)"),
    (r"can visit any .* no day is fixed|no day is fixed", "Tentative (no day fixed)"),
    (r"wants to visit .* next weekend", "Tentative (planned next weekend, not fixed)"),
    (r"not ready for site visit this week", "Not this week"),
    (r"do not push for a site visit|has not agreed to a site visit", "Not Agreed Yet"),
    (r"before (?:scheduling|deciding on) visit|no site visit date yet", "Not Scheduled (pending info)"),
    (r"may travel to Dubai next month", "Tentative (may travel to Dubai next month)"),
    (r"not interested", "Not Interested"),
]


def extract_visit(prev, latest):
    for src, text, conf in (("latest", latest, 92), ("previous", prev, 65)):
        for pat, label in VISIT_RULES:
            m, sent = find([pat], text)
            if m:
                return label, sent, conf, src
    return NA, "", 85, None


# ---------------------------------------------------------------- objections
OBJECTION_RULES = [
    (r"after selling", "Must sell existing property first"),
    (r"wife will take the final decision", "Wife is final decision maker"),
    (r"discussing with family", "Family discussion needed"),
    (r"has not confirmed any visit", "Client herself not committed to visit"),
    (r"cannot stretch", "Budget too low for requirement (cannot stretch)"),
    (r"funds are tied up", "Funds tied up in another property"),
    (r"after annual bonus", "Waiting for annual bonus"),
    (r"flight confirmation", "Waiting for flight confirmation"),
    (r"comparing", "Comparing with competing project"),
    (r"legal/RERA", "Needs legal/RERA details"),
    (r"payment plan (?:first|is suitable)|payment plan .* before", "Payment plan must suit"),
    (r"only if numbers make sense", "ROI must justify purchase"),
    (r"if (?:she|he) likes the unit", "Depends on liking the unit"),
    (r"not interested|no plan to buy", "No current buying intent"),
    (r"not to follow up|do not (?:call|contact)|don't (?:call|contact)", "Asked not to be contacted"),
    (r"call later", "Asked to call later"),
    (r"No budget or project discussed|No new requirement captured", "No requirement captured"),
    (r"only casually asked", "Only casual price enquiry"),
]


def extract_objections(latest):
    out, ev = [], []
    for pat, label in OBJECTION_RULES:
        m, sent = find([pat], latest)
        if m and label not in out:
            out.append(label)
            ev.append(sent)
    if not out:
        return NA, "", 85
    return "; ".join(out), " | ".join(dict.fromkeys(ev)), 88


# ---------------------------------------------------------------- requested items
REQUEST_RULES = [
    (r"BRABUS details", "BRABUS details"), (r"floor plan", "floor plan"),
    (r"send location", "location"), (r"payment plan", "payment plan"),
    (r"brochure", "brochure"), (r"comparison", "BRABUS vs DLF Privana comparison"),
    (r"3 options", "3 property options"), (r"rental yield", "expected rental yield"),
    (r"rental/resale outlook", "rental/resale outlook"), (r"legal/RERA", "legal/RERA details"),
    (r"available units|current availability|inventory", "available units/inventory"),
    (r"exit/rental case", "exit/rental case"), (r"alternative project", "alternative projects within budget"),
    (r"best final offer", "best final offer"),
    (r"ready or near-ready", "ready/near-ready unit options"),
]


def requested_items(latest):
    return [label for pat, label in REQUEST_RULES if re.search(pat, latest or "", re.I)]


# ---------------------------------------------------------------- scoring
def score(r, row):
    """Explainable additive score. Each rule adds/subtracts points and records why."""
    pts, why = 50, []

    def add(n, reason):
        nonlocal pts
        pts += n
        why.append(f"{'+' if n >= 0 else ''}{n} {reason}")

    v, t, latest = r["Site_Visit_Status"], r["Timeline"], row["Latest_Remarks"] or ""
    if v == "Completed": add(25, "site visit completed")
    elif v == "Confirmed": add(20, "site visit confirmed")
    elif v.startswith("Tentative"): add(5, "visit possible but not fixed")
    elif v in ("Not Agreed Yet", "Not this week"): add(-5, "has not agreed to visit yet")

    if re.search(r"negotiat", latest, re.I) or row["Current_Status"] == "Negotiation":
        add(15, "actively negotiating")
    if re.search(r"Not before|Not for|No current plan|at least", t): add(-25, "no purchase for a long time")
    elif re.search(r"30 days|this month|Within 2 months", t): add(15, "buying within ~1-2 months")
    elif re.search(r"3–4 months|3 months|Diwali", t): add(5, "timeline ~3-4 months")
    elif "Vague" in t: add(-10, "vague timeline")

    if r["Budget"] != NA and "recorded" not in r["Budget"]: add(5, "budget stated in remarks")
    pm, lm = re.search(MONEY, row["Previous_Remarks"] or ""), re.search(MONEY, latest)
    if pm and lm and money_value(lm.group(1))[1] > money_value(pm.group(1))[1]             and money_value(lm.group(1))[0] == money_value(pm.group(1))[0]:
        add(5, "budget increased vs earlier")
    if re.search(r"\d BHK|two units|exact available units|ready or near-ready", latest): add(5, "specific requirement")
    if re.search(r"very interested", latest, re.I): add(5, "client says very interested")

    obj = r["Objection_or_Dependency"]
    if "cannot stretch" in obj: add(-20, "budget does not fit requirement")
    if "No current buying intent" in obj or "Asked not to be contacted" in obj: add(-30, "no current intent / do-not-contact")
    if "No requirement captured" in obj: add(-25, "no requirement captured")
    if "casual" in obj: add(-10, "casual enquiry only")
    soft = [o for o in obj.split("; ") if o and o not in (NA,) and not any(
        k in o for k in ("cannot stretch", "No current", "not to be contacted", "call later", "No requirement", "casual"))]
    if soft:
        add(-3 * min(len(soft), 4), f"{len(soft)} open dependency(ies)")

    pts = max(2, min(98, pts))
    if pts >= 70: temp = "Hot"
    elif pts >= 40: temp = "Warm"
    else: temp = "Cold"
    return pts, temp, why


# ---------------------------------------------------------------- next action + whatsapp
def next_action(r, row, req, dup_of):
    obj, v, t = r["Objection_or_Dependency"], r["Site_Visit_Status"], r["Timeline"]
    last = row["Last_Contact_Date"]
    if dup_of:
        return f"Possible duplicate of {dup_of} (same phone) - merge records, then call once"
    if "not to be contacted" in obj:
        when = (last + timedelta(days=182)).strftime("%d %b %Y") if last else "6 months"
        return f"Do NOT contact. Set reminder for {when}"
    steps = []
    send = [x for x in req if x != "best final offer"]
    if send: steps.append("Send " + ", ".join(send))
    if "Negotiation" in row["Current_Status"] or "best final offer" in req:
        steps.insert(0, "Get best final offer approved and share TODAY")
    if v == "Confirmed": steps.append("Confirm visit timing a day before")
    if v.startswith("Tentative"): steps.append("Follow up to lock a visit date")
    if v == "Completed" and "best final offer" not in req: steps.append("Push for closing")
    m = re.search(r"(?:call|reconnect) (?:next week|after \d+ weeks|in [A-Z][a-z]+ \d{4})", row["Latest_Remarks"] or "")
    if m: steps.append(m.group(0)[0].upper() + m.group(0)[1:])
    if "No current" in obj or "Not for" in t or "Not before" in t:
        if not m: steps.append("Move to long-term nurture; send occasional updates only")
    if "No requirement captured" in obj: steps.append("Call back and capture budget/requirement")
    if "keep receiving updates" in (row["Latest_Remarks"] or ""): steps.append("Add to updates list; share Golf Course Extension Road updates; ask for a timeline")
    if "travel to Dubai next month" in (row["Latest_Remarks"] or ""): steps.append("Plan Dubai site visits for next month")
    if "cannot stretch" in obj: steps.append("Suggest 4 BHK options within ₹3 Cr only")
    return "; ".join(steps) if steps else "Call to qualify requirement"


def whatsapp(r, row, req, dup_of):
    first = (row["Client_Name"] or "").split()[0]
    obj, v = r["Objection_or_Dependency"], r["Site_Visit_Status"]
    if dup_of:
        return "(No message - merge duplicate first)"
    if "not to be contacted" in obj:
        return "(No message - client asked not to be contacted)"
    if "No requirement captured" in obj:
        return f"Hi {first}, you asked us to call later. Please let me know a convenient time to speak."
    msg = f"Hi {first}, "
    if req:
        msg += f"as requested, sharing the {', '.join(req[:3])}."
    else:
        msg += "thank you for your time."
    if v == "Confirmed":
        m = re.search(r"(on \w+ at \d+ ?[AP]M|tomorrow at \d+ ?[AP]M)", row["Latest_Remarks"])
        if m: msg += f" Looking forward to seeing you {m.group(1)}."
    elif v.startswith("Tentative"):
        msg += " Do let me know once you can confirm a convenient visit day."
    m = re.search(r"in ([A-Z][a-z]+ \d{4})", row["Latest_Remarks"] or "")
    if m and "call" in row["Latest_Remarks"]:
        msg += f" Noted, I will reach out in {m.group(1)}."
    elif re.search(r"reconnect after (\d+ weeks)", row["Latest_Remarks"] or ""):
        msg += " As discussed, I will reconnect in " + re.search(r"after (\d+ weeks)", row["Latest_Remarks"]).group(1) + "."
    elif re.search(r"call next week", row["Latest_Remarks"] or ""):
        msg += " I will call you next week as discussed."
    elif re.search(r"keep receiving updates", row["Latest_Remarks"] or ""):
        msg += " I will keep sharing Golf Course Extension Road updates."
    return msg


# ---------------------------------------------------------------- conflicts / duplicates
def conflicts(row, budget_src):
    notes = []
    prev, latest = row["Previous_Remarks"] or "", row["Latest_Remarks"] or ""
    pm, lm = re.search(MONEY, prev), re.search(MONEY, latest)
    if pm and lm and money_value(pm.group(1)) != money_value(lm.group(1)):
        notes.append(f"Budget changed: earlier {pm.group(1)} -> latest {lm.group(1)} (latest used)")
    rec = str(row["Recorded_Budget"] or "")
    if rec and lm and rec.replace(" ", "") not in lm.group(1).replace(" ", ""):
        if money_value(rec) != money_value(lm.group(1)):
            notes.append(f"Recorded_Budget '{rec}' differs from remarks '{lm.group(1)}'")
    if re.search(r"Plans changed|Decision is now|no longer", latest, re.I):
        notes.append("Latest remark says plans changed vs previous remark")
    if row["Current_Status"] == "Site Visit" and re.search(r"tentative", latest, re.I):
        notes.append("Status says 'Site Visit' but visit is only tentative")
    return "; ".join(notes) if notes else "None"


def find_duplicates(df):
    seen, dup = {}, {}
    for _, row in df.iterrows():
        key = norm_phone(row["Phone"])
        if key in seen:
            dup[row["Lead_ID"]] = seen[key]
            dup.setdefault(seen[key], row["Lead_ID"])
        else:
            seen[key] = row["Lead_ID"]
    return dup


# ---------------------------------------------------------------- main
def clean_row(row):
    """Empty / NaN cells become None so they can never leak into output as 'nan'."""
    out = {}
    for k, v in dict(row).items():
        if v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v.strip() in ("", "nan")):
            v = None
        out[k] = v
    for k in ("Previous_Remarks", "Latest_Remarks", "Current_Status", "Client_Name", "Phone"):
        out[k] = out.get(k) or ""
    return out


def process(df):
    dups = find_duplicates(df)
    out = []
    for _, raw_row in df.iterrows():
        row = clean_row(raw_row)
        prev, latest = row["Previous_Remarks"], row["Latest_Remarks"]
        b, b_ev, b_c, b_src = extract_budget(prev, latest, row["Recorded_Budget"])
        t, t_ev, t_c, _ = extract_timeline(prev, latest)
        p, p_ev, p_c, _ = extract_purpose(prev, latest)
        pr, pr_ev, pr_c, _ = extract_list(PROJECTS, prev, latest, row["Recorded_Project"], "Recorded_Project")
        lo, lo_ev, lo_c, _ = extract_list(LOCATIONS, prev, latest, row["Market"], "Market")
        v, v_ev, v_c, _ = extract_visit(prev, latest)
        o, o_ev, o_c = extract_objections(latest)
        r = {"Lead_ID": row["Lead_ID"], "Client_Name": row["Client_Name"], "Market": row["Market"],
             "Budget": b, "Timeline": t, "Purpose": p, "Projects_Discussed": pr,
             "Location_Preference": lo, "Site_Visit_Status": v, "Objection_or_Dependency": o}
        prob, temp, why = score(r, row)
        req = requested_items(latest)
        dup_of = None
        if row["Lead_ID"] in dups:
            other = dups[row["Lead_ID"]]
            # keep the richer/older record as primary; flag the later one
            dup_of = other if row["Lead_ID"] > other else None
        r["Next_Action"] = next_action(r, row, req, dup_of)
        r["Lead_Temperature"] = temp
        r["Buying_Probability_0_100"] = prob
        confs = [b_c, t_c, p_c, v_c, o_c]
        conf = round(sum(confs) / len(confs))
        cf = conflicts(row, b_src)
        if cf != "None": conf -= 5
        r["Confidence_0_100"] = conf
        ev = {"Budget": b_ev, "Timeline": t_ev, "Purpose": p_ev, "Site visit": v_ev, "Objection": o_ev}
        r["Evidence"] = " || ".join(f"{k}: \"{s}\"" for k, s in ev.items() if s)
        r["Suggested_WhatsApp"] = whatsapp(r, row, req, dup_of)
        r["Score_Explanation"] = "Base 50; " + "; ".join(why) + f" => {prob}"
        r["Conflicts_Flagged"] = cf
        r["Duplicate_Of"] = dups.get(row["Lead_ID"], "None")
        r["Field_Confidence"] = f"Budget {b_c}, Timeline {t_c}, Purpose {p_c}, Projects {pr_c}, Location {lo_c}, Visit {v_c}, Objection {o_c}"
        out.append(r)
    return out


def verify(results, df):
    """Anti-hallucination check: every quoted evidence must exist in the source row."""
    problems = []
    src = {row["Lead_ID"]: " ".join(str(row[c] or "") for c in df.columns) for _, row in df.iterrows()}
    for r in results:
        for quote in re.findall(r'"(.*?)"', r["Evidence"]):
            for q in quote.split(" | "):
                q = re.sub(r"^\w+ = ", "", q)
                if q not in src[r["Lead_ID"]]:
                    problems.append((r["Lead_ID"], q))
    return problems
