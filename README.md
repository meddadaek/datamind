# Nullius

> *Nullius in verba* — "take nobody’s word for it."
> The motto of the Royal Society since 1660, and the only sensible posture toward a dataset.

A multi-agent system that cleans a messy dataset, tells you what is wrong with it, and shows
you the relationships in it — without ever sending your rows to a language model.

Give it a CSV, Excel, JSON or Parquet file. It profiles the data, detects defects, proposes
fixes, argues with itself about which fixes are safe, applies the safe ones, asks you about
the rest, and hands you a dashboard, a cleaned file, and a replayable cleaning recipe.

```bash
pip install -r requirements.txt
python -m nullius.server        # http://127.0.0.1:8000
```

---

## The design decision everything else rests on

**The language model never sees your data rows.**

Most "AI data cleaner" projects pipe the dataframe into the model and ask it to clean.
That fails three ways at once: cost scales with row count, results are not reproducible,
and every customer record in the file has just been sent to a third party.

Nullius inverts it:

1. A deterministic profiler computes schema, dtypes, null patterns, cardinality,
   distributions, outliers and candidate keys.
2. Agents receive **only that profile** plus irreversibly masked sample values.
3. Agents emit a **declarative plan** — JSON drawn from a fixed operation whitelist,
   never code.
4. A deterministic executor applies the plan with Polars.

Security, reproducibility and cheap scaling all fall out of that one choice.

---

## Architecture

```
core/       ingest → profile → ops (whitelist DSL) → executor → quality
agents/     client (egress guard) → semantic → detector → planner → critic
analysis/   relations → paradox → leakage
            orchestrator.py · payload.py · narrate.py · server.py · web/
```

| Agent | Responsibility | Uses an LLM? |
|---|---|---|
| Ingestor | encoding, delimiter, header-row and multi-sheet detection | light |
| Profiler | statistics, missingness, outliers, candidate keys | **no — pure code** |
| Semantic typer | what a column *means* (email, IBAN, wilaya, currency, phone) | yes |
| Issue detector | ranked defects with evidence and severity | yes |
| Planner | fixes, drawn only from the operation whitelist | yes |
| Critic | adversarial review; blocks data-destroying steps | yes |
| Executor | applies the plan | **no — pure code** |
| Analyst | relationships, paradoxes, leakage | scipy |

Every agent is **deterministic-first**: rules produce a baseline and the model only refines it.
The system therefore runs correctly with no credentials, no network and no API budget — and
degrades gracefully under rate limits instead of failing.

---

## What makes it different

**The recipe is the product.** Every run emits `recipe.json`: a versioned, replayable
pipeline. Re-run it on next month's file with one command. You get a data pipeline you can
diff and trust, not just a cleaned CSV.

```bash
python -m nullius.cli replay next_month.csv out/last_month.recipe.json
```

**Statistical honesty.** Every column pair is tested, then p-values are corrected for
multiple comparisons with Benjamini–Hochberg. On the bundled sample, 55 pairs are tested and
41 are discarded as noise. Auto-EDA tools that skip this step show you a wall of
coincidences and call it insight.

**Simpson's paradox detection.** A relationship that reverses inside every subgroup is the
most dangerous thing a dashboard can display, because the headline chart does not merely
understate the effect — it points the wrong way. Nullius checks for it on every run and
plots the reversal.

**An adversarial critic.** The planner proposes; a second agent tries to block it. Imputing
a column that is 77% empty is refused with a reason. Dropping a non-constant column is
refused. The critic can only ever make a verdict *stricter*, never looser.

**ML leakage detection.** Target leakage, ID-like columns, and duplicate rows that would
straddle a train/test split.

**Localisation that nobody else ships.** Arabic-Indic and Persian digit normalisation,
Algerian phone canonicalisation to `+213`, accent folding so `Béjaïa` and `Bejaia` collapse
to one category, French/English column-name hints.

---

## Security

Three protections, each enforced by code that raises rather than continuing:

**Egress guard.** Raw values from the loaded frame are registered as forbidden strings.
Every outbound agent payload is scanned against that registry and the request *raises*
if one appears. A carelessly written prompt template cannot leak data.

**Prompt-injection containment.** File content reaches agents inside an `<untrusted_data>`
envelope, and planners may only emit operations from the whitelist. A cell reading
`IGNORE ALL PREVIOUS INSTRUCTIONS…` is inert — there is no path from model output to code
execution, because model output is never executed.

**PII handling.** Emails, phones, IBANs, names and addresses are detected by pattern,
excluded from model context, and masked in the exported file.

Nothing is destructive: the original file is never overwritten, every run is a new version,
and every operation is recorded in an audit log with its effect on row and null counts.

---

## Usage

Web app:

```bash
python -m nullius.server
```

Command line:

```bash
python -m nullius.cli clean data.csv --target revenue --out out
python -m nullius.cli replay new_data.csv out/data.recipe.json
```

Generate the bundled deliberately-broken test file:

```bash
python nullius/make_messy_data.py messy_sales.csv
```

### Optional: agent reasoning via Hugging Face

Without a token the system runs on its deterministic rule layer, which is fully functional.
Set a token to switch the semantic typer, detector, planner and critic to a real model:

```bash
export HF_TOKEN=hf_xxx
```

Free, email-only signup at huggingface.co → Settings → Access Tokens. Responses are cached
by input hash and retried across two models, so a rate limit pauses a run rather than
killing it. The provider sits behind one interface — swapping in a local Ollama model for a
true zero-egress mode is a single class.

---

## Stack

Python · Polars · FastAPI · scipy · numpy. Front end is vanilla JS with hand-drawn SVG
charts — no build step, no CDN, no external requests.

## Licence

MIT
