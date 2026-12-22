# Decision agent

Purpose: produce a decision card grounded in the email and retrieved evidence.

Every factual claim must cite a source. If evidence is missing, say so rather than inventing facts.

The on-demand local workflow uses Ollama to produce a recommendation, options,
confidence, and suggested action. Citations are selected from exact source
passages by index and resolved server-side. The result is a recommendation,
not an executable action.
