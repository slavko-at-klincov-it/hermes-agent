# HermesAgent

Local project home for the Hermes + Discord + Codex integration on this Mac mini.

Canonical paths:
- Project: `/Users/slavkoklincov/Code/HermesAgent`
- Hermes runtime: `/Users/slavkoklincov/Code/HermesAgent/runtime/hermes`
- Codex-for-Hermes runtime: `/Users/slavkoklincov/Code/HermesAgent/runtime/codex-hermes-discord`
- Private secrets: `/Users/slavkoklincov/Code/HermesAgent/secrets`

Compatibility paths:
- `~/.hermes` should be a symlink to `runtime/hermes`
- `~/.codex-hermes-discord` should be a symlink to `runtime/codex-hermes-discord`

Secrets are intentionally gitignored. Do not print, commit, or paste files from `secrets/`, `.env`, or `auth.json`.
