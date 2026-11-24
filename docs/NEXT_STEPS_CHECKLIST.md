# Checklist before 30 Nov 2026, 5:00 PM

- [ ] Send `KSCST_QUERY_EMAIL.md` (two declaration questions). Do not sign the declaration before a written answer.
- [ ] Tell the guide how the code was developed.
- [ ] Load the latest bundle, restart the backend, run a multi-paper query.
- [ ] Label claims: collect, label in Excel, score (see backend/evaluation/README.md).
      Commands (PowerShell, venv active, backend folder):
        python evaluation\evaluate.py collect --queries evaluation\queries.txt --out evaluation\labels.csv
        python evaluation\evaluate.py score --labels evaluation\labels.csv --missed evaluation\missed.csv
- [ ] Try evaluation\queries_claude.txt (untested) and note results in TEST_RESULTS.md.
- [ ] Fill TEST_RESULTS.md rows 3-5.
- [ ] Faculty feedback form signed by the reviewer.
- [ ] Proposal written by the team; guide, SPP coordinator, HoD, Principal signatures and seals.
- [ ] Fee Rs 1,180 in one transaction; receipt scanned; Google Form with 3 PDFs.
- [ ] Regenerate the exposed Gemini key; never commit .env.
