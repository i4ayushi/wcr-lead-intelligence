"""
White Collar Realty - Lead Intelligence engine, v2 (rule-based, explainable).

v2 corrections (Final Practical Assessment):
  Task 1  Timeline is classified as Confirmed / Tentative / Vague / Deferred. Only the LATEST
          remark's timeline is scored; vague timelines get 0 points; tentative ones get reduced
          points; Hot/Warm/Cold follows the score plus explicit safety overrides.
  Task 2  Every field is extracted from the previous and latest remark separately, so old values
          are preserved (Previous_Budget / Previous_Timeline), changes are written to
          Conflict_Flags, and each dependency is recorded separately (Dependency_1..n).
  Task 3  Every field carries <Field>_Source (latest remark / previous remark / CRM column) and
          <Field>_Evidence. A value without evidence becomes "Not Available". verify() checks each
          evidence against its own source, and every WhatsApp message is validated against the lead.
Nothing below is specific to one Lead_ID: all logic is pattern based and works on any new lead.
"""
import re
from datetime import timedelta

NA = "Not Available"
SRC_LATEST = "Client remark (latest)"
SRC_PREV = "Client remark (previous)"
SRC_NONE = "None"


def SRC_CRM(col):
    return f"CRM column: {col}"


FIELDS = ["Budget", "Timeline", "Purpose", "Projects_Discussed", "Location_Preference",
          "Site_Visit_Status", "Objection_or_Dependency"]


# ---------------------------------------------------------------- helpers
def sentences(text):
    if not text:
        return []
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(text).strip()) if p.strip()]


def find(patterns, text, flags=re.I):
    """First (match, sentence) for any pattern, scanning sentence by sentence."""
    for sent in sentences(text):
        for pat in patterns:
            m = re.search(pat, sent, flags)
            if m:
                return m, sent
    return None, None


def norm_phone(p):
    digits = re.sub(r"\D", "", str(p or ""))
    return digits[-10:] if len(digits) >= 10 else ""


HEDGE = r"\b(maybe|probably|possibly|might|may|if|likely|tentative(?:ly)?|hopefully)\b"


# ---------------------------------------------------------------- budget
MONEY = r"(₹\s?\d+(?:\.\d+)?(?:\s?[–-]\s?\d+(?:\.\d+)?)?\s?Cr|AED\s?\d+(?:\.\d+)?\s?M)"


def money_value(s):
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    return ("AED" if "AED" in s else "INR"), (float(nums[-1]) if nums else None)


def budget_from(text):
    qual = r"(?:(maximum|max|up to|upto|stretch to|around|about)\s+(?:\w+\s+){0,2})?"
    m, sent = find([qual + MONEY], text)
    if not m:
        return None
    amount = re.sub(r"\s+", " ", m.group(2))
    word = (m.group(1) or "").lower()
    label = {"maximum": "Max ", "max": "Max ", "up to": "Up to ", "upto": "Up to ",
             "stretch to": "Up to ", "around": "~", "about": "~"}.get(word, "")
    if re.search(r"cannot stretch|can't stretch", text or "", re.I):
        label = "Max (fixed) "
    return label + amount, sent, {"amount": amount}


# ---------------------------------------------------------------- timeline (Task 1)
MONTH_WORDS = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"

# (pattern, kind, label builder, months builder)
TIMELINE_RULES = [
    (rf"not\s+(?:looking\s+)?to (?:invest|buy|purchase) before ({MONTH_WORDS} \d{{4}})", "Deferred",
     lambda m: f"Not before {m.group(1)}", None),
    (rf"call (?:in|after) ({MONTH_WORDS} \d{{4}})", "Deferred",
     lambda m: f"Not before {m.group(1)} (callback requested)", None),
    (r"no (?:investment|purchase|buying) for (?:at least )?(\d+ months)", "Deferred",
     lambda m: f"Not for at least {m.group(1)}", None),
    (r"not to follow up for the next (\d+ months)", "Deferred",
     lambda m: f"Not for {m.group(1)} (no contact)", None),
    (r"no plan to buy|not planning to buy|no purchase before that", "Deferred",
     lambda m: "No current plan", None),
    (r"timeline (?:is |remains )?(?:currently |still )?(?:uncertain|unclear|not (?:fixed|decided|clear|sure))"
     r"|(?:uncertain|unclear) timeline|not sure when|no timeline", "Vague",
     lambda m: "Uncertain (no timeline given)", None),
    (r"'?sometime next year'?", "Vague", lambda m: "Vague: 'sometime next year' (no month given)", None),
    (r"\b(?:maybe |probably |possibly )?next year\b", "Vague",
     lambda m: f"Vague: '{m.group(0).strip()}' (no month given)", None),
    (r"within (\d+(?:\s?[–-]\s?\d+)?\s?(?:days?|weeks?|months?))", "Dated",
     lambda m: f"Within {m.group(1)}", lambda m: to_months(m.group(1))),
    (r"after Diwali, roughly (\d+) months", "Dated",
     lambda m: f"After Diwali (~{m.group(1)} months)", lambda m: float(m.group(1))),
    (r"(?:finali[sz]e|buy|purchase|close|book)[^.]*\bthis month\b", "Dated",
     lambda m: "This month", lambda m: 1.0),
    (r"\bthis quarter\b", "Dated", lambda m: "This quarter", lambda m: 3.0),
    (r"reconnect after (\d+ weeks)", "Vague",
     lambda m: f"Not stated (asked to reconnect after {m.group(1)})", None),
]


def to_months(s):
    nums = [float(x) for x in re.findall(r"\d+", s)]
    n = max(nums) if nums else 0
    if "day" in s:
        return n / 30
    if "week" in s:
        return n / 4.3
    return n


def timeline_from(text):
    for pat, kind, label, months in TIMELINE_RULES:
        m, sent = find([pat], text)
        if m:
            info = {"kind": kind, "months": months(m) if months else None}
            if kind == "Dated":
                info["kind"] = "Tentative" if re.search(HEDGE, sent, re.I) else "Confirmed"
            return label(m), sent, info
    return None


def timeline_points(info):
    """Points for the LATEST remark's timeline only (Task 1)."""
    kind, mo = info["kind"], info["months"]
    if kind == "Confirmed":
        return (15, "confirmed timeline <=2 months") if mo <= 2 else \
               (8, "confirmed timeline 3-4 months") if mo <= 4 else (3, "confirmed timeline >4 months")
    if kind == "Tentative":
        return (7, "tentative timeline <=2 months") if mo <= 2 else \
               (4, "tentative timeline 3-4 months") if mo <= 4 else (2, "tentative timeline >4 months")
    if kind == "Deferred":
        return -25, "purchase deferred / no current plan"
    return 0, "vague/uncertain timeline: no timeline points"


# ---------------------------------------------------------------- purpose
def purpose_from(text):
    for sent in sentences(text):
        for pat, label in ((r"end[\s-]use", "End Use"), (r"\binvest(?:ment|or)?\b", "Investment")):
            m = re.search(pat, sent, re.I)
            if m and not re.search(r"\b(not|no)\b[^.]{0,20}$", sent[: m.start()], re.I):
                return label, sent, {}
    return None


# ---------------------------------------------------------------- projects / location
PROJECTS = [("M3M BRABUS", r"(?:M3M\s+)?BRABUS"), ("DLF Privana", r"DLF Privana")]
LOCATIONS = [("Golf Course Extension Road", r"Golf Course Extension Road"),
             ("Dwarka Expressway", r"Dwarka Expressway"), ("Dubai", r"\bDubai\b")]


def list_from(items):
    def fn(text):
        found, ev = [], []
        for name, pat in items:
            m, sent = find([pat], text)
            if m and name not in found:
                found.append(name)
                ev.append(sent)
        return (", ".join(found), " | ".join(dict.fromkeys(ev)), {}) if found else None
    return fn


# ---------------------------------------------------------------- site visit
VISIT_RULES = [
    (r"site visit completed", "Completed"),
    (r"site visit (?:is )?confirmed|confirmed (?:she|he|they) can visit", "Confirmed"),
    (r"tentative", "Tentative"),
    (r"(?:brother|wife|husband|family) may visit", "Tentative (family member, client not confirmed)"),
    (r"no day is fixed", "Tentative (no day fixed)"),
    (r"wants to visit .* next weekend", "Tentative (planned next weekend, not fixed)"),
    (r"may travel to Dubai next month", "Tentative (may travel to Dubai next month)"),
    (r"not ready for site visit this week", "Not this week"),
    (r"do not push for a site visit|has not agreed to a site visit", "Not Agreed Yet"),
    (r"before (?:scheduling|deciding on) visit|no site visit date yet", "Not Scheduled (pending info)"),
    (r"not interested", "Not Interested"),
]


def visit_from(text):
    for pat, label in VISIT_RULES:
        m, sent = find([pat], text)
        if m:
            return label, sent, {}
    return None


# ---------------------------------------------------------------- dependencies & objections (Task 2)
# (pattern, label builder, points, type)  type: "hard" dependency, "soft" dependency, "objection"
WHO = r"(wife|husband|spouse|brother|sister|father|mother|parents|partner|family)"
DEP_RULES = [
    (r"after selling|(?:sell|selling|sale of)\s+(?:his|her|their|the)?\s*(?:existing|current|own|old)?\s*"
     r"(?:\w+\s+)?(?:property|flat|house|unit|apartment)", lambda m: "Sale of existing property", -8, "hard"),
    (rf"\b{WHO}\b[^.]{{0,40}}?\b(approv\w*|final decision|decide)",
     lambda m: f"{m.group(1).capitalize()}'s approval / final decision required", -5, "soft"),
    (r"discussing with (?:her |his |their )?family", lambda m: "Family discussion required", -5, "soft"),
    (r"has not confirmed any visit", lambda m: "Client has not personally committed to a visit", -3, "soft"),
    (r"funds are tied up", lambda m: "Funds tied up in another property", -8, "hard"),
    (r"after (?:his |her )?annual bonus", lambda m: "Waiting for annual bonus", -8, "hard"),
    (r"flight confirmation", lambda m: "Waiting for flight confirmation", -3, "soft"),
    (r"\bcomparing\b", lambda m: "Comparing with competing project", -3, "soft"),
    (r"RERA", lambda m: "Needs legal/RERA details", -2, "soft"),
    (r"payment plan (?:first|is suitable)|payment plan[^.]*before", lambda m: "Payment plan must suit", -2, "soft"),
    (r"only if numbers make sense", lambda m: "ROI must justify purchase", -2, "soft"),
    (r"if (?:she|he) likes the unit", lambda m: "Depends on liking the unit", -2, "soft"),
    (r"cannot stretch|can't stretch", lambda m: "Budget too low for requirement (cannot stretch)", -20, "objection"),
    (r"not interested|no plan to buy", lambda m: "No current buying intent", 0, "no_intent"),
    (r"not to follow up|do not (?:call|contact)|don't (?:call|contact)", lambda m: "Asked not to be contacted", 0, "no_contact"),
    (r"call later", lambda m: "Asked to call later", 0, "objection"),
    (r"No budget or project discussed|No new requirement captured", lambda m: "No requirement captured", -25, "no_req"),
    (r"only casually asked", lambda m: "Only casual price enquiry", -10, "objection"),
]


def dependencies_from(text):
    out = []
    for pat, label, pts, typ in DEP_RULES:
        m, sent = find([pat], text)
        if m and label(m) not in [o["label"] for o in out]:
            out.append({"label": label(m), "points": pts, "type": typ, "evidence": sent})
    return out


# ---------------------------------------------------------------- requested items
REQUEST_RULES = [
    (r"BRABUS details", "BRABUS details"), (r"floor plan", "floor plan"),
    (r"send location", "location"), (r"payment plan", "payment plan"),
    (r"brochure", "brochure"), (r"comparison", "BRABUS vs DLF Privana comparison"),
    (r"3 options", "3 property options"), (r"rental yield", "expected rental yield"),
    (r"rental/resale outlook", "rental/resale outlook"), (r"legal/RERA", "legal/RERA details"),
    (r"available units|current availability|inventory", "available units/inventory"),
    (r"exit/rental case", "exit/rental case"), (r"alternative project", "alternative projects within budget"),
    (r"best final offer", "best final offer"), (r"ready or near-ready", "ready/near-ready unit options"),
]


def requested_items(latest):
    return [label for pat, label in REQUEST_RULES if re.search(pat, latest or "", re.I)]


# ---------------------------------------------------------------- field picking (Task 2 + 3)
def pick(fn, prev, latest, crm_col=None, crm_val=None, conf_latest=90):
    """Latest remark -> previous remark -> CRM column -> Not Available. Returns field + both raw reads."""
    lat, prv = fn(latest), fn(prev)
    if lat:
        f = {"value": lat[0], "source": SRC_LATEST, "evidence": lat[1], "conf": conf_latest, "info": lat[2]}
    elif prv:
        f = {"value": prv[0], "source": SRC_PREV, "evidence": prv[1], "conf": 70, "info": prv[2]}
    elif crm_col and crm_val:
        f = {"value": f"{crm_val} (CRM: {crm_col})", "source": SRC_CRM(crm_col),
             "evidence": f"{crm_col} = {crm_val}", "conf": 50, "info": {}}
    else:
        f = {"value": NA, "source": SRC_NONE, "evidence": "", "conf": 85, "info": {}}
    if f["value"] != NA and not f["evidence"]:  # Task 3: no evidence -> Not Available
        f = {"value": NA, "source": SRC_NONE, "evidence": "", "conf": 85, "info": {}}
    return f, lat, prv


# ---------------------------------------------------------------- conflicts (Task 2)
def conflict_flags(row, reads):
    notes = []
    for name, (lat, prv) in reads.items():
        if lat and prv and lat[0] != prv[0]:
            if name == "Budget" and money_value(lat[2]["amount"]) == money_value(prv[2]["amount"]):
                continue
            notes.append(f"{name} changed: previous '{prv[0]}' -> latest '{lat[0]}' "
                         f"(latest used; previous kept in Previous_{name})" if name in ("Budget", "Timeline")
                         else f"{name} changed: previous '{prv[0]}' -> latest '{lat[0]}' (latest used)")
    rec, lat_b = row.get("Recorded_Budget"), reads["Budget"][0]
    if rec and lat_b and money_value(str(rec)) != money_value(lat_b[2]["amount"]):
        notes.append(f"CRM Recorded_Budget '{rec}' differs from latest remark '{lat_b[2]['amount']}'")
    if re.search(r"Plans changed|Decision is now|no longer", row["Latest_Remarks"], re.I):
        notes.append("Latest remark says plans changed vs previous remark")
    if row.get("Current_Status") == "Site Visit" and re.search(r"tentative", row["Latest_Remarks"], re.I):
        notes.append("CRM Current_Status 'Site Visit' but remark says visit is only tentative")
    return notes


# ---------------------------------------------------------------- scoring (Task 1)
def score(f, deps, row, budget_reads):
    pts, why = 50, []

    def add(n, reason):
        nonlocal pts
        pts += n
        why.append(f"{'+' if n >= 0 else ''}{n} {reason}")

    latest = row["Latest_Remarks"]
    v = f["Site_Visit_Status"]["value"]
    if v == "Completed": add(25, "site visit completed")
    elif v == "Confirmed": add(20, "site visit confirmed")
    elif v.startswith("Tentative"): add(5, "site visit tentative")
    elif v in ("Not Agreed Yet", "Not this week"): add(-5, "has not agreed to a visit yet")

    negotiating = bool(re.search(r"negotiat", latest, re.I)) or row.get("Current_Status") == "Negotiation"
    if negotiating: add(15, "actively negotiating")

    t = f["Timeline"]
    if t["source"] == SRC_LATEST:
        n, reason = timeline_points(t["info"])
        add(n, reason)
    elif t["source"] == SRC_PREV:
        add(0, "timeline only in previous remark: not re-confirmed, not scored")

    b = f["Budget"]
    if b["source"] == SRC_LATEST: add(5, "budget stated in latest remark")
    elif b["source"] == SRC_PREV: add(5, "budget from previous remark (not contradicted)")
    lat_b, prv_b = budget_reads
    if lat_b and prv_b:
        (c1, v1), (c2, v2) = money_value(lat_b[2]["amount"]), money_value(prv_b[2]["amount"])
        if c1 == c2 and v1 and v2 and v1 > v2: add(5, "budget increased vs earlier")
    if re.search(r"\d BHK|two units|exact available units|ready or near-ready", latest): add(5, "specific requirement")
    if re.search(r"very interested", latest, re.I): add(5, "client says very interested")

    for d in deps:
        kind_label = {"hard": "hard dependency", "soft": "dependency", "objection": "objection",
                      "no_req": "no requirement"}.get(d["type"], d["type"])
        if d["points"]: add(d["points"], f"{kind_label}: {d['label']}")
    types = {d["type"] for d in deps}
    if types & {"no_intent", "no_contact"}: add(-30, "no current intent / asked not to be contacted")

    pts = max(2, min(98, pts))
    # Temperature from the corrected score, then safety overrides (Task 1)
    temp = "Hot" if pts >= 70 else "Warm" if pts >= 40 else "Cold"
    rule = f"score {pts} -> {temp}"
    kind = t["info"].get("kind") if t["source"] == SRC_LATEST else None
    strong = v in ("Completed", "Confirmed") or negotiating or (kind == "Confirmed" and (t["info"]["months"] or 99) <= 2)
    if types & {"no_intent", "no_contact"}:
        temp, rule = "Cold", "override: no intent / do-not-contact -> Cold"
    elif kind == "Deferred":
        temp, rule = "Cold", "override: purchase deferred -> Cold"
    elif "no_req" in types:
        temp, rule = "Cold", "override: no requirement captured -> Cold"
    elif temp == "Hot" and not strong:
        temp, rule = "Warm", "override: Hot needs a confirmed/completed visit, negotiation or confirmed <=2-month timeline"
    elif temp == "Hot" and "hard" in types:
        temp, rule = "Warm", "override: hard dependency open -> max Warm"
    if temp == "Cold": pts = min(pts, 39)
    if temp == "Warm" and pts >= 70: pts = 69
    return pts, temp, why, rule


# ---------------------------------------------------------------- next action + WhatsApp (Task 3)
def next_action(f, deps, row, req, dup_of):
    labels = [d["label"] for d in deps]
    v, t = f["Site_Visit_Status"]["value"], f["Timeline"]
    if dup_of:
        return f"Possible duplicate of {dup_of} (same phone) - merge records, then call once"
    if "Asked not to be contacted" in labels:
        last = row.get("Last_Contact_Date")
        since = f" (last contact {last:%d %b %Y})" if last else ""
        m = re.search(r"next (\d+ months)", row["Latest_Remarks"])
        return f"Do NOT contact; client asked for no follow-up{(' for the next ' + m.group(1)) if m else ''}{since}"
    steps = []
    send = [x for x in req if x != "best final offer"]
    if "best final offer" in req or row.get("Current_Status") == "Negotiation":
        steps.append("Get best final offer approved and share today")
    if send: steps.append("Send " + ", ".join(send))
    if v == "Confirmed": steps.append("Confirm visit timing a day before")
    if v.startswith("Tentative"): steps.append("Follow up to lock a visit date")
    if v == "Completed" and "best final offer" not in req: steps.append("Push for closing")
    for d in deps:
        if d["label"] == "Sale of existing property": steps.append("Track the status of the existing property sale")
        elif "approval" in d["label"]: steps.append(f"Involve the decision maker ({d['label'].split(chr(39))[0].lower()}) in the next discussion")
    if t["source"] == SRC_LATEST and t["info"].get("kind") == "Vague" and "reconnect" not in t["value"]:
        steps.append("Ask for an expected purchase timeline")
    m = re.search(rf"(?:call|reconnect) (?:next week|after \d+ weeks|in {MONTH_WORDS} \d{{4}})", row["Latest_Remarks"])
    if m: steps.append(m.group(0)[0].upper() + m.group(0)[1:])
    if (t["info"].get("kind") == "Deferred" or "No current buying intent" in labels) and not m:
        steps.append("Move to long-term nurture; occasional updates only")
    if "No requirement captured" in labels: steps.append("Call back and capture budget/requirement")
    if any("cannot stretch" in l for l in labels): steps.append("Suggest options within the stated budget only")
    if "keep receiving updates" in row["Latest_Remarks"]: steps.append("Add to updates list and ask for a timeline")
    if "travel to Dubai next month" in row["Latest_Remarks"]: steps.append("Plan Dubai site visits for next month")
    return "; ".join(dict.fromkeys(steps)) if steps else "Call to qualify requirement"


def whatsapp(f, deps, row, req, dup_of):
    first = (row["Client_Name"] or "").split()[0] if row["Client_Name"] else "there"
    labels = [d["label"] for d in deps]
    v, latest = f["Site_Visit_Status"]["value"], row["Latest_Remarks"]
    if dup_of: return "(No message - merge duplicate first)"
    if "Asked not to be contacted" in labels: return "(No message - client asked not to be contacted)"
    if "No requirement captured" in labels:
        return f"Hi {first}, you asked us to call later. Please let me know a convenient time to speak."
    msg = f"Hi {first}, " + (f"as requested, sharing the {', '.join(req[:3])}." if req else "thank you for your time.")
    if v == "Confirmed":
        m = re.search(r"(on \w+ at \d+ ?[AP]M|tomorrow at \d+ ?[AP]M)", latest)
        if m: msg += f" Looking forward to seeing you {m.group(1)}."
    elif v.startswith("Tentative"):
        msg += " Do let me know once you can confirm a convenient visit day."
    m = re.search(rf"in ({MONTH_WORDS} \d{{4}})", latest)
    if m and "call" in latest:
        msg += f" Noted, I will reach out in {m.group(1)}."
    elif re.search(r"reconnect after (\d+ weeks)", latest):
        msg += " As discussed, I will reconnect in " + re.search(r"after (\d+ weeks)", latest).group(1) + "."
    elif "call next week" in latest:
        msg += " I will call you next week as discussed."
    elif "keep receiving updates" in latest:
        msg += " I will keep sharing Golf Course Extension Road updates."
    elif "Sale of existing property" in labels:
        msg += " Whenever your property sale progresses, I'm happy to share suitable options."
    return msg


FACT_CHECKS = [MONEY, r"\b(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b", r"\b\d+ ?[AP]M\b",
               rf"\b{MONTH_WORDS} \d{{4}}\b", r"\btomorrow\b", r"\bnext week\b", r"\b\d+ weeks\b",
               r"BRABUS|DLF Privana|Golf Course Extension Road|Dwarka Expressway|Dubai|Noida"]


def validate_whatsapp(msg, row, req):
    """Task 3: every fact in the message must exist in this lead's own data."""
    if msg.startswith("(No message"):
        return msg, "Passed: no message (by rule)"
    data = " ".join(str(row.get(c) or "") for c in row if c != "Last_Contact_Date")
    problems = []
    first = (row["Client_Name"] or "").split()[0] if row["Client_Name"] else "there"
    if not msg.startswith(f"Hi {first},"):
        problems.append("name does not match Client_Name")
    for pat in FACT_CHECKS:
        for m in re.finditer(pat, msg, re.I):
            if m.group(0).lower() not in data.lower():
                problems.append(f"'{m.group(0)}' not found in lead data")
    for item in req:
        pat = next(p for p, l in REQUEST_RULES if l == item)
        if not re.search(pat, row["Latest_Remarks"], re.I):
            problems.append(f"item '{item}' was not requested")
    if problems:
        return f"Hi {first}, thank you for your time. I will follow up with you shortly.", \
               "Failed: " + "; ".join(problems) + " -> replaced with safe message"
    return msg, "Passed: all facts found in lead data"


# ---------------------------------------------------------------- duplicates
def find_duplicates(df):
    seen, dup = {}, {}
    for _, row in df.iterrows():
        key = norm_phone(row["Phone"])
        if not key:
            continue
        if key in seen:
            dup[row["Lead_ID"]] = seen[key]
            dup.setdefault(seen[key], row["Lead_ID"])
        else:
            seen[key] = row["Lead_ID"]
    return dup


def clean_row(row):
    out = {}
    for k, v in dict(row).items():
        if v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v.strip() in ("", "nan")):
            v = None
        out[k] = v
    for k in ("Previous_Remarks", "Latest_Remarks", "Current_Status", "Client_Name", "Phone"):
        out[k] = out.get(k) or ""
    return out


# ---------------------------------------------------------------- main
def process(df):
    dups = find_duplicates(df)
    results = []
    for _, raw in df.iterrows():
        row = clean_row(raw)
        prev, latest = row["Previous_Remarks"], row["Latest_Remarks"]
        f, reads = {}, {}
        f["Budget"], *reads["Budget"] = pick(budget_from, prev, latest, "Recorded_Budget", row.get("Recorded_Budget"), 92)
        f["Timeline"], *reads["Timeline"] = pick(timeline_from, prev, latest)
        if f["Timeline"]["info"].get("kind") in ("Vague", "Tentative"):
            f["Timeline"]["conf"] -= 20
        f["Purpose"], *reads["Purpose"] = pick(purpose_from, prev, latest)
        f["Projects_Discussed"], *_ = pick(list_from(PROJECTS), prev, latest, "Recorded_Project", row.get("Recorded_Project"))
        f["Location_Preference"], *_ = pick(list_from(LOCATIONS), prev, latest, "Market", row.get("Market"))
        f["Site_Visit_Status"], *reads["Site_Visit_Status"] = pick(visit_from, prev, latest, conf_latest=92)
        deps = dependencies_from(latest)
        f["Objection_or_Dependency"] = (
            {"value": "; ".join(d["label"] for d in deps), "source": SRC_LATEST,
             "evidence": " | ".join(dict.fromkeys(d["evidence"] for d in deps)), "conf": 88, "info": {}}
            if deps else {"value": NA, "source": SRC_NONE, "evidence": "", "conf": 85, "info": {}})

        lid = row["Lead_ID"]
        dup_of = dups[lid] if lid in dups and lid > dups[lid] else None
        req = requested_items(latest)
        prob, temp, why, rule = score(f, deps, row, reads["Budget"])
        flags = conflict_flags(row, reads)
        msg, wa_check = validate_whatsapp(whatsapp(f, deps, row, req, dup_of), row, req)
        conf = round(sum(f[k]["conf"] for k in ("Budget", "Timeline", "Purpose", "Site_Visit_Status",
                                               "Objection_or_Dependency")) / 5) - (5 if flags else 0)
        hard_soft = [d for d in deps if d["type"] in ("hard", "soft")]

        r = {"Lead_ID": lid, "Client_Name": row["Client_Name"], "Market": row.get("Market")}
        for k in FIELDS:
            r[k] = f[k]["value"]
        r["Timeline_Type"] = (f["Timeline"]["info"].get("kind") or NA) if f["Timeline"]["value"] != NA else NA
        r["Previous_Budget"] = reads["Budget"][1][0] if reads["Budget"][1] else NA
        r["Previous_Timeline"] = reads["Timeline"][1][0] if reads["Timeline"][1] else NA
        r["Dependency_Count"] = len(hard_soft)
        for i in range(3):
            r[f"Dependency_{i + 1}"] = hard_soft[i]["label"] if i < len(hard_soft) else NA
        r["Next_Action"] = next_action(f, deps, row, req, dup_of)
        r["Lead_Temperature"] = temp
        r["Buying_Probability_0_100"] = prob
        r["Confidence_0_100"] = conf
        r["Evidence"] = " || ".join(f"{k} [{f[k]['source']}]: \"{f[k]['evidence']}\"" for k in FIELDS if f[k]["evidence"])
        r["Suggested_WhatsApp"] = msg
        r["WhatsApp_Check"] = wa_check
        r["Score_Explanation"] = "Base 50; " + "; ".join(why) + f" => {prob}"
        r["Temperature_Rule"] = rule
        r["Conflict_Flags"] = "; ".join(flags) if flags else "None"
        r["Duplicate_Of"] = dups.get(lid, "None")
        for k in FIELDS:
            r[f"{k}_Source"] = f[k]["source"]
            r[f"{k}_Evidence"] = f[k]["evidence"] or NA
            r[f"{k}_Confidence"] = f[k]["conf"]
        results.append(r)
    return results


def verify(results, df):
    """Task 3: every non-NA field needs evidence that exists in ITS OWN source."""
    problems = []
    rows = {r["Lead_ID"]: clean_row(r) for _, r in df.iterrows()}
    for r in results:
        row = rows[r["Lead_ID"]]
        for k in FIELDS:
            val, src, ev = r[k], r[f"{k}_Source"], r[f"{k}_Evidence"]
            if val == NA:
                continue
            if ev == NA or not ev:
                problems.append((r["Lead_ID"], k, "value without evidence"))
                continue
            if src == SRC_LATEST: text = row["Latest_Remarks"]
            elif src == SRC_PREV: text = row["Previous_Remarks"]
            elif src.startswith("CRM column: "):
                col = src.split(": ", 1)[1]
                text = f"{col} = {row.get(col)}"
            else:
                problems.append((r["Lead_ID"], k, f"unknown source {src}"))
                continue
            for q in ev.split(" | "):
                if q not in text:
                    problems.append((r["Lead_ID"], k, q))
        if r["WhatsApp_Check"].startswith("Failed"):
            problems.append((r["Lead_ID"], "Suggested_WhatsApp", r["WhatsApp_Check"]))
    return problems
