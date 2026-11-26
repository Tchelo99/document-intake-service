# Questions for Cognivra

Questions the brief and the samples do not settle. Each has the working assumption we build on until Cognivra answers; when an answer arrives, it is written under the question with its date, and `docs/PRD.md`, `docs/SPEC.md` and `docs/DECISIONS.md` are updated if it changes anything.

Status legend: **Open** (no answer yet) · **Answered** (answer recorded below the question).

---

## A. Validation and output format

### Q1. Numeric dates: day first or month first?
`03/11/2026` can be 3 November or 11 March. `README.txt` and `expected.json` read it as 3 November (`2026-11-03`), and `12.11.2026` as 12 November.
- **Working assumption**: numeric dates are always **day first** (`DD/MM/YYYY`, `DD.MM.YYYY`). ISO dates and month-name dates are unambiguous. A US-style `MM/DD` invoice would be misread, which is listed as a risk.
- Follow-up: should the supplier's country, if known, decide the order in future?
- Status: Open

### Q2. HTTP status for a rejected invoice
- **Working assumption**: a rejected invoice is a **business result, not an error**: HTTP **200** with `status: "rejected"` and a list of `rejection_reasons`. HTTP errors are reserved for bad input (**422**) and for extraction that failed (**502**, stored with status `failed`).
- Status: Open

### Q3. "Line items add up to the total": with or without tax?
The brief says "the line items add up to the total"; `README.txt` says "the sum of the line item amounts plus the tax amount equals the total".
- **Working assumption**: the `README.txt` rule: `sum(line amounts) + tax_amount == total`.
- Status: Open

### Q4. Exact equality or a tolerance?
- **Working assumption**: **exact** equality after quantising to 2 decimal places. A 0.01 difference rejects. (`invoice_04` is off by 100, so the samples do not test small differences.)
- Status: Open

### Q5. Invoice with no tax line
- **Working assumption**: `tax_amount` stays `null` (never filled in by the LLM), counts as 0 in the sum rule, and a `tax_missing` warning is recorded. It is not a required field.
- Status: Open

### Q6. Line arithmetic (`quantity × unit_price ≠ amount`)
- **Working assumption**: recorded as a **warning only**; it does not reject the invoice, because the brief's rule is about the total and per-line rounding or pack prices are common.
- Status: Open

### Q7. Several failing rules on one invoice
`expected.json` gives one `rejection_reason` per rejected invoice.
- **Working assumption**: all failing rules are reported. For scoring, a rejection cause matches when the set of reason codes equals the expected set (each sample has one). A date that is written but impossible (`31/02/2026`) gives "invalid date" only, not also "missing date".
- Status: Open

### Q8. Currency symbols beyond the samples
- **Working assumption**: the map is `SAR, SR, ر.س → SAR` · `USD, $, US$ → USD` · `EUR, € → EUR` · `DZD, DA, دج → DZD`. An unknown symbol gives `currency = null` and a rejection (required field missing), with the symbol as written in the message. A bare `$` is read as USD.
- Follow-up: which other currencies matter (AED, GBP, MAD, TND...)? Should a bare `$` ever mean something other than USD?
- Status: Open

### Q9. Rounding of money with more than 2 decimals
For example a unit price of `0.085`.
- **Working assumption**: quantise to 2 places with ROUND_HALF_UP and record a `precision_lost` warning with the value as written. Quantities are kept as written.
- Status: Open

### Q10. Credit notes and negative totals
- **Working assumption**: out of scope. Discounts are line items with negative amounts (as in `invoice_05`); a document whose total is negative is processed with the same rules, with no special handling.
- Status: Open

### Q11. One invoice per text
- **Working assumption**: each submission contains exactly one invoice. Several invoices in one text are not detected and will probably be rejected by the sum rule.
- Status: Open

### Q12. Languages
The samples are English and French, with Arabic currency symbols in the map.
- **Working assumption**: English and French invoices are supported (including French month names in dates). Arabic-language invoices are not tested in this version.
- Status: Open

---

## B. Users, volume and data

### Q13. Who consumes the output, and what happens to a rejected invoice?
- **Working assumption**: both a downstream system (through the JSON API) and an accounts-payable clerk (through the UI). A rejected invoice is stored with its reasons and visible in History; there is no review workflow, and correcting means resubmitting, which creates a new record.
- Status: Open

### Q14. Expected volume and latency
- **Working assumption**: up to 1,000 invoices per day, one synchronous request each; end-to-end latency p50 ≤ 10 s and p95 ≤ 25 s; 30 s timeout per LLM call.
- Status: Open

### Q15. Duplicates
- **Working assumption**: every submission is stored (each is an audit event), with a SHA-256 of the text for later duplicate detection. A repeated supplier + invoice number is not checked (supplier matching is out of scope).
- Status: Open

### Q16. Where may real supplier invoices be processed?
- **Working assumption**: for this test, the invented samples are sent to the DeepSeek API. In a real deployment, invoices would go to a **self-hosted LLM** behind an OpenAI-compatible endpoint; the switch is configuration plus a comparison eval run. No real supplier data goes to an external LLM without Cognivra's data-processing approval.
- Status: Open

### Q17. Retention of raw invoice text
- **Working assumption**: raw text and raw LLM outputs are kept with no automatic deletion, for audit, in this version. The production retention period (and whether Langfuse traces may hold invoice text) is Cognivra's decision.
- Status: Open

### Q18. Input size limit
- **Working assumption**: up to 20,000 characters of UTF-8 text per invoice; larger or empty input returns 422.
- Status: Open

---

## C. Evaluation and review

### Q19. Scoring details
- **Working assumption**: `line_items` is correct only when the count, the order and every sub-field match; numbers compare at 2 decimal places (quantities included); strings compare after trimming and collapsing whitespace, case kept; an extraction failure counts as a miss on every field.
- Status: Open

### Q20. Is a held-out test set available?
Ten samples cannot show production accuracy, and a prompt tuned on them can overfit.
- **Working assumption**: we report results on the 10 samples only, review every miss, and keep the prompt free of sample content. A larger held-out set is the first item for the next iteration.
- Status: Open

### Q21. Review call setup
- **Working assumption**: the live change is made in our own environment (screen share), on the repository as delivered, using the same coding agent, with `make check` and the eval run to show it works.
- Status: Open
