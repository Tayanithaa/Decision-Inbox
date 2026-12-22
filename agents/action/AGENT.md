# Action agent

Purpose: execute only actions explicitly approved by the user, through narrow MCP tools.

The local workflow can recommend a draft reply or calendar event. It does not
create an approval request or execute a write; the user must review and approve
an action through the gateway's separate approval queue. Never send or delete
email. Any future MCP write tool must independently validate a
Guardian-approved `approval_id`.
