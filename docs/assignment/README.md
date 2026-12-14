# Assignment archive

This project started as a 2-day take-home assignment: "Build a Shared Expenses App" for four flatmates and a messy spreadsheet export. This folder keeps that material for reference.

| File | What it is |
|---|---|
| [assignment-brief.pdf](assignment-brief.pdf) | The original brief: requirements, the flatmates' requests, and the deliverables |
| [AI_USAGE.md](AI_USAGE.md) | AI usage log submitted with the assignment |

The documents as originally submitted (`README.md`, `SCOPE.md`, `DECISIONS.md`) are in git history at commit `6540831`:

```bash
git show 6540831:SCOPE.md
```

## How the brief maps onto the product

The brief's requirements are still the core of the MVP:

| Brief | Where it lives now |
|---|---|
| Login; groups whose membership changes over time | [SCOPE.md §5.1](../../SCOPE.md#51-in-scope), decisions D2 and D16 |
| Every split type in the CSV | SCOPE.md §5.1; rounding is D7 |
| Group balances and per-person summaries; settlements | SCOPE.md §5.1, decisions D3 and D9 |
| Import `expenses_export.csv` exactly as provided; detect, show and handle every problem | [docs/import-anomalies.md](../import-anomalies.md), decisions D10–D12 |
| Aisha: "one number per person" | D3, D9 |
| Rohan: "no magic numbers" | D3, [data-model.md §4](../data-model.md#4-balance-calculation-reference) |
| Priya: "a dollar isn't a rupee" | D8 |
| Sam: "March electricity shouldn't affect me" | D2, anomaly #19 |
| Meera: "approve anything deleted or changed" | D10, D11, D14 |
