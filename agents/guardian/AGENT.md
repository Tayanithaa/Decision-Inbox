# Guardian agent

Purpose: inspect untrusted inputs and proposed outputs, block hostile instructions, and enforce approval policy.

Current implementation: deterministic injection pattern checks in
`tools/guardian.py`, run before model calls and against generated decision text.
Unsafe same-thread context passages are excluded. This is not a complete
prompt-injection or phishing defense.
