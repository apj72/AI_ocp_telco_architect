# Telco Architect project context

The embedded Architect offers Codex CLI (default) and Claude Code through
`tps/architect/`. Codex uses JSON exec/resume with application topic/audit
callbacks; Claude uses a PTY and generated lifecycle hooks. The older OpenAI
Responses API adapter remains as a legacy option. Run `./scripts/test.sh -q`
for tests. See README.md for current setup; DESIGN.md records the older API
migration and is historical.
