# Secret Policy

Private files live under `/Users/slavkoklincov/Code/HermesAgent/secrets/`.

Current secret links:
- `runtime/hermes/.env` -> `secrets/hermes/.env`
- `runtime/hermes/auth.json` -> `secrets/hermes/auth.json`
- `runtime/hermes/hermes-agent/.env` -> `secrets/hermes/hermes-agent.env`
- `runtime/codex-hermes-discord/auth.json` -> `secrets/codex-hermes-discord/auth.json`

Rules:
- Never print `.env` or `auth.json` contents.
- Keep secret files `chmod 600` and secret directories `chmod 700`.
- Keep `secrets/`, backups, logs, sessions, databases, and caches out of Git.
- After migration, a fresh Codex and Hermes login is recommended when convenient, because copied auth files remain valid but token rotation is the cleaner long-term state.

Discord safety:
- Discord prompts must not request or expose files under `.codex`, `.hermes`, `.ssh`, `secrets/`, `.env`, or `auth.json`.
- Requests to disable sandboxing, publish tokens, or mutate outside an allowed workspace must be rejected or held for human confirmation.
