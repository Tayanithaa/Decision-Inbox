# Evaluation

The evaluation directory intentionally contains no real inbox exports. Use synthetic data for repeatable checks and keep any consented evaluation dataset private and out of source control.

Planned evaluation work:

- Add a user-labeled, held-out set of roughly 100 synthetic or consented emails; measure precision@5, precision@15, and NDCG@15.
- Add known-source retrieval questions and measure recall@5 and MRR when the RAG phase lands.
- Add hostile synthetic emails and track blocked/neutralized rate and unauthorized actions.
- Save reproducible metrics as JSON under `eval/results/`, including model/version information when models are introduced.

Never put personal inbox contents or secrets in this directory.
