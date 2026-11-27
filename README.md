# WCR Lead Intelligence – AI Internship Practical

> **v2 update (Final Practical Assessment):** timeline scoring, conflict/dependency handling and evidence validation were corrected. See `CHANGES.md` for the current scoring rules (they replace the v1 points listed below), run `python -m pytest -v` for the 22 automated tests, and `python demo_before_after.py` for before/after output.


Small Streamlit tool that reads the `Lead_Data` sheet and turns messy sales remarks into structured, explainable sales intelligence.

## Run
```
pip install -r requirements.txt
streamlit run app.py          # app: Priority View, Full Output, Lead Detail, Duplicates & Conflicts, CSV/XLSX download
python run_batch.py           # no-UI: writes WCR_Processed_Results.xlsx / .csv
```

## Extra features
- **Test a New Remark tab:** type any new remark and the same rules extract the fields, score it and run the evidence check live. This shows the logic is not hard-coded to the 24 sample leads (e.g. "Maybe next year" → vague timeline, "Do not call" → do-not-contact).
- **WhatsApp link per lead:** a `wa.me` link with the suggested message pre-filled. It only opens the chat so the salesperson can review before sending; nothing is sent automatically. Leads that asked not to be contacted, and duplicates, get no link.

## Files
- `lead_engine.py` – all extraction, scoring, next action, WhatsApp, duplicates, conflicts, evidence check
- `app.py` – Streamlit UI (filters by Hot/Warm/Cold and Market, download buttons)
- `app_loader.py` – reads the workbook
- `WCR_Processed_Results.xlsx/.csv` – processed output for all 24 leads (sheets: All_Leads_Results, Priority_List, Duplicates_Conflicts, Scoring_Rules)
- `export.py` – builds the result workbook
- `SUBMISSION_NOTE.md` – answers to the evaluation questions

## How it works
1. **Read latest remark first, previous remark as fallback.** Each field (budget, timeline, purpose, project, location, site visit, objections) is found with pattern rules applied sentence by sentence.
2. **Evidence:** every value keeps the exact sentence it came from.
3. **Not Available:** if no rule matches, the field is `Not Available`. Values that come only from a recorded column (e.g. Recorded_Project) are labelled "(field only)" with lower confidence, so they are never passed off as something the client said.
4. **Negation handling:** "NOT looking to invest" is not counted as Investment purpose.
5. **Vague phrases stay vague:** "sometime next year" → `Vague: 'sometime next year' (no month given)`, never a fake date.
6. **Conflicts are kept, not lost:** latest budget is used, but `Conflicts_Flagged` records e.g. "Budget changed: earlier ₹4 Cr -> latest ₹6.5 Cr", recorded budget vs remarks mismatch, "Plans changed", and Status "Site Visit" while the visit is only tentative (L023).
7. **Duplicates (bonus):** phones normalised to last 10 digits → L005 Sameer Khan and L021 Samir Khan share the same number.
8. **Self-check `verify()`:** after processing, every quoted evidence string is checked to exist in the original row. If not, the app shows an error. Current result: 0 problems.

## Buying Probability (explainable, additive)
Start at 50, then:
| Signal | Points |
|---|---|
| Site visit completed / confirmed / tentative / not agreed | +25 / +20 / +5 / −5 |
| Actively negotiating | +15 |
| Buying within 1–2 months / ~3–4 months | +15 / +5 |
| Long delay (not before 2027, 12 months, no plan) / vague timeline | −25 / −10 |
| Budget stated in remarks / budget increased | +5 / +5 |
| Specific requirement (BHK, units, ready unit) / "very interested" | +5 / +5 |
| Budget can't fit requirement | −20 |
| Not interested / do-not-contact | −30 |
| No requirement captured | −25 |
| Each open dependency (family, payment plan, sale of property…) | −3 (max −12) |

Clamped 2–98. **Hot ≥ 70, Warm 40–69, Cold < 40.** Each lead's `Score_Explanation` shows the exact arithmetic, e.g. L016: `Base 50; +25 site visit completed; +15 actively negotiating; +5 budget stated => 95`.

**Confidence** is separate from probability: average of field confidences (latest remark 88–92, previous remark 60–72, recorded field only 50, Not Available 85 because we are sure it is missing), minus 5 if conflicts exist.

## Where an LLM would fit
Rules are used because the data is small and every output must be traceable. With an API (Claude/GPT/Ollama) I would:
- ask the LLM to return JSON per field with `value` + `evidence_quote`, temperature 0, with instructions to answer "Not Available" when not stated;
- keep `verify()` – reject any value whose evidence quote isn't literally in the remarks, and fall back to rules;
- keep the scoring rule-based on top of the extracted fields, so the score stays explainable.

## Scaling to 25,000+ leads
- Rules run in milliseconds per lead; batch via pandas / chunks.
- LLM calls: batch API, cache by hash of remarks so unchanged leads are not re-processed, only process leads with new remarks daily.
- Store results in a DB (Postgres) with an index on phone/email for duplicate detection; fuzzy name matching for near-duplicates.
- Sample-audit ~1% of outputs each week and add rules/tests for any wrong extraction.

## Tested
All 24 leads reviewed manually against remarks (e.g. L003 Dec 2027 → Cold; L004 brother's visit → Tentative, not confirmed; L013 vague timeline kept vague; L023 tentative visit flagged against status; L008 do-not-contact → no WhatsApp).
