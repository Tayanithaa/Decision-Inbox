# Guardian agent

Purpose: inspect untrusted inputs and proposed outputs, block hostile instructions, and enforce approval policy.

Current thin slice: deterministic injection pattern checks in `tools/guardian.py`. This is not a complete prompt-injection or phishing defense.
