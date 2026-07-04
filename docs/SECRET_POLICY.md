# Secret Policy

Private files live under `/Users/slavkoklincov/Code/HermesAgent/secrets/`.
Solo-Operator Markdown artifacts live in
`/Users/slavkoklincov/Code/HermesOperatorWorkbench`; that workbench must not
contain auth files, `.env`, tokens, private keys, copied secret values, or raw
customer exports.

Current secret links:
- `runtime/hermes/.env` -> `secrets/hermes/.env`
- `runtime/hermes/auth.json` -> `secrets/hermes/auth.json`
- `runtime/hermes/hermes-agent/.env` -> `secrets/hermes/hermes-agent.env`
- `runtime/codex-hermes-discord/auth.json` -> `secrets/codex-hermes-discord/auth.json`
- Optional Discord agent-member bot tokens belong in a dedicated operator file
  such as `secrets/hermes/discord-agent-members.env`; never put token values in
  `config/hermes-discord-agent-members.json`.

Rules:
- Never print `.env` or `auth.json` contents.
- Keep secret files `chmod 600` and secret directories `chmod 700`.
- Keep `secrets/`, backups, logs, sessions, databases, and caches out of Git.
- After migration, a fresh Codex and Hermes login is recommended when convenient, because copied auth files remain valid but token rotation is the cleaner long-term state.
- Do not copy Codex `auth.json` between profiles. The Discord worker must be logged in directly with `CODEX_HOME=/Users/slavkoklincov/Code/HermesAgent/runtime/codex-hermes-discord`.
- Treat the dedicated Codex worker `CODEX_HOME` as owned by the Bridge service; do not run parallel manual `codex exec` commands against it while Discord worker tasks are active.
- `$CODEX_HOME/.hermes-codex-worker.lock` is a non-secret coordination file for the Bridge and preflight auth probe; it may be inspected as metadata but must not be confused with `auth.json`.

Discord safety:
- Discord prompts must not request or expose files under `.codex`, `.hermes`, `.ssh`, `secrets/`, `.env`, or `auth.json`.
- Requests to disable sandboxing, publish tokens, or mutate outside an allowed workspace must be rejected or held for human confirmation.
- Solo-Operator OS V1 uses one real Hermes Gateway Discord bot. Specialist
  routing is internal profile/alias metadata. Separate visible member bots,
  their 15 tokens, `sidecar-readiness`, and the disabled
  `launchd/ai.hermes.discord-agent-members.plist` are legacy diagnostics only
  and must not be required for V1 PASS.
- Visible Discord agent members require one real Discord bot token per visible
  member only when the legacy visible-member diagnostic is explicitly run. Those
  tokens must be unique, operator-provisioned, secret-file backed, and never
  copied into Codex profiles or committed config.
- Do not reuse the main Hermes/Gateway Discord token env (`DISCORD_BOT_TOKEN`,
  `DISCORD_TOKEN`, `HERMES_DISCORD_TOKEN`, or `HERMES_DISCORD_BOT_TOKEN`) for
  visible agent members. Each member bot must have its own
  `HERMES_DISCORD_AGENT_*_TOKEN`.
- Generated agent profile `.env` files under `runtime/hermes/profiles/*/.env`
  are per-profile placeholders and must not become the storage location for
  Discord member bot tokens. Keep those tokens in the dedicated operator env
  file referenced by the runbook.
- The Discord agent-member env file must be a regular private file, not a
  symlink to another env/auth file. LaunchAgent plists must reference the file
  path only and must never contain token values in `EnvironmentVariables` or
  `ProgramArguments`.
- Client-ID import files are allowed to contain Discord application IDs only.
  They must not contain token-like values; `apply-client-ids` rejects such
  files before writing the manifest.
- `route-preflight` is a no-secret gate. It reads the visible-agent manifest and
  Hermes profile contracts, but must not read auth files, env files, or bot
  token values, including token values already present in the process
  environment.
- `launchd-preflight` is also a no-secret legacy metadata gate. It may inspect the
  dedicated env file path, existence, type, and mode, but must not read token
  values. A PASS only proves archived sidecar service structure, not V1
  readiness.
- `sidecar-readiness` is the explicit opt-in legacy live gate for visible Discord
  agent members. It may read only the dedicated agent-member env file passed via
  `--env-file`, requires the same path as the LaunchAgent `--expected-env-file`,
  validates real client IDs, authenticates each bot with Discord, checks guild
  membership, and must never print token values. It must not be treated as a V1
  acceptance blocker.
- `dispatch-plan` is also a no-secret gate. It rejects `--env-file` without
  reading it, refuses secret-like Discord message content, prints only redacted
  message/prompt previews, ignores process token values, and must never execute
  the planned Hermes command while `runtime_dispatch_enabled` is false.
- `fallback-preflight` and `fallback-plan` are no-secret gates for the
  single-Gateway-bot Discord-native fallback. They require no visible-agent
  `client_id` values, reject `--env-file` without reading it, ignore process
  token values, block common secret assignments and protected paths such as
  `.ssh`, and must never present fallback aliases as real right-sidebar Discord
  members. `fallback-plan` also requires the main Gateway bot user ID before it
  can pass.
- The live `codex_orchestrator.discord_agent_fallback` path uses the same
  no-secret posture: it reads only the no-secret agent manifest and profile
  metadata, ignores bot-authored fallback messages, blocks secret assignments,
  private-key blocks, and protected auth/env paths before prompt construction,
  and reports `right_sidebar_member=false` in specialist metadata. The legacy
  `qwen_codex_router` import path is compatibility-only and must not be enabled
  in the Discord critical path.
- Use `secrets/hermes/discord-agent-members.env.template` only as a no-secret
  local starting point. Do not overwrite `secrets/hermes/.env`,
  `secrets/hermes/auth.json`, or Codex auth files with agent-member templates;
  the helper rejects those protected target paths.
- `operator_marketing_team_readiness.py` is the no-secret claim-boundary audit.
  It may read Workbench Markdown, no-secret manifests, profiles, runtime
  config, and no-secret connector readiness metadata, but must not read env/auth
  files, token values, raw customer exports, start Discord clients, call Codex,
authenticate connectors, perform HTTP checks, or attempt live mutations. If a
selected local target such as `local-agentic-loop` returns `status=PASS`, its
JSON and CLI output must still expose a safe claim limited to local human
review and `claim_boundary.complete_agentic_marketing_team=BLOCKED`, with
`local_draft_loop_complete=true`, `agentic_ai_method_proven=false`, and
`hermes_agents_executed=false`.
- `operator_marketing_agentic_cycle.py` is a deterministic local draft-review
  loop. It may coordinate Mission Control, Workday draft packs, feedback
  iteration, approval pack, status review, and an `ops-report`, but must not
  read env/auth files, token values, raw customer exports, start Discord
  clients, call Codex, authenticate connectors, perform HTTP checks, publish,
  schedule, send, export, mutate CRM/CMS/analytics/ads/customer systems, install
  models, or expose services. Even when it returns `status=PASS`, JSON, CLI,
  and report output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`,
  `agentic_ai_method_proven=false`, `hermes_agents_executed=false`, and
  `agentic_loop_complete=false`.
- `operator_marketing_approval_pack.py` creates draft human-review packets only.
  It must not convert an operator note into live approval, publish, schedule,
  send, export, connector auth, budget, CRM, support, or customer-system
  mutation. Even when it returns `status=PASS`, JSON, CLI, and written
  Markdown must expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`
  and keep `explicit_operator_approval` blocked.
- `operator_marketing_team_loop_smoke.py` is an offline Discord-fallback smoke
  for the local marketing loop. It may copy the Workbench and simulate only the
  Codex CLI delegate boundary while exercising real router decisions, workdir
  selection, artifact registry, Workbench validation, and causal campaign ->
  iteration -> approval links. It must not read env/auth files, token values, or
  raw customer exports, start Discord clients, call Codex, authenticate
  connectors, perform network calls, publish, schedule, send, export, mutate
  external systems, install models, or expose services. Even when it returns
  `status=PASS`, JSON and CLI output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_solo_operator_workday_smoke.py` is an offline Discord-fallback
  smoke for the panic/help Workday path, not a complete live-team proof. It may
  copy the Workbench and simulate only the Codex CLI delegate boundary while
  exercising real routing, artifact registry, Workbench validation, and changed
  source-backed draft artifacts plus an `ops-report`. It must not read env/auth
  files or tokens, start Discord clients, call Codex, authenticate connectors,
  publish, schedule, send, export, mutate external/customer systems, install
  models, or expose services. Even when it returns `status=PASS`, JSON and CLI
  output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_daily_brief_smoke.py` is an offline Discord-fallback
  smoke for the Tagesplan/Content-Queue path, not a complete live-team proof. It
  may copy the Workbench, seed one synthetic source-backed research note, and
  simulate only the Codex CLI delegate boundary while exercising real routing,
  artifact registry, Workbench validation, and changed `ops-report`
  registration. It must not read env/auth files or tokens, start Discord
  clients, call Codex, authenticate connectors, publish, schedule, send, export,
  mutate external/customer systems, install models, or expose services. Even
  when it returns `status=PASS`, JSON and CLI output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_connector_readiness.py` is a no-secret target bridge for
  connector and performance-feedback readiness. It may read only JSON connector
  contracts and redacted aggregate metric snapshots, must reject protected paths
  such as `.env`, `auth.json`, `secrets/`, token files, and raw customer exports,
  and must keep publish, schedule, send, export, connector auth, ad budget, CRM,
  support reply, and customer-data mutation flags blocked unless a separate
  explicitly approved live preflight exists. Its default CLI may auto-discover
  only the canonical no-secret JSON files under
  `runtime/state/hermes-marketing-connectors/`; it must not auto-read env,
  `auth.json`, token, secret, or raw customer paths. Template creation must be
  idempotent for existing canonical no-secret JSON; safe connector metadata and
  redacted performance snapshots are preserved and evaluated by the normal
  schema/redaction gates instead of being overwritten or treated as write
  failures.
- `operator_marketing_connector_live_preflight.py` is that separate live
  preflight bridge. By default it writes/validates only no-secret JSON and
  returns `BLOCKED`; it may read `secrets/hermes/marketing-connectors.env` and
  perform HTTP only with explicit `--enable-live`. The env path must be the
  dedicated real file; final symlinks and operator-controlled symlinked parent
  components must be `REVISE` before token values are read or HTTP is attempted.
  Trusted platform root aliases such as Darwin `/var -> /private/var` do not
  count as connector env symlinks. It allows only read-only `GET`/`HEAD` checks
  with numeric 2xx expected statuses, follows no
  redirects, revises on redirect responses or off-target final URLs, prints no
  token values or response bodies, and has no publish, schedule, send, export,
  ad, CRM, support, or customer-data mutation path. The no-secret template
  command must accept an existing safe canonical plan without overwrite and
  validate that same plan in the same run. Even when `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_connector_pilot_drill.py` is a synthetic connector
  rehearsal. It creates a temporary private dummy env file and localhost-only
  read endpoints, may read only that synthetic env file during the enabled
  localhost preflight, must not read real env/auth files, must not call external
  HTTP targets, must not attempt live mutation, and must fail if dummy token
  values appear in output. Even when `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_team_status.py` is a local Workbench dashboard, not a
  complete live-team acceptance gate. It may read only safe Workbench Markdown
  and must not read env/auth files, token values, raw customer exports, start
  Discord clients, call Codex, authenticate connectors, perform HTTP checks, or
  attempt live mutations. Even when dashboard `status=PASS`, its JSON, report,
  and CLI output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED` with a safe claim
  limited to local draft scaffold/status evidence.
- `operator_marketing_team_smoke.py` is a one-shot offline campaign-scaffold
  smoke, not a complete live-team proof. It may read only the selected Workbench
  copy and temporary artifact registry, must not read env/auth files or tokens,
  start Discord clients, call Codex, authenticate connectors, or attempt live
  mutation, and must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED` even when
  `status=PASS`.
- `operator_marketing_feedback_loop_smoke.py` is a local redacted-feedback
  smoke, not a connector-auth or live-team proof. It may read only the selected
  Workbench copy and temporary no-secret/redacted JSON artifacts, must not read
  env/auth files or raw customer exports, must not call connector HTTP targets,
  and must expose `claim_boundary.complete_agentic_marketing_team=BLOCKED` even
  when `status=PASS`.
- `operator_marketing_live_acceptance_pack.py` is a no-secret acceptance matrix
  for the complete marketing-team claim. It may read only Workbench Markdown,
  no-secret manifests, no-secret connector/readiness JSON, and LaunchAgent
  metadata; it must evaluate `visible_route_preflight` from no-secret
  manifest/profile metadata and must not infer it from client IDs, token/live
  evidence, or saved target bundles. It must not read env/auth files, token
  values, raw customer exports, start Discord clients, call Codex, authenticate
  connectors, perform HTTP checks, or attempt live mutations. Its non-PASS
  `next_actions` must point to the no-secret activation runner for the current
  phase, not to direct target-live subcommands or later phase commands. If
  report writing or validation changes the final status to `REVISE`, it must
  recompute both `next_actions` and `data.complete_agentic_marketing_team`
  from the final status so a stale PASS claim is not exposed, and re-render any
  written Acceptance-Pack `ops-report` from the final payload so the Markdown
  cannot preserve stale PASS status, payload errors, or follow-ups.
- `operator_marketing_live_activation_runbook.py` is a no-secret activation
  sequence builder for the complete marketing-team claim. It may aggregate the
  existing readiness, visible-agent, connector, live-preflight, and acceptance
  metadata and write a Workbench `marketing-team-workflow`; it must not read
  env/auth files, token values, raw customer exports, start Discord clients,
  call Codex, authenticate connectors, perform HTTP checks, or attempt live
  mutations. If all phases had passed but runbook writing or validation changes
  the final payload to `REVISE`, it must expose exactly one safe self-rerun with
  `--write-runbook --overwrite --json` so a non-PASS payload is not left without
  an operator-facing action. Any runbook Markdown artifact written before that
  late downgrade must be re-rendered from the final payload before returning.
  JSON, CLI, and written Runbook Markdown must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`; Runbook `PASS`
  proves only no-secret workflow consistency, not target evidence, final live
  acceptance, or explicit operator approval.
- `operator_marketing_live_activation_runner.py` is the no-secret activation
  status runner. It may aggregate the same no-secret metadata and write a
  Workbench `ops-report` with the first non-PASS phase and next command. Its
  JSON output may expose `operator_next_command`, `next_actions[0]`,
  `phase_status`, and `current_phase_index` for handoff automation; it
  must expose only the current non-PASS phase command as operator-facing
  `next_actions`, leaving later phase commands in the runbook until earlier
  gates pass. JSON, CLI, and written report output must still expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`; Runner `PASS`
  proves only activation-sequence health, not an approved complete visible/live
  marketing-team claim. If all phases had passed but report writing or
  validation changes
  the final payload to `REVISE`, it must expose exactly one safe self-rerun with
  `--write-report --overwrite --json` so a non-PASS payload is not left without
  an operator-facing action. Any Runner `ops-report` written before that late
  downgrade must be re-rendered from the final payload before returning. It
  must evaluate visible route-preflight from no-secret profile and manifest
  metadata, not from token values or live Discord access. It must not execute
  target-only live commands, read env/auth files, token values, raw customer
  exports, start Discord clients, call Codex, authenticate connectors, perform
  HTTP checks, or attempt live mutations. Unapproved executables and direct
  target-live subcommands must be rejected from operator-facing
  `operator_next_command` and `next_actions`, then retained only as
  `data.rejected_next_commands`.
- `operator_marketing_live_handoff_pack.py` is the no-secret operator input
  handoff pack. It may aggregate activation status, visible-agent metadata,
  connector contracts, read-only preflight metadata, and Workbench Markdown into
  an `ops-report`; it may classify each required input with `gate_kind`,
  `local_only`, `target_only`, `operator_supplied`, `sensitive`, and
  `approval_required`; target-only `next_command` values must point to the
  guarded target runner while raw sidecar, visible dispatch, live Codex, and
  connector live preflight commands remain diagnostic subcommands only. Its top-level
  `next_actions` must expose only the current Activation-Runner step; later
  input-level commands remain in `required_inputs[].next_command` and deferred
  metadata. The visible-agent client-ID input must use the idempotent
  `operator_marketing_team_visible_agents.py --write-default-templates --json`
  command without `--overwrite`; if that command is already the current
  Activation-Runner step, it must not be duplicated as a deferred follow-up. If
  report writing or validation downgrades a previously passing Handoff payload
  to `REVISE`, it must expose only a safe
  `--write-report --overwrite --json` self-rerun and re-render any written
  Handoff `ops-report` from the final payload. It must not read
  env/auth files, token values, raw customer exports, start Discord clients,
  call Codex, authenticate connectors, perform HTTP checks, or attempt live
  mutations. Even when `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_live_target_bootstrap.py` is the no-secret target-input
  bootstrap. It may create missing `.template` and JSON target-input templates,
  aggregate handoff/input-doctor metadata, and write a Workbench `ops-report`;
  it must preserve existing filled inputs unless `--overwrite` is explicit. Its
  top-level `next_actions` must expose only one sequenced current step:
  template bootstrap, input-doctor, or the guarded target runner after input
  readiness is `PASS`; component follow-ups must stay in deferred metadata and
  prose must stay out of operator-facing executable actions. If report writing
  or validation downgrades its payload to `REVISE`, it must replace any guarded
  target-runner handoff with a safe `--write-report --overwrite --json`
  self-rerun and re-render any written Target-Bootstrap `ops-report` from the
  final payload. It
  must not write real secrets, read env/auth file contents, token values, raw
  customer exports, start Discord clients, call Codex, authenticate connectors,
  perform HTTP checks, or attempt live mutations. Even when `status=PASS`, it
  must expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_live_input_doctor.py` is the no-secret target-input
  doctor for those handoff files. It may read no-secret Discord client-ID JSON,
  connector metadata JSON, redacted aggregate performance JSON, read-only
  preflight JSON, Workbench Markdown, and private env-file metadata
  (path/type/mode/existence) only. Its detailed `target_inputs[]` must classify
  private env checks as `private_metadata`, not as live target proof. Private
  env paths must be real files; final symlinks and operator-controlled
  symlinked parent components must be `REVISE` before any target-only diagnostic
  command is offered. Trusted platform root aliases such as Darwin
  `/var -> /private/var` do not count as private env redirects. Its top-level
  `next_actions` must expose exactly one current preparation step while inputs
  are incomplete or the guarded target runner after input readiness
  is `PASS`; additional machine follow-ups must stay in deferred metadata. It
  must not emit stale visible-agent setup commands containing
  `--write-default-templates --overwrite` in `operator_next_command`,
  `next_actions`, or deferred machine actions. If report writing or validation
  downgrades its payload to `REVISE`, it must
  replace any guarded target-runner handoff with a safe
  `--write-report --overwrite --json` self-rerun and re-render any written
  Input-Doctor `ops-report` from the final payload. It must
  not read env-file contents, token values, auth files, raw customer exports,
  start Discord clients, call Codex, authenticate connectors, perform HTTP
  checks, or attempt live mutations. Even when `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_discord_token_env_readiness.py` is the explicit local
  token-env bridge before legacy `sidecar-readiness`. Without `--enable-live` it must
  not read the env file and must return `BLOCKED`. With `--enable-live`, it may
  read only the dedicated Discord agent-member env file after exact
  `--expected-env-file`, regular-file, non-symlink, and `chmod 600` checks. It
  may report required/present/missing token env names and duplicate token
  agent-pairs only; it must never print, write, hash, or expose token values,
  browser/session data, cookies, Keychain entries, raw customer data, Discord
  HTTP responses, or process-env fallback tokens. It must not start Discord
  clients, call Discord HTTP, call Codex, authenticate connectors, or mutate
  external systems. A PASS proves only redacted local token-env presence and
  uniqueness for the legacy visible-member diagnostic.
- `operator_marketing_live_evidence_bundle.py` is the no-secret importer for
  saved target-only JSON results. V1 requires signed redacted
  `single-gateway-roundtrip.json` from
  `discord_codex_single_gateway_smoke.py` through the guarded target runner,
  then writes a Workbench `ops-report` and optional redacted bundle JSON.
  It must reject token-like values, private keys, raw response bodies, auth
  fields, raw customer data, protected paths, missing or stale provenance, and
  hand-assembled evidence. The target JSON must come from one fresh
  `operator_marketing_live_target_runner.py` session with step id
  `single_gateway_roundtrip`, one `evidence_session_id`, approved command
  provenance (`evidence_command_argv` plus matching `evidence_command_sha256`),
  route `delegate_codex`, routing reason `discord_agent_fallback`, Workbench
  validation PASS, no Qwen route, and flags `single_gateway_bot_v1=true`,
  `visible_sidecar_required=false`, and `internal_profiles_only=true`. The approved target
  interpreter is limited to `python3`,
  `runtime/hermes/hermes-agent/.venv/bin/python`, or that Hermes runtime Python
  as an absolute path under this project; signed evidence with any other
  `evidence_command_argv[0]` must remain `REVISE`. For live
  acceptance it must require Ed25519 signatures on each target evidence file,
  verify them with `config/hermes/marketing-live-evidence-ed25519-public.pem`,
  require the final bundle input path to be under
  `runtime/state/hermes-marketing-live-evidence/`, reject symlinked
  evidence-path components, and never read the private signing key. Non-PASS operator-facing
  `next_actions` must use only the guarded target runner; legacy direct
  sidecar, visible dispatch, live Codex, and connector live-preflight commands
  may be exposed only as optional diagnostics. PASS follow-ups must preserve the same Workbench,
  bundle-output path, and trusted public key for the final acceptance pack; if
  report or bundle-output writing changes status to `REVISE`, follow-ups must
  be recomputed back to the guarded target runner and any written
  Evidence-Bundle `ops-report` must be re-rendered from the final payload. The
  Evidence-Bundle importer must reject protected or symlinked evidence input
  paths and protected or symlinked bundle-output paths before reading or writing
  saved proof.
  JSON, CLI, written reports, and optional bundle-output JSON must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`; Evidence-Bundle
  `PASS` proves saved redacted Single-Gateway target evidence only, not final
  acceptance by itself.
  If Target-Runner report
  writing or Markdown validation itself downgrades a previously passing payload
  to `REVISE`, top-level `next_actions` must likewise be recomputed to the
  guarded target runner and any written `ops-report` must be re-rendered from
  the final payload. JSON, CLI, and written report output must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`; Target-Runner
  `PASS` proves only signed target evidence capture and final acceptance, not
  public operator approval for a complete live marketing-team claim.
- Final Acceptance `status=PASS` is technical acceptance only. The public
  complete-team claim remains blocked unless the command receives a safe
  non-secret `--operator-approval-id` plus the exact required non-secret
  approval statement; this approval must not grant publish, send, export, connector auth,
  ads, CRM, support, customer-data, model-install, or model-exposure mutation.
  Written live-acceptance reports must store only a safe non-secret operator id
  and exact non-secret `required_statement=` approval value, not tokens, env values, auth paths, connector
  credentials, customer raw data, or private signing keys. Their
  `live_action_scope` must explicitly hold or negate publish, schedule, send,
  export, connector auth, ads, CRM, support, customer-data, model-install, and
  model-exposure mutation. A complete-team `PASS` report must bind that
  approval to a safe relative JSON live evidence bundle reference under
  `runtime/state/hermes-marketing-live-evidence/`, imported
  `evidence_session_id`, verified `evidence_public_key_sha256`, and PASS
  hard-gate rows, not raw secrets or private evidence payload contents. The reference must not be
  absolute, use `..`, point to env/auth/token/secrets paths, raw customer-data
  paths, private/signing-key paths, or use a non-JSON extension. A late
  report-validation `REVISE` must block the complete-team claim in JSON and
  Markdown even when technical evidence and the exact operator approval
  statement were otherwise present. A Workbench artifact is live-acceptance only
  when it is an `ops-report` at
  `ops/reports/YYYY-MM-DD-marketing-live-acceptance-{pass|blocked|revise}.md`
  with an exact `live-acceptance` frontmatter tag. Its Markdown frontmatter
  status must remain `draft`; `blocked` and `revise` live-acceptance filenames
  must not contain `complete_agentic_marketing_team=PASS`.
  Non-live-acceptance Workbench artifacts must not carry
  `complete_agentic_marketing_team=PASS`,
  `claim_boundary.complete_agentic_marketing_team=PASS`, frontmatter PASS keys,
  or `Complete agentic marketing team: PASS` claims.
  Signing-error `next_actions`
  must expose only the default keypair command and defer the guarded rerun;
  stale-evidence clear
  errors must expose only the guarded rerun, never raw target-step commands. It
  must reconcile input-doctor summary
  readiness with every detailed `data.target_inputs[]` item and reject summary
  PASS with any detailed non-PASS input, missing canonical input ID, unexpected
  input ID, duplicate input ID, or classification mismatch as `REVISE`. For live
  Codex evidence, it must reject type counters without concrete
  `changed_artifacts` identities, safe relative Markdown paths, per-artifact
  SHA-256, and `Agentic Provenance` fields proving `role_id`,
  `artifact_type`, `generation_mode`, and `live_codex_worker` coverage for all
  required marketing specialists. For sidecar evidence, it must reject missing or
  duplicate visible-bot identities, missing client-ID match checks, absent
  dedicated token env metadata, and non-member guild status. It must not read
  env/auth contents, start Discord clients, call Codex, perform HTTP checks, or
  attempt live mutations.
- `operator_marketing_team_live_codex_smoke.py` is an explicitly enabled Codex
  delegate artifact smoke, not a complete live-team proof. Without
  `--enable-live` it must stay `BLOCKED` without Codex/auth/network work; with
  live execution it may prove non-simulated Workbench artifacts only and must
  still expose `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_live_target_runner.py` is the guarded target-environment
  runner for the complete-team evidence sequence. Without `--enable-live`, it
  must execute no subcommands. With `--enable-live`, it may run the approved
  target-only validation commands and allow those subcommands to read their
  dedicated private env files, call Discord/Codex/read-only connector endpoints,
  and emit JSON. The runner itself must reject unapproved `--python` values
  before executing target subcommands, capture raw stdout/stderr without
  printing it, reject secret-like output before writing evidence, reject stdout
  that is not exactly one JSON object, clear stale expected evidence files
  before a live run, stamp evidence with a shared session id, store only
  redacted JSON, read each written evidence file back to verify the expected
  session id, step id, source stamp, timestamp, command argv, and command hash,
  stop all later target steps after any current target step returns non-PASS,
  sign each target evidence file with the operator-owned Ed25519 signing key,
  verify each signature after writeback, then run the evidence bundle and final
  acceptance gates with the public key. It may read the evidence signing key
  file only inside the guarded live runner, only from the dedicated
  `secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem` path, must
  report `evidence_signing_key_file_read`, and must never print private key
  material. The keypair helper and target runner must reject `.env`,
  `auth.json`, token files, generic private-key files, symlink final paths,
  operator-controlled symlinked parent components, and non-dedicated protected
  paths before key creation, key read, or live target subcommands. Trusted
  platform root aliases such as Darwin `/var -> /private/var` do not count as
  key or evidence redirects. The target runner must also reject protected or
  operator-controlled symlinked
  evidence output paths before the first live target subcommand; blocked
  remediation commands must point back to the dedicated default evidence keypair
  or guarded target runner, not to a rejected caller-supplied path.
  It must never approve
  publish, schedule, send, export, connector auth, ads, CRM, support replies,
  customer-data, or
  model-exposure mutations.
- Once target inputs are ready, operator-facing next actions must lead with the
  guarded target runner. Legacy sidecar, Codex smoke, and connector preflight
  commands are allowed as diagnostic subcommands, but must not be presented as
  the Single-Gateway V1 claim path or treated as complete-team
  acceptance evidence on their own.
- `operator_marketing_live_acceptance_pack.py` must not promote a saved PASS
  evidence bundle unless it can use the trusted public key to rebuild the
  evidence import from the referenced `single_gateway_roundtrip` target JSON and
  retain PASS `evidence.single_gateway_roundtrip.command_shape` plus
  `evidence.single_gateway_roundtrip.signature` checks. It must also retain PASS
  internal specialist route-preflight from no-secret manifest/profile metadata.
  This keeps old/minimal hand-built bundles from bypassing the command
  provenance, signature, approved-target-Python, and route-preflight gates. It still
  must not read env/auth contents, private signing keys, start Discord clients, call Codex,
  authenticate connectors, perform HTTP checks, or attempt live mutations.
- `operator_marketing_complete_team_audit.py` is a no-secret aggregate audit
  for the public "complete agentic marketing team" claim. It may call the
  no-secret internal route, guarded target-runner, and final-acceptance builders and
  write a Workbench `ops-report`, but must not read env/auth files, token
  values, cookies, Keychain entries, browser/session storage, raw customer
  exports, start Discord clients, call Codex, perform HTTP, authenticate
  connectors, or mutate external systems. It must return `BLOCKED` while the
  Single-Gateway Discord roundtrip, internal route-preflight, signed target
  evidence, final live acceptance, or no-live-mutation hold is missing. Policy
  guard failures or any child secret-policy violation are `REVISE`. Written
  audit reports are not canonical live-acceptance reports and must not contain
  `complete_agentic_marketing_team=PASS`.
- `operator_marketing_team_visible_agents.py` is a no-secret setup bridge for
  visible marketing-agent metadata. It may write empty templates and inspect env
  file metadata only when explicitly supplied, but must not read env/auth
  contents, print token values, start Discord clients, call Codex, or treat
  templates/client IDs as complete-team evidence. Re-running the default
  template command must be idempotent: existing safe template files are accepted
  without reading token values or requiring `--overwrite`, while malformed,
  wrong-scope, or token-like client-ID JSON remains `REVISE`. It must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`. It must also run a
  Discord Developer Policy guard for the marketing pilot: each visible bot must
  have a clear function, invite permissions must remain minimal (`0`), server
  use must require explicit operator approval, and metadata must not describe
  Discord API data use for LLM training, profiling, ad targeting, scraping, or
  unsolicited DMs. This guard is no-secret and must not read cookies, Keychain,
  browser storage, tokens, session data, env/auth files, or Discord API data.
- `operator_marketing_team_iteration.py --performance-snapshot` may read only a
  redacted aggregate performance JSON snapshot. It rejects protected paths,
  sample/template snapshots, token-like values, email/phone-like channel
  records, and missing channel decisions/followups before writing an iteration
  artifact.
- `operator_marketing_visible_dispatch_smoke.py` is a no-secret visible-agent
  handoff smoke. It may use synthetic client IDs for local proof, must not read
  env/auth files, must not start Discord clients or call Codex, and must keep
  runtime dispatch disabled until a separately approved live workflow exists.
  Even when `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_marketing_visible_pilot_drill.py` is a no-secret synthetic
  marketing-pilot rehearsal. It may create a temporary private dummy env file
  containing token-like test values, but it must use it only for metadata checks,
  must not pass it to `sidecar-readiness`, must not read env files, must not
  perform Discord HTTP checks, must not start Discord clients or call Codex, and
  must fail if dummy token-like values appear in child command output. Even when
  `status=PASS`, it must expose
  `claim_boundary.complete_agentic_marketing_team=BLOCKED`.
- `operator_workbench_validate.py` is the no-secret gate for
  `/Users/slavkoklincov/Code/HermesOperatorWorkbench`. It must inspect only
  layout, template, frontmatter, and artifact text policy; it must not read env
  files, `auth.json`, private-key files, or raw customer exports. For
  `marketing-approval-pack` artifacts it also enforces `## Claim Boundary` with
  `complete_agentic_marketing_team=BLOCKED`, blocked
  `explicit_operator_approval`, no live-action approval, and causal links to an
  existing source run plus a selected asset that is present in that run's
  `Artifact Manifest`.
- `operator_marketing_team_status.py` may summarize approval packs, but it must
  run the same no-secret Workbench artifact validation for each displayed
  approval pack, extract any approval-pack source-iteration link, and return
  `REVISE` if any pack has broken causal references.
- `operator_marketing_team_readiness.py` must propagate that no-secret
  Team-Status `REVISE` into `local_agentic_loop=REVISE`; it also requires an
  approval pack to reference the concrete iteration artifact for the same
  source run before the local causal chain can pass. It must not inspect
  env files, auth files, private keys, raw customer exports, or connector
  secrets to make that decision.
