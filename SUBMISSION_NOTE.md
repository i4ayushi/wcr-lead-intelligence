# WCR Lead Intelligence – Submission Note

> **v2 update (Final Practical Assessment):** timeline scoring, conflict/dependency handling and evidence validation were corrected. See `CHANGES.md` for the current scoring rules (they replace the v1 points listed below), run `python -m pytest -v` for the 22 automated tests, and `python demo_before_after.py` for before/after output.

Ayushi Thakur

All 24 leads in `Lead_Data` were processed by the application from the original workbook, which is only read and never modified. Results are in `WCR_Processed_Results.xlsx`, which has four sheets: All_Leads_Results, Priority_List, Duplicates_Conflicts and Scoring_Rules. The same data is also in `WCR_Processed_Results.csv`.

**1. How does the system calculate Buying Probability?**
It uses an additive, rule-based score. Every lead starts at 50, and points are added or subtracted for signals found in the remarks:
- Visit completed +25, visit confirmed +20, visit tentative +5, visit not agreed −5
- Negotiating +15
- Buying within 1–2 months +15, timeline of 3–4 months +5, long delay or no plan −25, vague timeline −10
- Budget stated +5, budget increased +5, specific requirement +5, "very interested" +5
- Budget cannot fit the requirement −20, not interested or do-not-contact −30, no requirement captured −25, casual enquiry −10
- Each open dependency −3 (up to 4)

The result is clamped to 2–98. Each lead has a `Score_Explanation` column with the exact arithmetic, for example L016: `Base 50; +25 site visit completed; +15 actively negotiating; +5 budget stated in remarks => 95`. The full rule table is in the Scoring_Rules sheet. The score is a transparent estimate, not a statistical prediction.

**2. How does it decide Hot / Warm / Cold?**
From the score: Hot is 70 or more, Warm is 40–69 and Cold is below 40. This lines up with the Definitions sheet. Hot leads have a confirmed or completed visit, negotiation, or a near-term purchase. Warm leads have real interest with a dependency or delay. Cold leads have a long delay, no intent, no requirement, or asked not to be contacted.

**3. How does it handle conflicting old and new remarks?**
The latest remark is read first, and the previous remark is used only when the latest says nothing about that field. The latest clear statement wins, but the conflict is kept in `Conflicts_Flagged`. Examples:
- L002: "Budget changed: earlier ₹4 Cr -> latest ₹6.5 Cr"
- L014: Recorded_Budget "₹5 Cr equivalent" differs from "AED 2M" in the remarks, and plans changed to Dubai only
- L023: Status says "Site Visit" but the visit is only tentative

**4. How does it handle unclear or vague remarks?**
Vague statements are kept vague and marked with lower confidence. "Sometime next year" stays `Vague: 'sometime next year' (no month given)` and is never turned into a date (L013). A visit that "may" happen, or one with "no day fixed", is Tentative, not Confirmed (L004, L018, L024). A family member's possible visit is not treated as the client confirming (L004).

**5. How does it prevent incorrect or invented information?**
- Every value comes from a rule match in the remarks. If nothing matches, the field is `Not Available`.
- Each result stores the exact source sentence as `Evidence`.
- Values taken only from a recorded column, not from the remarks, are labelled "(… field only)" and get lower confidence.
- Negations are handled, so "NOT looking to invest" is not read as Investment purpose.
- A `verify()` step checks that every evidence quote exists word for word in the original row. The app shows a red error if any quote is missing. Current result: 0 problems.
- WhatsApp messages use only facts from the row. Leads that asked not to be contacted, and duplicates, get no message.

**6. Why a deterministic approach instead of an LLM?**
- Every output can be traced and explained, which the brief asks for.
- The same input always gives the same output.
- There is no risk of a model inventing facts, and no API key to secure.
- It runs instantly, offline and at no cost, and 24 leads is a small, well-defined set.

The limitation is that rules only catch phrasing they know. I tested this with new remarks in the app's "Test a New Remark" tab and added rules for gaps I found, such as "maybe next year" and "do not call".

**7. If we added an LLM later, where would it go?**
In the extraction step only. The LLM would return JSON per field with `value` and an exact `evidence_quote`, at temperature 0, with "Not Available" allowed. The existing `verify()` would reject any value whose quote is not literally in the remarks, and the rules would be used as a fallback. Scoring and Hot/Warm/Cold would stay rule-based on top of the extracted fields, so scores remain explainable. The LLM could also polish the WhatsApp wording, still restricted to the extracted facts.

**8. How would this scale to 25,000 leads?**
- The rules run in milliseconds per lead, so 25,000 leads take seconds in pandas batches.
- Process incrementally: only re-run leads whose remarks changed, using a hash of the remarks.
- Store leads and results in a database such as Postgres, indexed on a normalised phone number and email for duplicate detection, with fuzzy name matching.
- If an LLM is added: use a batch API with concurrency limits, cache by remark hash, and use a cheaper model first, escalating only low-confidence cases.
- Run as a scheduled job, with the Streamlit or dashboard layer reading from the database and filtering by market, temperature and owner.
- Quality control: audit a ~1% random sample each week, track fields where evidence failed or confidence was low, and turn every confirmed mistake into a new rule or test case.

**Testing done:** I checked all 24 outputs manually against the remarks. Bugs found and fixed: "at least 12 months" was matched as "2 months"; empty cells showed "nan"; "maybe next year" and "do not call" were not detected. The tricky cases L003, L004, L008, L010, L013, L014, L021 and L023 are verified correct.
