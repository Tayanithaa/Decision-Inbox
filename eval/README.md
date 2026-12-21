# Evaluation

This phase includes a small synthetic inbox at `demo_emails.json` for repeatable UI and API checks. It is not a labeled quality benchmark and must not be used to claim the specification's ranking target.

Planned evaluation work:

- Add a user-labeled, held-out set of roughly 100 synthetic or consented emails; measure precision@5, precision@15, and NDCG@15.
- Add known-source retrieval questions and measure recall@5 and MRR when the RAG phase lands.
- Add hostile synthetic emails and track blocked/neutralized rate and unauthorized actions.
- Save reproducible metrics as JSON under `eval/results/`, including model/version information when models are introduced.

Never put personal inbox contents or secrets in this directory.
