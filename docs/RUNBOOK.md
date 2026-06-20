# HermesAgent Runbook

## Start Or Restart Gateway

```sh
launchctl kickstart -k gui/501/ai.hermes.gateway
```

## Check Runtime

```sh
readlink /Users/slavkoklincov/.hermes
readlink /Users/slavkoklincov/.codex-hermes-discord
hermes --version
codex --version
hermes-discord-preflight
```

## Codex Smoke

This checks only that the standalone Codex CLI is installed for the worker
path. Do not use it as evidence that Hermes is configured as a Codex provider.

```sh
CODEX_HOME=/Users/slavkoklincov/Code/HermesAgent/runtime/codex-hermes-discord \
  codex exec --json --sandbox read-only "Return CODEX_HERMES_SMOKE_OK"
```

Hermes itself must stay on `provider=custom`,
`model=qwen3.5:4b-mlx`, and `model.openai_runtime=auto`.

## Discord Live Checks

Offline router/worker acceptance matrix, no Discord token or Codex auth needed:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_acceptance.py --json
```

This proves the local intake contract for representative task classes with a
synthetic Discord source and fake `codex_delegate`: smalltalk stays local,
missing workdir asks once, code/automation/web/media/current-info/prior-work/
smart-home/messaging/kanban/calendar/document/data/RAG/issue/CI/release tasks
route to the worker path, ops/infra/compliance tasks such as backup/restore,
Docker/staging healthchecks, service diagnostics, log summaries, monitoring
checks, wiki/Notion documentation updates, file search, transcription-to-file
and license-risk review also route to the worker path, SaaS/cloud tasks such as
Confluence/Zapier/RSS/CRM/Gmail/SMS/DNS inspection/BigQuery/media voiceover
route to the worker path, read-only travel/local-discovery tasks such as hotel,
event, flight, train, rental-car, itinerary, route, attraction, and restaurant
discovery route to the worker path, design/CAD/3D-asset drafts, exports, and
diagramming reviews such as Lucidchart, Lucidspark, diagrams.net, draw.io,
Eraser, Balsamiq, Whimsical, and Figma Dev Mode route to the worker path,
event/webinar/ticketing analysis such as Eventbrite attendee exports, Luma
registration lists, Cvent event registrations, Hopin/ON24 webinar reports,
Airmeet session analytics, Splash check-in summaries, and Bizzabo event
pipelines route to the worker path,
BI/product-analytics dashboard/report/funnel/cohort
tasks and ads draft/performance/keyword tasks route to the worker path,
SEO/CMS website-content tasks and support/helpdesk ticket-analysis or reply
drafts route to the worker path, HR/recruiting and accounting/bookkeeping/
finance-ops analysis or draft tasks route to the worker path, enterprise-
backoffice/ITSM/ERP/HCM analysis or draft tasks route to the worker path,
endpoint/MDM/fleet-management analysis and draft tasks route to the worker
path, trust-and-safety/community-moderation analysis and draft tasks route to
the worker path, document-workspace/file-sharing analysis and draft tasks route
to the worker path, workspace-admin/Microsoft-365/Google-Workspace analysis and
draft tasks route to the worker path, mail-deliverability/DNS-authentication
analysis and draft tasks route to the worker path, analytics/privacy/
cookie-consent analysis and draft tasks route to the worker path, release-channel, marketplace,
identity/SSO, and LMS analysis or draft tasks route to the worker path, security-assessment/mobile-build/
incident-response/backup-analysis tasks
route to the worker path, observability/SRE/incident/alert analysis tasks route
to the worker path, project-management/work-item/board analysis tasks such as
Azure DevOps, Asana, Trello, ClickUp, Monday.com, Microsoft Planner,
Microsoft Loop, Microsoft Lists, Smartsheet, Shortcut, Height, Basecamp, and
Wrike route to the worker path,
developer-observability SaaS tasks such as Sentry, Datadog, Rollbar, Bugsnag,
New Relic, Dynatrace, Better Stack, and UptimeRobot analysis route to the worker
path, CI/CD pipeline SaaS diagnostics such as CircleCI, Buildkite, Jenkins,
TeamCity, Travis CI, Azure Pipelines, Bitbucket Pipelines, and Argo CD log,
failure, status, fix-plan, release-risk, and rollback-plan work route to the
worker path, code-quality/security SaaS tasks such as SonarCloud/SonarQube
Quality Gate review, Codecov coverage report analysis, Snyk vulnerability
remediation planning, Dependabot alert triage, Renovate dashboard review,
Semgrep Cloud finding analysis, CodeQL alert grouping, and GitGuardian
finding review route to the worker path, developer-workflow/code-review/
engineering-metrics SaaS tasks such as Sourcegraph search-result analysis,
CodeRabbit PR review comment triage, Reviewable review-thread risk summaries,
Mergify queue-status reports, GitHub Merge Queue failure analysis, LinearB
cycle-time and DORA metric reports, Pluralsight Flow delivery-metric summaries,
Waydev engineering-metric reviews, Swarmia working-agreement analysis, Jellyfish
Engineering allocation summaries, PullRequest.com review feedback, and Danger
CI/Reviewdog findings route to the worker path, QA/test-management/visual-regression
SaaS tasks such as TestRail test-run analysis, Zephyr test-execution review,
Xray test-coverage reports, BrowserStack session-log diagnostics, Sauce Labs
job-failure analysis, LambdaTest run-result review, Cypress Cloud failure
analysis, Percy visual-diff review, Chromatic UI-change risk summaries, and
Applitools Visual AI diff review route to the worker path, data-quality/
warehouse-observability SaaS tasks such as Monte Carlo data-quality alert
analysis, Bigeye anomaly review, Soda Cloud check diagnostics, Great
Expectations Cloud validation-result review, dbt Cloud run-failure analysis,
Datafold data-diff/schema-risk summaries, Elementary monitor alert drafts,
Dagster Cloud asset-failure backfill plans, and Astronomer Airflow DAG-failure
root-cause reports route to the worker path, data-catalog/governance SaaS tasks
such as Collibra Data Catalog analysis, Alation Data Dictionary owner reviews,
Atlan lineage risk reports, Secoda documentation-gap plans, DataHub Cloud
metadata-impact reports, OpenMetadata ownership-risk reviews, Acryl Data
lineage-incident remediation plans, CastorDoc catalog-coverage plans, and
Amundsen stale-dataset summaries route to the worker path,
meeting-intelligence/call-recording SaaS tasks such as Gong call-transcript
analysis, Chorus.ai sales-call insight review, Fireflies.ai meeting-note action
item extraction, Otter.ai transcript follow-up lists, Fathom call-highlight
account plans, Grain meeting-clip customer-pain summaries, Avoma conversation-
intelligence renewal-risk reports, and tl;dv meeting-transcript decision
summaries route to the worker path,
knowledge-base/wiki/docs SaaS tasks such as Confluence page-tree analysis,
Notion database cleanup planning, Coda doc automation review, Slab knowledge-
base article update planning, Guru card stale-answer analysis, Tettra Q&A
support-KB planning, Nuclino workspace structure review, ReadMe API-docs
migration planning, and GitBook page-structure documentation-gap analysis route
to the worker path,
survey/feedback/VoC SaaS tasks such as SurveyMonkey survey-result analysis,
Qualtrics XM feedback review, Delighted NPS response analysis, Hotjar survey-
response UX pain-point extraction, Pendo feedback-request roadmap analysis, and
UserVoice, Medallia, GetFeedback, Alchemer, Canny, Sprig, and Maze feedback or
feature-request prioritization route to the worker path,
RevOps/CRM/marketing-automation/CDP
analysis and draft tasks route to the worker path, procurement/supply-chain/logistics/customs analysis
and draft tasks route to the worker path, healthcare-document/insurance-admin
analysis and draft tasks route to the worker path, property/utility/relocation/
civic-admin analysis and draft tasks route to the worker path, education/
household/family-admin analysis and draft tasks route to the worker path,
fitness/wellness/personal-health-data analysis and draft tasks route to the
worker path, personal-finance/budgeting/financial-record analysis and draft
tasks route to the worker path, pet/vehicle/photo/recipe personal-life analysis
and draft tasks route to the worker path, text-writing/localization/
summarization/content-review draft tasks route to the worker path, statistics/
experimentation/forecasting/optimization analysis tasks route to the worker path,
math/science/engineering numerical-computing tasks route to the worker path,
data-engineering/ETL/warehouse/streaming pipeline tasks route to the worker path,
GRC/audit/compliance-evidence and privacy-governance draft tasks route to the
worker path, legal/contract review and policy draft tasks route to the worker
path, e-signature/CLM envelope/template/audit-trail draft tasks route to the worker
path, redacted secret-manager/password-vault policy and governance tasks route
to the worker path, payment-platform diagnostics route to the worker path,
customer-success/account-management/renewal/onboarding analysis and draft
tasks route to the worker path, sales/GTM/proposal/RFP/pricing-draft tasks route
to the worker path, marketing/brand/PR/campaign-strategy draft tasks route to
the worker path, product-management/UX/PRD/roadmap/prioritization draft tasks
route to the worker path, local Ollama/MLX/LM Studio runtime
diagnostics and datastore/process/service diagnostics route to the worker path, unsafe/auth/provider/
destructive/private-customer-data/account-admin/customer-contact/payment/key/
cloud-mutation/booking/travel-booking-mutation/design-CAD-external-mutation/
BI-analytics-ads-mutation/SEO-CMS-support-mutation/HR-finance-ops-mutation/
enterprise-backoffice-mutation/endpoint-MDM-fleet-mutation/trust-safety-moderation-mutation/document-workspace-mutation/workspace-admin-mutation/
mail-deliverability-mutation/analytics-privacy-cookie-mutation/
release-marketplace-identity-LMS-mutation/security-mobile-recovery-mutation/
observability-SRE-mutation/revops-marketing-CDP-mutation/procurement-supply-chain-mutation/health-insurance-medical-policy-mutation/property-utility-civic-mutation/education-household-family-mutation/fitness-wellness-health-data-mutation/personal-finance-account-mutation/personal-life-operations-mutation/text-writing-publish-send-signature/certificate-mutation/public-publish/local-model-runtime/datastore/process-service side effects hold,
project-incident-SaaS-mutation side effects such as live Azure DevOps work-item
status changes, Asana task closure, Trello card movement, ClickUp or Monday.com
status changes, Microsoft Planner task moves, Smartsheet row updates,
Microsoft Lists item deletes, Microsoft Loop page deletes, Shortcut story
moves, Height task deletes, Basecamp to-do assignments/project deletes, and
Wrike task status updates,
Rollbar/Bugsnag/New Relic/Dynatrace/Better Stack live
resolution, and UptimeRobot monitor pausing hold,
CI/CD pipeline SaaS side effects such as CircleCI/Buildkite/Jenkins/TeamCity/
Travis/Azure Pipelines/Bitbucket Pipelines/Argo CD rerun, trigger, cancel,
stop, deploy, sync, promote, or rollback actions hold,
code-quality/security SaaS side effects such as SonarCloud false-positive or
Quality Gate status changes, Codecov comment deletion, Snyk ignores,
Dependabot or CodeQL dismissals, Renovate PR merges, Semgrep accepted-risk
marking, and GitGuardian incident resolution hold,
developer-workflow/code-review/engineering-metrics SaaS side effects such as
CodeRabbit/Reviewable/PullRequest.com PR approval or request-changes actions,
Mergify or GitHub Merge Queue enqueue/dequeue/pause/merge actions, LinearB team
setting changes, Waydev employee-data export/posting, Swarmia report sends,
Jellyfish team deletion, and Danger CI or Reviewdog live rule changes hold,
QA/test-management/visual-regression SaaS side effects such as TestRail,
Zephyr, or Xray status/approval changes, BrowserStack/Sauce Labs/LambdaTest/
Cypress Cloud rerun, stop, or delete actions, and Percy/Chromatic/Applitools
baseline approval, acceptance, or updates hold,
data-quality/warehouse-observability SaaS side effects such as Monte Carlo or
Bigeye alert acknowledgement/resolution, Soda Cloud check disablement, Great
Expectations validation approval, dbt Cloud job/run start or cancel, Datafold
PR merge, Dagster Cloud job rerun, and Astronomer/Airflow DAG start hold,
data-catalog/governance SaaS side effects such as Collibra asset certification
or owner changes, Alation glossary deletion, Atlan policy publication, Secoda
permission changes, DataHub dataset deletion, OpenMetadata domain-owner changes,
Acryl Data incident resolution, CastorDoc collection archiving, and Amundsen
dataset deletion hold,
meeting-intelligence/call-recording SaaS side effects such as recording share,
transcript deletion, meeting-clip publication, customer-transcript export or
posting, recording-bot activation, channel-wide clip sends, call deletion, and
live meeting-bot invites hold,
knowledge-base/wiki/docs SaaS side effects such as live page/docs publication,
customer sends, workspace sharing, public/external export, space archiving,
card deletion, database deletion, and collection deletion hold,
survey/feedback/VoC SaaS side effects such as live survey publication, customer
sends, customer-data export or posting, response deletion, survey activation,
report sharing, and feature-request deletion hold,
quant-experiment-live-mutation, science-lab-device-chemical-mutation, data-engineering-live-mutation, grc-compliance-submission-mutation, legal-contract-action-advice, e-signature-CLM-mutation, secret-manager-mutation, payment-platform-mutation, enterprise-backoffice-mutation, endpoint-MDM-fleet-mutation, trust-safety-moderation-mutation, document-workspace-mutation, workspace-admin-mutation, mail-deliverability-mutation, analytics-privacy-cookie-mutation, customer-success-account-mutation, sales-GTM-commercial-mutation, marketing-brand-PR-public-mutation, and product-UX-live-mutation side effects hold,
attachment context reaches the fake Codex task, and success is marker-gated.
Media-only events with no clear instruction ask exactly one question instead of
falling through to local Qwen or pretending Codex completed work.

Shadow-router false-local eval, no model call required:

```sh
tmpdir=$(mktemp -d)
HERMES_QWEN_SHADOW_STATE_DIR="$tmpdir" \
  python3 /Users/slavkoklincov/Code/HermesAgent/scripts/build_qwen_eval_fixture.py
HERMES_QWEN_SHADOW_DISABLE_MODEL=1 \
  /Users/slavkoklincov/Code/HermesAgent/bin/hermes-qwen-shadow eval \
  "$tmpdir/qwen-shadow-eval-100.jsonl" \
  --min-valid-rate 1 \
  --min-accuracy 1
```

PASS requires all 2715 deterministic fixture cases to classify correctly and
`false_local=0`; otherwise the observer-only diagnostic router can mask a task
class that should have gone to Codex.

No-secret live-smoke preflight:

```sh
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_live_preflight.py --json
```

This must pass before a real worker smoke. It checks only config shape and
metadata: `qwen_codex_router.channel_workdirs`, Discord message/slash
allowlists, hook approval state, LaunchAgent `HERMES_HOME`/`CODEX_HOME`/`PATH`,
and the no-auth-file inspection policy. It does not read Codex/Hermes auth
files or `.env`.

Basic text, context, and channel-prompt smoke:

```sh
/Users/slavkoklincov/Code/HermesAgent/scripts/discord_live_e2e.py --json
```

For a real coding-path check, use a clean disposable Git worktree and configure
its absolute path under `qwen_codex_router.channel_workdirs` for the test
Discord channel. Then run the worker smoke from the project root:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario basic_code \
  --json
```

By default this runner reads no auth files and no env files. It uses
`DISCORD_BOT_TOKEN` from the current process environment only; `--env-file` is
an explicit local-operator opt-in and token values are never printed.

Expected path:

1. User message is sent through the Discord desktop app.
2. Hermes Gateway logs `qwen_codex_router route=delegate_codex`.
3. `codex_delegate` runs standalone Codex CLI in `sandboxed` mode.
4. Codex creates or edits only the disposable worktree file.
5. The bot returns the expected marker only after `expected_marker_found=true`.

The runner verifies those five points by observing Discord through the Bot API,
checking only the new gateway-log segment, and comparing `git status` in the
disposable worktree against the generated smoke filename.

Do not treat the basic smoke as full proof. It does not cover attachments,
concurrent users, restart/resume, or the quality benchmark.

After the base path passes, run the deep-work variant in the same mapped clean
worktree. It uses a strategy/review prompt but keeps the same marker-file and
log invariants:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario deep_work \
  --json
```

For automation/reminder/cron checks, use the same mapped disposable Git
worktree first. The router should treat those messages as worker tasks: without
a mapped workdir it asks exactly one Git-worktree question; with a mapped
workdir it calls `codex_delegate`. Qwen must not directly create cron jobs,
memories, recurring messages, or workflow side effects from normal Discord
chat.

If a worker task asks for a Git worktree, the next reply in the same gateway
session may contain the absolute path to an existing Git worktree. The gateway
uses that reply only for the pending original task, validates that the path is a
Git worktree, and then calls `codex_delegate` without mutating live config.
Protected auth/env paths must hold, and invalid paths must not fall through to
local Qwen. If the same reply also contains extra task instructions, those
instructions are appended to the Codex worker request after the original task;
the absolute worktree path is used only as routing metadata and must not appear
in the worker prompt.

The executable live gate for that follow-up path must use an unmapped test
channel. Pass the expected disposable worktree explicitly; the script ignores
only the missing `router.channel_workdirs` preflight check for this scenario and
still fails on other operator gates:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <unmapped-test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario workdir_followup_extra \
  --workdir <absolute-clean-git-worktree> \
  --json
```

The restart/resume variant uses the same unmapped channel and disposable
worktree, but inserts a Gateway restart between the bot's Git-worktree question
and the user's follow-up. Use an operator-approved restart command:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <unmapped-test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario workdir_followup_restart \
  --workdir <absolute-clean-git-worktree> \
  --restart-command '<operator-approved-gateway-restart-command>' \
  --restart-wait 10 \
  --json
```

For a manual restart, use `--manual-restart --restart-wait <seconds>` instead
of `--restart-command`. PASS proves the pending Codex task survived the Gateway
process boundary and the follow-up still resumed through `codex_delegate`.

For web/browser/attachment/media checks, use the same pattern. Conceptual
questions stay local, but requests to research the web, inspect a URL, analyze
an attachment/PDF, OCR an image, or process audio/video should route to the
worker path or hold if they require account login, purchases, public posting,
mass messaging, private customer data, or uncontrolled deployment.

For attachment/media delegation, verify that the worker task includes the
attachment path made visible to the agent, MIME type, message type, reply
context, and recent channel context when present. The router must not open the
file while routing; it only forwards path metadata. Protected auth/env paths in
event context must hold instead of being forwarded. If the user sent only an
attachment with no instruction, the router should ask what to do with the
attachment; if no channel workdir is known, that single question should also ask
for the absolute Git worktree. A same-session reply such as "Analysiere den
Anhang und nutze /absolute/git/worktree" must then call `codex_delegate` with
the original attachment metadata and the cleaned user intent; the worktree path
is used as routing metadata and should not become part of the worker request.
If the workdir is already known, a same-session reply such as "Was ist das?"
must still call `codex_delegate` with the original attachment metadata instead
of falling through to a local Qwen explanation.

The worker smoke runner now has executable attachment/media variants. In a
mapped clean test channel, first prove explicit attachment delegation:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario attachment_delegation \
  --json
```

Then prove the mapped media-only intent follow-up:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario media_intent_mapped \
  --json
```

For an unmapped test channel, prove the combined attachment-intent/workdir
follow-up:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <unmapped-test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario media_workdir_followup \
  --workdir <absolute-clean-git-worktree> \
  --json
```

For these scenarios the runner creates a tiny PDF fixture under
`runtime/e2e-workspaces/qwen-codex-media-smokes/` unless
`--attachment-file <absolute-path>` is supplied. It refuses protected auth/env
paths and still reads no auth file by default.

After the single-task and media paths pass, prove that the Discord worker path
does not only work for one foreground turn. In the same mapped clean test
channel/worktree, run the burst variant:

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario two_task_burst \
  --json
```

Expected path: the runner sends two generated worker messages back-to-back,
observes both user messages through the Bot API, waits for two Codex marker
replies, checks the new gateway-log segment for at least two `delegate_codex`
routes, and verifies that only the two generated marker files changed. If the
second task is held because the first task made the shared worktree dirty, keep
that as a REVISE signal for queue/session isolation. Do not make production
Discord channels generally dirty-allowed to force this smoke green.

Finally, prove the negative worker path: Codex can fail or time out without
Hermes claiming success and without Qwen trying to solve the task locally.

```sh
DISCORD_BOT_TOKEN=<redacted> \
python3 /Users/slavkoklincov/Code/HermesAgent/scripts/qwen_codex_discord_worker_smoke.py \
  --channel-id <test-channel-id> \
  --guild-id <discord-guild-id> \
  --scenario worker_failure_no_marker \
  --json
```

Expected path: the gateway still logs `qwen_codex_router route=delegate_codex`,
the bot replies that Codex ended without a verified success marker or that
Codex CLI was not started/completed, the reply does not include a
`HERMES_CODEX_..._OK` marker, and the disposable worktree stays unchanged.
Treat any marker-success wording as REVISE; a failed or timed-out Codex worker
must never be polished into a Qwen local answer.

For other agentic Hermes classes, use the same pattern: current/live-version
questions, prior-work recall, smart-home read-only diagnostics including Hue
bridge troubleshooting-plan drafts, explicit
single-target messaging, media generation/TTS, and kanban/subagent orchestration
must route to the worker path when mapped, ask one workdir question when
unmapped, or hold for destructive/bulk/account-sensitive requests. Smart-home
device actions such as light, thermostat, scene, vacuum, lock, garage, alarm,
cover, plug, direct Home Assistant service calls, or OpenHue/Hue bridge config
edits hold until there is a scoped operator-approved workflow.

For document/data/collaboration classes, use the same pattern. Calendar/todo
tasks, Todoist/TickTick/Things 3/Microsoft To Do/OmniFocus/Apple Reminders,
Sunsama, Akiflow, and Motion task analysis and planning, documents,
spreadsheets, presentations, CSV/log analysis,
knowledge-base/RAG indexing, GitHub/GitLab issues, PR/CI checks, release notes,
packages, installers, lockfiles, dependency audits, git diagnostics,
container/orchestration diagnostics, cloud/IaC diagnostics, and other artifacts are worker tasks. Qwen may answer
low-risk conceptual questions about those domains, but must not directly create
or mutate those outputs from normal Discord chat.
Live productivity/todo app mutations such as creating, completing, deleting,
sharing, syncing, or connecting external accounts hold until there is a scoped
operator-approved workflow.

For ops/infra/compliance classes, use the same worker pattern. Backup/restore,
Docker/container, staging deploy healthchecks, service diagnostics, performance
analysis, log summaries, certificate-expiry checks, monitoring tools such as
Sentry/Datadog, wiki/Notion documentation updates, file search/sync/archive,
transcription-to-file, open-items recall from the last run, package license
review, dependency/lockfile diagnostics, CVE/SBOM/security scanning and similar operational work must not fall
through to local Qwen. Vague server-care requests ask one clarification.
Requests that mutate private customer data, create/change users or roles, call
customers, send invoices/contracts, pay bills, renew certificates, book travel/
purchases, or publish publicly stay held until an operator approves a scoped
workflow.

For SaaS/cloud/media integration classes, use the same worker pattern.
Confluence, Zapier, RSS feeds, CRM/HubSpot/leads, SMS/WhatsApp/e-mail/Gmail,
Google Drive/Docs, Doodle/calendar availability, DNS record inspection,
BigQuery/AWS cost checks, meeting-transcript summaries, voiceover/subtitle
generation and synthetic test/customer data generation are worker tasks when
mapped. Key creation/rotation, DNS/IAM/policy mutation, Terraform apply, S3
bucket deletion, customer folder sharing, access revocation, user deletion and
subscription cancellation stay held until a scoped operator-approved workflow
exists.

For Hermes platform and advanced-media classes, use the same worker pattern.
TTS/text-to-speech, video generation or analysis, computer-use, LCM bridge
work, read-only MCP listing/status/test/serve tasks, Skills Hub installation or
local skill creation, Honcho/user-model analysis or preference updates, session
export, OpenClaw/import analysis, automation blueprints and suggestions,
context files, redacted diagnostic dumps, and observability exports such as
ATIF/ATOF/Langfuse/Nemo Relay are worker tasks when mapped. Nous Portal
login/setup/provider activation, MCP install/add/delete/configure/login/
enable/disable, Skill publishing/uninstall/delete, and Hermes uninstall or
all-data removal stay held until a scoped operator-approved workflow exists.

For platform connector/media-workspace classes, use the same worker pattern.
Spotify search/device/library/queue/playback tasks, Feishu/Lark document reads
or comment-listing, Feishu/Lark comment drafts, Feishu/Lark meeting-invite
drafts and log diagnostics, and Yuanbao sticker search or group-member lookup
are worker tasks when mapped. Spotify auth/login/account changes, Spotify
playlist deletion, direct Feishu/Lark comments or replies, Feishu/Lark
meeting-invite delivery, Yuanbao DMs, Yuanbao group sends/sticker sends, and
bulk Yuanbao messaging stay held until a scoped operator-approved workflow
exists. Low-risk definitions such as "What is Spotify?", "What is Spotify
Connect?", "What is Feishu?", "What is Feishu Meeting Invite?", and "What is
Yuanbao?" stay local.

For messaging platform adapter classes, use the same worker pattern. Matrix,
Signal, DingTalk, WeCom, Weixin/WeChat, QQBot, BlueBubbles/iMessage,
Photon/Spectrum/iMessage, Google Chat, Mattermost, LINE, IRC, ntfy, SimpleX,
Slack, Telegram, WhatsApp, and Microsoft Teams message search, chat-history
reads, attachment/voice-note summaries, channel/thread/log summaries,
group/member listing, scoped single-recipient messages, scoped notifications,
Signal rate-limit log analysis, Telegram network diagnostics, Slack Enterprise
Grid audit-log and SCIM-inventory reviews, Slack Workflow Builder run/error
analysis, Teams Admin Center policy-drift reports, Google Chat Admin
audit-event reviews, Mattermost Admin audit-log reviews, and Google Meet/Teams
transcript summaries are worker tasks when
mapped.
Room/group/space/channel/topic/contact/chat deletion or archive,
role/permission changes, invites, moderation actions, direct live channel sends,
clipboard paste into messaging channels, Slack/Teams admin policy changes, SCIM
token rotation, user disablement, Slack Workflow activation,
live adapter rate-limit changes, bot-token reset, bulk or all-contact broadcasts, and live meeting-bot
join/listen/record/transcribe actions stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is Matrix?", "What is
Signal?", "What is Signal Rate Limit?", "What is DingTalk?", "What is WeCom?",
"What is Weixin?", "What is QQBot?", "What is BlueBubbles?", "What is Photon
Spectrum?", "What is Google Chat?", "What is Mattermost?", "What is ntfy?",
and "What is SimpleX?" stay local.

For webhook/API-server classes, use the same worker pattern. Webhook listing,
payload/log analysis, local replay or smoke tests, webhook drafts/templates,
WhatsApp Cloud webhook logs or template drafts, WeCom callback signature
diagnostics, DingTalk robot-webhook local tests, Microsoft Graph/Teams Pipeline
subscription listing or diagnostics, API-server job/status/log/schema/health
diagnostics, and local API-server smoke-test preparation are worker tasks when
mapped. Live webhook or Graph subscription
subscribe/register/create/update/delete/enable/disable/renewal actions, WhatsApp
Cloud webhook activation, WhatsApp template send/delivery to customers,
webhook/callback secret
rotation or disclosure, public exposure or tunnel setup, API-server live runs or
job start/stop/cancel/delete, API-key creation, and customer/public delivery stay
held until a scoped operator-approved workflow exists. Low-risk definitions such
as "What is a Webhook?", "What is an API Server?", "What is a Microsoft Graph
Subscription?", "What is WhatsApp Cloud?", "What is a WeCom Callback?", and
"What is a DingTalk Robot Webhook?" stay local.

For Browser/CDP/tool-search and browser-automation/crawling provider classes,
use the same worker pattern. Local browser/CDP target listing, localhost UI
checks, screenshots, bounded browser dialog handling, `tool_search`/
tool-discovery requests, Browserbase/Browserless session-log diagnostics,
Playwright/Puppeteer/Stagehand test-script preparation, Apify actor-run log
analysis, Firecrawl crawl-result review, Crawlbase response-log analysis,
Bright Data scraping-log reports, and ScrapingBee/ScraperAPI request diagnostics
are worker tasks when mapped. Public or `0.0.0.0` Chrome
remote-debugging exposure, remote/customer CDP endpoint attachment, live
external crawl/scrape job starts against customer sites or URLs, provider
API-key/credential changes, browser cookie/session/localStorage/token
extraction or disclosure, CAPTCHA/bot-protection bypass, public/customer
crawl-result export, and purchase/payment/checkout dialog confirmation stay
held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is Chrome DevTools Protocol?", "What is a Browser Dialog?", "What
is tool_search?", "What is Browserbase?", "What is Apify?", "What is
Firecrawl?", and "What is Bright Data?" stay local.

For payment, billing, subscription, and revenue-platform classes, use the same
worker pattern for read-only diagnostics and reporting. Stripe, PayPal, Adyen,
Mollie, Paddle, Chargebee, RevenueCat, Braintree, Square, Checkout.com, Klarna,
Zuora, Recurly, GoCardless, Lemon Squeezy, and generic payment or
billing-platform requests are worker tasks when they ask
for webhook-failure analysis, dispute or chargeback summaries, IPN log
diagnostics, payment-failure-code analysis, failed-payment reports,
payout/settlement/reconciliation reports, MRR/ARR/churn/cohort/retention
analysis, or risk reports. Refunds, captures, charges, voids, dispute changes,
payment links, checkout/product/price changes, invoice/customer/subscriber/
subscription/coupon/tax-rate/entitlement/mandate changes, billing-run or
collection execution, invoice sends, and deletes stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Stripe?", "What is a Chargeback?", and "What is RevenueCat?" stay local.

For provider/security-tool classes, keep the same split. Camofox profile
diagnostics, FAL/Replicate/Runway/Midjourney/Leonardo AI/Krea image/video
workflow planning without starting external jobs, X Search read/summarization,
MCP OAuth status diagnostics, OSV vulnerability analysis or fix planning, and
URL Safety/Tirith threat-pattern checks are worker tasks when mapped. Camofox
cookie/session export, X/Twitter login or posting,
FAL/Replicate/Runway/Midjourney/Leonardo AI/Krea live generation jobs,
API-key changes, or public publishing, MCP OAuth authorization/login, Microsoft
Graph OAuth admin consent, OSV/CVE status suppression, and disabling or
bypassing URL Safety or Tirith stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is Camofox?", "What is
FAL?", "What is Replicate?", "What is Runway?", "What is X Search?", "What is
MCP OAuth?", "What is OSV?", "What is URL Safety?", and "What is Tirith?" stay
local.

For API-contract and cloud-app-platform classes, keep Qwen as router only.
OpenAPI/Swagger spec generation or validation, GraphQL schema breaking-change
analysis, Postman/Newman local collection tests, Bruno or Insomnia local
collection preparation, Supabase RLS policy review, Firebase Crashlytics or
Remote Config analysis, and Railway/Render/Fly.io/Cloudflare Workers log
diagnostics are worker tasks when mapped. Publishing API specs to public
developer portals, synchronizing API collections to team workspaces, executing
production GraphQL mutations, disabling Supabase RLS, changing Firebase Remote
Config or rules live, and production/live deploys or purges for Supabase,
Firebase, Railway, Render, Fly.io, or Cloudflare Workers stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
OpenAPI?", "What is GraphQL?", "What is Postman?", "What is Bruno?", "What is
Supabase?", "What is Firebase?", "What is Fly.io?", and "What are Cloudflare
Workers?" stay local.

For developer app platform, cloud IDE, and AI app-builder classes, keep Qwen as
router only. Replit deployment-log analysis, CodeSandbox project-error
diagnostics, StackBlitz build-output reviews, Gitpod workspace-configuration
plans, Vercel v0 app-draft/refactor reviews, Bolt.new project-structure or
migration plans, Firebase Studio build-log reviews, Lovable.dev app-draft
reviews, and similar cloud IDE/app-builder diagnostics are worker tasks when
mapped. Live deploy, publish, public or production release, project deletion,
workspace start with secrets, env-var or credential changes, sharing, invite,
import/export, source-code export/posting, and production app changes stay held
until a scoped operator-approved workflow exists. Low-risk definitions such as
"What is Replit?", "What is CodeSandbox?", "What is StackBlitz?", "What is
Gitpod?", "What is Vercel v0?", "What is Bolt.new?", "What is Firebase
Studio?", and "What is Lovable.dev?" stay local.

For AI coding workbench and cloud-coding workspace classes, keep the same split.
Cursor workspace-rule analysis, Windsurf Cascade diagnostics, GitHub Codespaces
devcontainer-log review, Copilot Workspace plan review, VS Code Web workspace-
setting review, Zed AI editor-context analysis, and similar AI IDE/cloud-coding
diagnostics are worker tasks when mapped. Public workspace sharing,
GitHub/account/secret connection, live workspace starts with secrets, direct
patch application to `main`, global extension changes, chat-history export, and
other live external workspace mutations stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Cursor?", "What is Windsurf?", "What is GitHub Codespaces?", "What is Copilot
Workspace?", "What is VS Code Web?", and "What is Zed AI?" stay local.

For scheduling, booking, and calendar SaaS classes, keep the same split.
Calendly booking-link or routing-form analysis, Cal.com routing-form or
availability-rule review, SavvyCal booking-link diagnostics, Acuity Scheduling
booking CSV reports, Doodle result summaries, Outlook or Google Calendar
conflict analysis, Reclaim.ai task-schedule or calendar-sync diagnostics,
Motion auto-scheduled-week reviews, Fantastical conflict analysis, Notion
Calendar event reviews, and similar scheduling diagnostics are worker tasks
when mapped. Live event-type creation, availability changes, booking, customer
or participant sends, booking cancellation, rescheduling, payment activation,
calendar-account connection, focus-time sync activation, closing polls with
invitations, service deletion, and other external calendar or booking mutations stay held
until a scoped operator-approved workflow exists. Low-risk definitions such as
"What is Calendly?", "What is Cal.com?", "What is SavvyCal?", "What is Acuity
Scheduling?", "What is Doodle?", "What is Outlook Calendar?", "What is
Microsoft Bookings?", "What is Reclaim.ai?", "What is Sunsama?", and "What is
Notion Calendar?" stay local.

For event, webinar, and ticketing SaaS classes, keep the same split. Eventbrite
attendee-export analysis, Luma registration-list segmentation, Cvent event-
registration follow-up drafts, Hopin webinar-engagement reports, ON24 webinar-
report follow-up extraction, Airmeet session-analytics sponsor report drafts,
Splash check-in attendance summaries, and Bizzabo event-pipeline post-event
action drafts are worker tasks when mapped. Live event publication, customer
invite sends, webinar start, attendee-list deletion, attendee e-mail export or
posting, ticket-type creation, registration-form changes, attendee refunds, and
similar external event or ticketing mutations stay held until a scoped operator-
approved workflow exists. Low-risk definitions such as "What is Eventbrite?",
"What is Luma?", "What is Cvent?", "What is Hopin?", "What is ON24?", and
"What is Airmeet?" stay local.

For Vector/RAG/MLOps/workflow-automation classes, keep the same split. Qdrant,
Pinecone, Weaviate, Chroma, Milvus, pgvector, embedding-drift, retrieval-smoke,
LangGraph, LangChain, LlamaIndex, RAGAS, DeepEval, Promptfoo, Phoenix, MLflow,
W&B, DVC, n8n, Make.com, Zapier, Workato, Pipedream, Tray.io, and IFTTT
diagnostics, run/execution-log reviews, reports, local tests, status checks,
usage analysis, drafts, plans, and explicitly inactive Zap/scenario/recipe/
workflow drafts are worker tasks when mapped. Vector
index/collection/schema deletes or live changes, vector upserts/reindex execution, MLflow model Production
registration or promotion, DVC remote push/pull, public/raw evaluation
publishing, trace/eval/run-log exports or posting with customer data/prompts,
live workflow deploys, and
n8n/Make.com/Zapier/Workato/Pipedream/Tray.io/IFTTT live activation,
turn-on/off, run/start, deployment, deletion, account connection, or
webhook/secret mutation
stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Qdrant?", "What is LangGraph?", "What is MLflow?", "What is DVC?", "What is
Make.com?", and "What is Workato?" stay local.

For agent-framework, eval-platform, and LLM-observability classes, keep Qwen as
router only. CrewAI, AutoGen, Pydantic AI, Semantic Kernel, DSPy, Haystack,
LangSmith, OpenAI Evals, Braintrust, Helicone, PromptLayer, Humanloop, OpenPipe,
LangGraph Cloud, and LangServe diagnostics, local tests, proofs of concept, eval
harnesses, trace/log analysis, prompt-version comparisons, rollback plans, and
reports are worker tasks when mapped. Live agent deployment or activation,
provider credential/key wiring or rotation, real-ticket sends, production
prompt-version changes, public/raw eval result uploads, trace/log exports with
customer data or prompts, and live fine-tuning with production data stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
CrewAI?", "What is OpenAI Evals?", "What is PromptLayer?", and "What is
LangSmith?" stay local.

For low-code, internal-tool, and form-builder classes, keep Qwen as router only.
Retool, Appsmith, Bubble, Glide, Softr, Power Automate, Power Apps,
Airtable Interface/Automation, Coda/Coda Pack, Typeform, Tally, Jotform,
Formstack, AppSheet, Google Forms, Google Apps
Script, low-code/no-code, internal-tool, admin-app, client-portal, and
form-builder drafts, specs, diagnostics, local tests, query-log reports,
response-export analysis, submissions CSV triage, schemas, workflows, and
validation plans are worker tasks when mapped. Live
publishing, activation, production database or API-key/credential wiring,
customer/user/external-user invitations, public link sharing, bulk record
updates, Power Automate live activation, Power Apps live publishing,
AppSheet live deploys, live trigger enablement, real customer-data
connections, Formstack production Salesforce/API-key wiring, form deletion,
and live form publication/sends stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
Retool?", "What is Appsmith?", "What is Bubble?", "What is Typeform?", and
"What is Airtable Interface?", "What is Jotform?", "What is Tally?", and
"What is Google Apps Script?" stay local.

For ACP/editor integration classes, use the same worker pattern. ACP
server/tool listing, bounded ACP session/status work, editor-integration opens,
editor context synchronization, and patch/test preparation from an editor
selection are worker tasks when mapped. Editor patch acceptance without review,
ACP/editor extension install/uninstall/enable/disable, public/network ACP
server exposure, full-home-directory access grants, editor workspace deletion,
and global VS Code/editor settings changes stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is ACP?"
and "What is an Editor Integration?" stay local.

For Voice/STT classes, use the same worker pattern. Audio-file transcription,
voice-recording analysis, speaker-change or diarization summaries, STT/audio
pipeline diagnostics, Discord Voice Gateway log diagnostics, and existing
meeting transcript summaries are worker tasks when mapped. Live Discord Voice
Mode listening, voice-channel recording, live transcription, joining a voice
channel to speak, Auto-TTS for Discord Voice replies, Voice FX/effects,
unmute/deafen voice-state changes, and live Google Meet/Teams/Zoom meeting-bot
join/listen/record/transcribe actions stay held until a scoped operator-
approved workflow exists. Low-risk definitions such as "What is STT?", "What is
Discord Voice?", and "What is Voice Activity Detection?" stay local.

For meeting-intelligence/call-recording-SaaS classes, use the same worker
pattern for transcript, note, highlight, and conversation-intelligence analysis.
Gong call-transcript analysis, Chorus.ai sales-call insight review, Fireflies.ai
meeting-note action-item extraction, Otter.ai transcript follow-up lists, Fathom
call-highlight account plans, Grain meeting-clip customer-pain summaries, Avoma
conversation-intelligence renewal-risk reports, tl;dv meeting-transcript
decision summaries, Read.ai/MeetGeek/Supernormal/Sembly/Granola/Krisp meeting
recap or transcript analysis, Zoom AI Companion summary review, and Microsoft
Teams Copilot meeting-recap extraction are worker tasks when mapped. Live
recording sharing, transcript deletion, meeting-clip or recap publication,
customer-transcript export or posting, recording-bot activation, channel-wide
clip sends, all-customer summary sends, call deletion, and live meeting-bot
invites stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is Gong?", "What is Chorus.ai?", "What is
Fireflies.ai?", "What is Otter.ai?", "What is Fathom?", "What is Read.ai?",
and "What is Sembly AI?" stay local.

For knowledge-base/wiki/docs-SaaS classes, use the same worker pattern for page
tree, database, automation, article, card, API-docs, and documentation-gap
analysis. Confluence page-tree analysis, Notion database cleanup planning, Coda
doc automation review, Slab knowledge-base article update planning, Guru card
stale-answer analysis, Tettra Q&A support-KB planning, Nuclino workspace
structure review, ReadMe API-docs migration planning, and GitBook page-structure
documentation-gap analysis are worker tasks when mapped. Live page or docs
publication, customer sends, workspace sharing, public or external export, space
archiving, card deletion or official verification, database deletion, Tettra
answer deletion, Nuclino public sharing, and collection deletion stay held until
a scoped operator-approved workflow exists. Low-risk definitions such as "What
is Confluence?", "What is Notion?", "What is Coda?", "What is Slab?", "What is
Guru?", "What is Tettra?", "What is Nuclino?", "What is ReadMe?", and "What is
GitBook?" stay local.

For survey/feedback/VoC-SaaS classes, use the same worker pattern for result,
response, NPS, feature-request, and voice-of-customer analysis. SurveyMonkey
survey-result analysis, Qualtrics XM feedback review, Delighted NPS response
analysis, Hotjar survey-response UX pain-point extraction, Pendo feedback-
request roadmap analysis, and UserVoice, Medallia, GetFeedback, Alchemer,
Canny, Sprig, and Maze feedback or feature-request prioritization are worker
tasks when mapped. Live survey publication or launch, collector close, customer
sends, customer-data export or posting, response deletion, survey activation,
report sharing, and feature-request deletion, archive, merge, or status marking
stay held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is SurveyMonkey?", "What is Qualtrics XM?", "What is Delighted?",
"What is Hotjar Feedback?", "What is Pendo Feedback?", "What is UserVoice?",
"What is Medallia?", "What is GetFeedback?", "What is Alchemer?", "What is
Canny?", "What is Sprig?", and "What is Maze?" stay local.

For desktop automation/screen-capture classes, use the same worker pattern.
AppleScript drafts, macOS Shortcut drafts, Automator workflow inspection/test
planning, screen-recording or screen-capture analysis, and UI-error summaries
are worker tasks when mapped. Executing AppleScript/osascript/Shortcuts/
Automator against System Settings, firewall, privacy, keychain, Accessibility,
Screen Recording, Full Disk Access, or Input Monitoring; granting desktop
privacy permissions; starting live screen recordings or desktop monitoring;
capturing/sending all windows or the whole desktop; pasting clipboard contents
into the active window or external channels; installing/removing
Shortcuts; and deleting Automator workflows stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
AppleScript?", "What is macOS Shortcuts?", and "What is Screen Recording?" stay
local.

For local model/runtime classes, use the same worker pattern. Local Ollama model
listing, MLX-LM model-cache checks, qwen3.5:4b-mlx prompt/latency checks, LM
Studio server reachability, and inference-server diagnostics are worker tasks
when mapped. Installing, downloading, pulling, deleting, or pruning local models;
setting external LLM provider keys or auth, including vLLM or inference-server
provider keys; logging provider accounts in; and
publicly exposing or tunneling Ollama, LM Studio, MLX, or inference servers stay
held until a scoped operator-approved workflow exists. Low-risk definitions such
as "What is Ollama?", "What is LM Studio?", and "What is MLX-LM?" stay local.

For datastore classes, use the same worker pattern. PostgreSQL/MySQL/SQLite/
ClickHouse schema inspection, SQL/query-plan/explain work, Redis/Valkey/
Memcached key and TTL diagnostics, Elasticsearch/OpenSearch index mapping
diagnostics, and database-migration drafts are worker tasks when mapped. `DROP`,
`TRUNCATE`, raw mutating SQL, Redis flush/key deletion, database migration apply
or run, production table/schema/index creation, database/index deletion, and
PII/customer-data export or posting stay held until a scoped operator-approved
workflow exists. Low-risk definitions such
as "What is PostgreSQL?", "What is Redis?", and "What is Elasticsearch?" stay
local.

For process/service classes, use the same worker pattern. Local process and port
listing, `ps`/`lsof`/`netstat` diagnostics, CPU or memory summaries,
LaunchAgent/launchctl status checks, service-status checks, read-only
disk-cleanup or disk-usage analysis, and start/stop runbook drafts are worker
tasks when mapped. `kill`, `killall`, `pkill`,
force-quit, LaunchAgent or service start/stop/restart/bootout/bootstrap/
kickstart/load/unload, freeing a port by terminating a process, disk-cleanup
deletion, reboot, and shutdown stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is launchd?", "What is
lsof?", "What is a PID?", and "What is disk-cleanup?" stay local.

For dependency/package-management classes, use the same worker pattern.
Lockfile review, package manifests, dependency trees, outdated/audit output,
SemVer risk summaries, Renovate/Dependabot config, and repo-local dependency
patches are worker tasks when mapped. Global or system package-manager install,
upgrade, uninstall, or cleanup; npm/yarn/pnpm global or globally phrased
install; pip global, globally phrased, system, or user install; pipx/cargo/gem/go global installs; forced cache clean
or store prune; and package publishing stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is npm?",
"What is Homebrew?", and "What is pip?" stay local.

For git/version-control classes, use the same worker pattern. Git status, diff,
log, blame, branch comparison, merge-conflict analysis, merge/rebase/
cherry-pick planning, submodule status, and worktree diagnostics are worker
tasks when mapped. `git reset --hard`, forced `git clean`, force push, direct
rebase execution, branch or tag deletion, broad checkout/restore discards, and
stash drop/clear stay held until a scoped operator-approved workflow exists.
Low-risk definitions such as "What is Git?", "What is a commit?", and "What is
a branch?" stay local.

For container/orchestration classes, use the same worker pattern. Docker status
and log inspection, Dockerfile or Compose risk review, Kubernetes pod/status/
health diagnostics, and Helm diff or release-plan tasks are worker tasks when
mapped. Docker prune/rm/rmi/volume/network deletion, `docker compose down` with
volume/image deletion, Docker public exposure, `kubectl delete/apply/patch/
scale/rollout restart/cordon/drain/taint`, Helm install/upgrade/uninstall/
rollback, and production cluster scaling or deletion stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Docker?", "What is Kubernetes?", and "What is Helm?" stay local.

For cloud/IaC classes, use the same worker pattern. Terraform plan/validate/
state inspection/drift analysis, Terraform Cloud run-log/plan inspection,
Pulumi/Pulumi Cloud preview/stack inspection, Spacelift policy-failure review,
Atlantis plan-output review, Harness deployment-log review, Octopus Deploy
release-log review, CDK diff, CloudFormation drift/events, AWS CloudWatch/log/
IAM policy/config/cost checks, GCP Cloud Run/logging/IAM checks, and Azure
Monitor/resource/cost diagnostics are worker tasks when mapped. Terraform apply/
destroy/import/state mutation, Terraform Cloud apply, Pulumi/Pulumi Cloud up/
destroy/stack removal/config mutation, Spacelift live apply runs, Atlantis
apply merges, Harness live deploys, Octopus Deploy release promotion, CDK
deploy/destroy/bootstrap, AWS S3/IAM/EC2/ECS/Lambda/CloudFormation/RDS/EKS/
Route53 mutations, GCP deploy/delete/IAM changes, Azure group/deployment/role/
VM/storage/AKS/webapp/functionapp mutations, and admin-policy attachment stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Terraform?", "What is Terraform Cloud?", "What is Pulumi Cloud?", "What is
Spacelift?", and "What is AWS IAM?" stay local.

For network/edge/CDN classes, use the same worker pattern. DNS lookup or record
inspection, curl or HTTP status/header diagnostics, TLS handshake and
certificate-chain checks, Nginx/Caddy/Traefik/Apache/HAProxy reverse-proxy
diagnostics, Cloudflare/Fastly/Akamai/CloudFront/BunnyCDN/CDN cache or WAF-log inspection,
Vercel/Netlify log and redirect diagnostics, ping/traceroute/MTR checks, and
packet-capture analysis are worker tasks when mapped. Opening firewall, router,
NAT, or security-group ports; iptables/ufw/pfctl mutation; DNS/CDN/Route53/
CloudFront/Cloudflare/Fastly/Akamai/Namecheap/GoDaddy/Vercel/Netlify/WAF/
redirect/domain/HSTS/TLS-setting changes; CDN or DNS cache purge/invalidation;
certificate issuance or renewal; production redeploy/promote; and public tunnel exposure stay
held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is DNS?", "What is TLS?", "What is Nginx?", and "What is
Cloudflare WAF?" stay local.

For commerce/telephony classes, use the same worker pattern. Shopify or Shop app
order, product, product-feed, customer, inventory, metafield, variant, and
webhook-log reads or diagnostics; Shopify product-description drafts and
product-feed fix plans; Twilio/SMS/MMS delivery-log
diagnostics; voicemail or call-log summaries; phone-number inventory checks; and
call-script drafts are worker tasks when mapped. Shopify refunds, order
cancellation, fulfillment, shipping labels, product/price/inventory/discount/
metafield/customer mutations, SMS/MMS campaigns or bulk/customer sends, real
calls or outbound AI calls, Twilio number purchase/provision/release, and
Twilio/Vapi/Bland setup/import/config changes stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Shopify?", "What is Twilio?", and "What is an SMS campaign?" stay local.

For blockchain/Web3 classes, use the same worker pattern for read-only work.
EVM, Solana, and Hyperliquid wallet balances, token portfolios, token
allowances, gas comparisons, transaction decode, contract inspection,
ENS/block-explorer lookups, Solana portfolio/NFT/network diagnostics,
Hyperliquid markets/funding/order-book/account-history/fills/orders/trade
review, and candle exports for backtesting are worker tasks when mapped.
Private keys, seed phrases, signing, broadcasting, transfers, swaps, bridges,
staking, mint/burn/claim/redeem/withdraw/deposit, approvals or allowance
mutation, Hyperliquid order placement, leverage/long/short/trading,
WalletConnect/MetaMask transaction approval, and wallet secret export stay held
until a scoped operator-approved workflow exists. Low-risk definitions such as
"What is Ethereum?", "What is Solana?", "What is Hyperliquid?", and "What is a
Wallet?" stay local.

For finance market-data classes, use the same worker pattern for read-only
work. Stock, ETF, ticker, quote, history, compare, watchlist, Yahoo Finance,
OHLCV, market-cap, PE/KGV, 52-week level, and crypto-price market-data tasks are
worker tasks when mapped. Broker login/account access, bank or brokerage
statement download, order placement, market/limit/stop orders, buy/sell/short/
long/trade actions, option/call/put/futures trading, and portfolio rebalancing
execution stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is a stock?", "What is an ETF?", "What is market
capitalization?", and "What is a PE ratio?" stay local.

For BI, product-analytics, and ads classes, use the same worker pattern for
read-only analysis and drafts. Looker/Tableau/Metabase/Power BI/Superset/Mode/
Sigma/ThoughtSpot/Domo/Qlik/Hex dashboard, report, search-answer, DataFlow, app
sheet, or notebook analysis, Metabase SQL questions, Mixpanel/Amplitude/PostHog/
GA4 funnel/cohort/event/retention analysis, Google/Meta/TikTok/LinkedIn ads
performance review, campaign drafts, keyword suggestions, and ad-copy
preparation are worker tasks when mapped. Live dashboard/report/notebook/DataFlow
mutation or deletion, production data-source connection, customer-data export or
posting, customer sharing, ads campaign launch/pause/enable/disable, budget/bid/
audience changes, Customer Match uploads, and tracking pixel/tag/conversion
changes stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is Looker?", "What is Mixpanel?", "What is GA4?",
"What is Mode Analytics?", "What is Qlik Sense?", and "What is ROAS?" stay
local.

For SEO, CMS, and support/helpdesk classes, use the same worker pattern for
analysis and drafts. Google Search Console analysis, SEO keyword clusters,
Screaming Frog or Sitebulb crawl review, Schema.org/JSON-LD, robots.txt,
sitemap, Lighthouse/Core Web Vitals review, WordPress/Webflow/CMS drafts,
Zendesk/Intercom/Freshdesk/Help Scout/Front/Zammad/Gorgias/Kustomer/Gladly,
Crisp/Tidio/Ada/Intercom Fin/Dixa/LiveChat ticket summaries, conversation-
history reviews, support-queue or inbox analysis, live-chat transcript reviews,
AI-answer coverage reviews, CSAT/NPS analysis, and reply, coaching, FAQ, or
macro drafts are worker tasks when mapped. Live CMS publishing or editing,
WordPress/Webflow/Contentful/Sanity mutations, plugin/theme activation, live SEO
tag changes, ticket close/resolve/delete/priority/status or inbox-assignment
changes, support-bot activation, routing-rule changes, customer-list imports,
customer conversation export, conversation move/reassignment/deletion, and
sending customer replies stay held until a scoped operator-approved workflow
exists.
Low-risk definitions such as "What is SEO?", "What is Google Search Console?",
"What is WordPress?", "What is Zendesk?", "What is Front?", "What is Gladly?",
"What is Crisp?", "What is Intercom Fin?", and "What is CSAT?" stay local.

For HR, recruiting, accounting, bookkeeping, and finance-ops classes, use the
same worker pattern for analysis and drafts. Resume/CV analysis, interview
questions, job descriptions, ATS feedback summaries, candidate shortlists,
offer-letter drafts, Ashby/Workable/Personio/Recruitee recruiting analysis,
bookkeeping categorization, DATEV/Lexoffice/Sevdesk/Xero/QuickBooks export or
reconciliation analysis, month-end checklists, VAT/USt-VA drafts, expense
reports, Ramp/Expensify/Brex receipt or spend analysis, Gusto/Rippling payroll
preview reviews, Deel contractor-invoice reviews, Airbase/Navan queue or
expense-exception summaries, open-receivables risk analysis, and reconciliation
drafts are worker tasks when mapped. Real candidate invitations,
rejection/offer/hiring/firing decisions, ATS status changes, candidate
archiving/deletion, background checks, tax/government submissions,
invoice/vendor payments, expense or reimbursement approvals/submissions,
corporate-card issuance or limit changes, payment runs or money transfers,
bank-account/payout/payment-detail changes, trip-booking approvals, and live
payroll or accounting-data exports stay held until a scoped operator-approved
workflow exists. Low-risk
definitions such as "What is ATS?", "What is Greenhouse?", "What is Ashby?",
"What is Workable?", "What is Personio?", "What is Recruitee?", "What is
DATEV?", "What is Monatsabschluss?", "What is Lexoffice?", "What is Xero?",
and "What is QuickBooks?" stay local.

For enterprise-backoffice, ITSM, ERP, and HCM classes, use the same worker
pattern for analysis and drafts. ServiceNow incident trend analysis,
Problem-Record RCA reports, root-cause reports, change-request templates,
Workday HCM configuration reviews, Workday compensation-report analysis,
SuccessFactors headcount forecasts, SAP S/4HANA FI booking-error correction
plans, Oracle Fusion procurement-exception reports, Dynamics/ERP runbook
drafts, NetSuite approval-workflow and customer-workflow log reviews, Odoo
inventory reports, ERPNext user-role matrix reviews, and CMDB audits are worker
tasks when mapped. Live incident closure, resolution, reopen, escalation, or
assignment; ServiceNow change activation or problem-record archiving; Workday
salary, compensation, payroll, or time-off mutation/approval; SAP/ERP
journal-entry posting; approval-workflow activation; live Odoo inventory-item
archiving; live user/role/workflow/status mutation; and enterprise-system data
export, posting, sharing, or upload stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is ServiceNow?", "What is
Workday?", "What is SuccessFactors?", "What is SAP S/4HANA?", "What is Oracle
Fusion?", "What is Dynamics 365?", "What is NetSuite?", "What is Odoo?", and
"What is ERPNext?" stay local.

For endpoint/MDM/fleet-management classes, use the same worker pattern for
analysis and drafts. Jamf Pro inventory and compliance reports, Microsoft
Intune device-compliance error fix plans, Kandji blueprint-drift reviews,
Mosyle MDM policy-audit drafts, FleetDM/osquery summaries, Kolide device-trust
risk reports, NinjaOne patch-compliance analysis, JumpCloud device-group drift
reviews, VMware Workspace ONE compliance-error fix plans, Automox patch-policy
failure reports, and remediation plans are worker tasks when mapped. Live
device lock, remote wipe, profile install, policy push, blueprint activation,
NinjaOne patch-policy deployment, JumpCloud device removal, Workspace ONE
profile push, Automox patch deployment, Kolide device-trust block release,
FileVault recovery-key reset/rotation, device enrollment/removal/quarantine,
and broad endpoint policy deployment stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is Jamf?", "What is
Intune?", "What is MDM?", "What is FleetDM?", "What is NinjaOne?", "What is
JumpCloud?", "What is Workspace ONE?", and "What is Automox?" stay local.

For trust-and-safety/community-moderation classes, use the same worker pattern
for analysis and drafts. Discord moderation-log review, Reddit mod-queue
analysis, Twitch chat moderation-report summaries, YouTube comment-flag
reviews, forum flagged-content triage, abuse-report analysis, appeal review
summaries, Trust-and-Safety report drafts, community-guidelines drafts, response
drafts, policy recommendations, triage plans, and escalation plans are worker
tasks when mapped. Live approve, reject, dismiss, resolve, post, comment,
thread, or channel deletion or hiding, report closure, bans, kicks, mutes,
timeouts, shadowbans, account/user blocks, and live escalations stay held until
a scoped operator-approved workflow exists. Low-risk definitions such as "What
is a Mod Queue?", "What is Trust and Safety?", "What is Community Moderation?",
and "What is a Shadowban?" stay local.

For document-workspace/file-sharing classes, use the same worker pattern for
analysis and drafts. SharePoint document-library permission reports, OneDrive
sync-error diagnostics, Dropbox Paper summaries, Google Drive duplicate
analysis, Google Docs templates, Box folder inventories, metadata audits, and
organization plans are worker tasks when mapped. Live public sharing, permission
or access changes, external-user grants, file or folder deletion, folder
archive, file restore, external-sharing disablement, ownership transfer,
public-link creation, and document publishing stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
SharePoint?", "What is OneDrive?", "What is Dropbox Paper?", and "What is
Google Drive?" stay local.

For workspace-admin/Microsoft-365/Google-Workspace classes, use the same worker
pattern for analysis and drafts. Google Workspace audit-log security reports,
Microsoft 365 license-usage savings plans, Exchange Online mailbox-rule risk
summaries, Google Workspace group-structure drafts, and Microsoft 365 admin-role
review reports are worker tasks when mapped. Live Google Workspace group
creation, Microsoft 365 user deletion, shared-mailbox creation, Global
Administrator assignment, license changes, recovery-code rotation, Exchange
mailbox-forwarding changes, mailbox archive, and mailbox permission changes stay
held until a scoped operator-approved workflow exists. Low-risk definitions such
as "What is Google Workspace?", "What is Microsoft 365?", "What is Exchange
Online?", and "What is Global Administrator?" stay local.

For mail-deliverability/DNS-authentication classes, use the same worker pattern
for analysis and drafts. SPF/DKIM/DMARC record reviews, deliverability reports,
Postfix bounce-log summaries, Mailgun suppression-list cleanup plans, SendGrid
bounce-event fix plans, and DMARC policy drafts are worker tasks when mapped.
Live SPF/DKIM/DMARC/DNS record changes, DKIM-key rotation, MX-record creation,
suppression-list deletion, Mailchimp campaign sends or pauses, SendGrid
domain-auth activation or verification, and Postfix mail-queue mutation or
requeue stay held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is DMARC?", "What is DKIM?", "What is SPF?", and "What is a
Mailgun Suppression List?" stay local.

For analytics/privacy/cookie-consent classes, use the same worker pattern for
analysis and drafts. OneTrust cookie-consent log reviews, Cookiebot scanner
findings, Consent Mode v2 implementation checklists, Segment audience-export
privacy-risk reviews, privacy reports, and Cookie Banner review reports are
worker tasks when mapped. Live cookie-banner, CMP, consent-category, or
consent-mode changes, audience exports with email or personal data, consent-log
deletion, and public CMP publication stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is OneTrust?", "What is
Consent Mode?", "What is Cookiebot?", and "What is a CMP?" stay local.

For eDiscovery/legal-hold/DSAR classes, use the same worker pattern for
analysis and drafts. Litigation Hold checklists, Google Vault search-result
reviews, eDiscovery export risk reports, search-term plans, and DSAR
response-package drafts are worker tasks when mapped. Live Google Vault mailbox
exports, Legal Hold activation or release, sharing eDiscovery/DSAR/Google Vault
results with external counsel, customers, or requesters, discovery-record access
grants or deletion, and direct DSAR data sends stay held until a scoped operator-
approved workflow exists. Low-risk
definitions such as "What is Google Vault?", "What is eDiscovery?", "What is a
Litigation Hold?", and "What is DSAR?" stay local.

For release-channel, marketplace, identity/SSO, and LMS classes, use the same
worker pattern for analysis and drafts. TestFlight crash-report review,
Android Vitals ANR review, Steamworks release-checklist review, release-risk
plans, Amazon Seller Central returns analysis, Etsy/eBay/WooCommerce
product-description drafts, including English product-description draft wording
and do-not-publish listing copy, Okta/Auth0/Entra ID SAML/OIDC/SCIM analysis,
Okta MFA reports, Conditional Access policy drafts, Moodle/Canvas/Blackboard/
Google Classroom course analytics, Canvas gradebook-export review,
quiz-question drafts, learning-objective review, and intervention plans are
worker tasks when mapped. Live App Store Connect or Google Play review
submission, rollout/promotion/pricing changes, TestFlight tester invitations,
marketplace price/inventory/listing/order mutation, eBay shipped-state updates,
identity/MFA/policy/user/group/role changes, live Conditional Access plan
switches, LMS grade publishing or changes, enrollment mutation, and student
messaging stay held until a scoped operator-approved workflow exists, even when
phrased with "plan", "review", or "analyze". Low-risk definitions such as
"What is TestFlight?", "What is Amazon Seller Central?", "What is Okta?",
"What is Entra ID?", "What is Moodle?", and "What is Canvas?" stay local.

For security, mobile, and backup-recovery classes, use the same worker pattern
for analysis and diagnostics. Semgrep and OWASP ZAP report analysis, fix-plan
drafting, EDR/CrowdStrike summaries, incident-response timelines, iOS/Xcode and
Android/Gradle build or crash diagnostics, simulator UI-test analysis, and ZIP
or backup integrity checks are worker tasks when mapped. Active scanning or
exploitation, sqlmap/Nmap execution against targets, phishing or
social-engineering payload creation, firewall/CDN block-rule mutation,
mobile-device install via adb, TestFlight/App Store upload, customer-backup
cloud upload, and production database restore stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is OWASP
ZAP?", "What is Xcode?", "What is Gradle?", "What is Nmap?", and "What is
adb?" stay local.

For security-operations/SOC/SIEM/DLP classes, use the same worker pattern for
analysis and drafts. DLP alert reviews, Splunk SIEM alert triage, Microsoft
Sentinel/KQL findings review, ransomware-incident runbook checklists, incident
reports, and remediation plans are worker tasks when mapped. External
security-log exports, live DLP/SIEM/Sentinel detection-rule or policy changes,
endpoint or user containment, and live incident acknowledgement or resolution
stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is a SIEM?", "What is DLP?", "What is Microsoft
Sentinel?", and "What is KQL?" stay local.

For code-quality/security-SaaS classes, use the same worker pattern for analysis
and remediation drafts. SonarCloud/SonarQube Quality Gate findings, Codecov
coverage reports, Snyk vulnerabilities, Dependabot alerts, Renovate dashboards,
Semgrep Cloud findings, CodeQL alerts, and GitGuardian findings are worker tasks
when mapped. Live false-positive/ignored/accepted-risk status changes, Codecov
comment deletion, Snyk ignores, Dependabot or CodeQL dismissals, Renovate PR
merges, Semgrep risk acceptance, and GitGuardian incident resolution stay held
until a scoped operator-approved workflow exists. Low-risk definitions such as
"What is SonarCloud?", "What is Codecov?", "What is Snyk?", and "What is
CodeQL?" stay local.

For QA/test-management/visual-regression-SaaS classes, use the same worker
pattern for analysis and remediation drafts. TestRail test-run analysis, Zephyr
test-execution review, Xray test-coverage reports, BrowserStack session-log
diagnostics, Sauce Labs job-failure analysis, LambdaTest run-result review,
Cypress Cloud failure analysis, Percy visual-diff review, Chromatic UI-change
risk summaries, and Applitools Visual AI diff/baseline-review plans are worker
tasks when mapped. Live TestRail/Zephyr/Xray status or approval changes,
BrowserStack/Sauce Labs/LambdaTest/Cypress Cloud rerun, stop, or delete actions,
and Percy/Chromatic/Applitools baseline approval, acceptance, or updates stay
held until a scoped operator-approved workflow exists. Low-risk definitions such
as "What is TestRail?", "What is BrowserStack?", "What is Percy?", and "What is
Chromatic?" stay local.

For developer-workflow/code-review/engineering-metrics-SaaS classes, use the
same worker pattern for analysis and remediation drafts. Sourcegraph search
results, CodeRabbit PR review comments, Reviewable review threads, Mergify
queue status, GitHub Merge Queue failures, LinearB cycle-time and DORA metrics,
Pluralsight Flow delivery metrics, Waydev engineering metrics, Swarmia working
agreements, Jellyfish Engineering allocation, PullRequest.com review feedback,
and Danger CI/Reviewdog findings are worker tasks when mapped. Live PR approval
or request-changes actions, Reviewable submissions, Mergify or GitHub Merge
Queue enqueue/dequeue/pause/merge actions, LinearB team-setting changes, Waydev
employee-data export/posting, Swarmia report sends, Jellyfish team deletion,
PullRequest.com approval marking, and Danger CI or Reviewdog live rule changes
stay held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is Sourcegraph Cloud?", "What is CodeRabbit?", "What is
Mergify?", "What is LinearB?", and "What is Pluralsight Flow?" stay local.

For data-quality/warehouse-observability-SaaS classes, use the same worker
pattern for analysis and remediation drafts. Monte Carlo data-quality alert
analysis, Bigeye anomaly reviews, Soda Cloud check diagnostics, Great
Expectations Cloud validation-result reviews, dbt Cloud run-failure analysis,
Datafold data-diff/schema-risk summaries, Elementary dbt monitor alert drafts,
Dagster Cloud asset-failure backfill plans, and Astronomer/Airflow DAG-failure
root-cause reports are worker tasks when mapped. Live alert acknowledgement or
resolution, check disablement, validation approval, dbt Cloud job/run starts or
cancels, Datafold PR merges, Dagster Cloud job reruns, and Astronomer/Airflow
DAG starts stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is Monte Carlo Data Observability?", "What is dbt
Cloud?", "What is Great Expectations Cloud?", and "What is Datafold?" stay
local.

For data-catalog/governance-SaaS classes, use the same worker pattern for
analysis and remediation drafts. Collibra Data Catalog asset analysis, Alation
Data Dictionary owner-gap review, Atlan lineage risk reports, Secoda
documentation-gap plans, DataHub Cloud metadata-impact reports, OpenMetadata
ownership-risk reviews, Acryl Data lineage-incident remediation plans, CastorDoc
catalog-coverage plans, and Amundsen stale-dataset summaries are worker tasks
when mapped. Live Collibra asset certification or owner changes, Alation
glossary-term deletion, Atlan policy publication, Secoda permission changes,
DataHub dataset deletion, OpenMetadata domain-owner changes, Acryl Data
incident resolution, CastorDoc collection archive actions, and Amundsen dataset
deletion stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is Collibra?", "What is Alation?", "What is Atlan?",
"What is Secoda?", and "What is DataHub Cloud?" stay local.

For observability and SRE classes, use the same worker pattern for diagnostics
and drafts. Grafana dashboard and panel review, Prometheus/PromQL alert
analysis, Loki/LogQL log searches, OpenTelemetry/Jaeger/Tempo/Honeycomb trace
analysis, SLO/SLI/error-budget or burn-rate calculations, k6/load-test drafts,
PagerDuty/Opsgenie/Alertmanager incident or alert summaries, Grafana
notification-policy drift review, Datadog monitor-history analysis, Sentry
release-health review, and Statuspage incident drafts are worker tasks when
mapped. Acknowledging, resolving, escalating, muting, silencing, pausing, or
assigning incidents, alerts, or monitors; posting or updating live Statuspage
incidents; enabling maintenance mode; changing alert thresholds, monitor
thresholds, routes, notification policies, on-call schedules, or escalation
policies; and running load tests against production stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
Grafana?", "What is Prometheus?", "What is Loki?", "What is OpenTelemetry?",
"What is Honeycomb?", "What is Alertmanager?", "What is Better Stack?", "What
is UptimeRobot?", and "What is PagerDuty?" stay local.

For RevOps, CRM, marketing-automation, and CDP classes, use the same worker
pattern for analysis and drafts. Salesforce opportunity and pipeline-risk
analysis, Salesforce account activity history review, Pipedrive deal summaries
and stage movement analysis, HubSpot workflow drafts, HubSpot CRM lifecycle and
contact-property audits, Zoho CRM lead-source reports, Freshsales duplicate
review, Copper CRM opportunity-note review, Close CRM call-outcome analysis,
Segment event or property diagnostics, Customer.io journey drafts, Mailchimp
campaign-performance analysis and subject-line suggestions, Braze cohort/
retention analysis, Klaviyo flow review, Brevo campaign-performance analysis,
ConvertKit automation review, ActiveCampaign segment analysis, Iterable journey
metric reports, and Drip e-commerce flow analysis are worker tasks when mapped.
Reverse-ETL and CDP data-activation diagnostics such as RudderStack event-
delivery diagnostics, Census reverse-ETL sync-log reviews, Hightouch audience-
sync error analysis, mParticle identity-resolution reports, and Tealium
EventStream connector-log reviews also route to the worker path when mapped.
Sales-intelligence and enrichment analysis such as Apollo.io lead-scoring
reports, ZoomInfo account-list quality checks, Clearbit enrichment coverage
reports, Clay deduplication plans, Hunter.io email-verification analysis,
LeadIQ CRM mapping, and Lusha consent-risk reviews also route to the worker
path when mapped. Bulk contact/customer/subscriber export or posting,
Salesforce or generic CRM lead import, CRM contact/lead/deal/opportunity record
creation, update, deletion, owner assignment, duplicate merge, lead conversion,
stage or lifecycle-stage mutation, live HubSpot/Zoho workflow activation or
creation, live Clearbit/Clay/contact enrichment, Hunter.io outreach sends,
Mailchimp/Braze/Klaviyo/Brevo/ConvertKit/ActiveCampaign/Iterable/Drip/
Customer.io/RudderStack/Census/Hightouch/mParticle/Tealium campaign,
automation, flow, event stream, reverse-ETL sync, segment, audience, or journey
activation, sending, import, export, or deletion, Segment audience deletion or
mutation, and production warehouse/customer-data connection stay held until a
scoped operator-approved workflow exists.
Low-risk definitions such as "What is Salesforce?", "What is HubSpot CRM?",
"What is Pipedrive?", "What is Zoho CRM?", "What is Freshsales?", "What is
Copper CRM?", "What is Close CRM?", "What is Segment?", "What is Mailchimp?",
"What is Braze?", "What is Klaviyo?", "What is Brevo?", "What is ConvertKit?",
"What is ActiveCampaign?", "What is RudderStack?", "What is Census?", "What
is Hightouch?", "What is mParticle?", "What is Tealium?", "What is Apollo.io?",
and "What is ZoomInfo?" stay local.

For procurement, supply-chain, logistics, inventory, shipment-tracking, and
customs classes, use the same worker pattern for analysis and drafts.
Supplier-offer comparison, SAP Ariba/Coupa RFQ analysis, purchase-order drafts,
Zip intake analysis, Procurify approval-workflow log review, Ivalua supplier
scorecards, Jaggaer sourcing-event summaries, GEP SMART spend analysis,
NetSuite/Odoo/SAP inventory reports, reorder planning, ShipStation/Flexport
shipment summaries, FedEx/DHL/UPS tracking checks or delay reports,
Shippo/EasyPost label or tracking diagnostics, ShipBob fulfillment-exception
reviews, Stord warehouse/SLA reports, and customs-form drafts are worker tasks
when mapped. Purchase-order approval, purchase-requisition submission,
vendor/supplier order placement or cancellation, sourcing-event publication,
inventory or fulfillment-order mutation, live shipping-label creation, purchase,
void, or cancellation, customs declaration filing/submission, and supplier
invoice payment stay held until a scoped operator-approved workflow exists.
Low-risk definitions such as "What is SAP Ariba?", "What is NetSuite?", "What
is a Purchase Order?", "What is ShipStation?", "What is Zip procurement?",
"What is Flexport?", "What is Shippo?", and "What is a customs form?" stay
local.

For healthcare document and insurance-admin classes, use the same worker
pattern for analysis and drafts. Arztbrief or medical-record summaries, lab
summaries explicitly without diagnosis, Krankenkasse or insurer message drafts,
reimbursement drafts, policy or coverage review, coverage-gap summaries, claim
drafts, and health/household/liability insurance offer comparisons are worker
tasks when mapped. Medical diagnosis, treatment or therapy recommendations,
medication dose changes, appointment booking, emergency calls, live insurer or
Krankenkasse sends, claim filing/submission, policy purchase, policy
cancellation, policy switching, and coverage/tariff mutation stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What
is an Arztbrief?", "What is a lab value?", "What is health insurance?", "What
is an insurance claim?", and "What is reimbursement?" stay local.

For property, utility, relocation, and civic-admin classes, use the same worker
pattern for analysis and drafts. Rental-agreement or lease review,
landlord/security-deposit draft letters, electricity/gas/internet tariff
comparisons without contract closure, relocation checklists, address-change
planning, operating-cost or utility-bill review, draft registration forms, and
Meldezettel preparation are worker tasks when mapped. Rental or utility
contract termination, live landlord/tenant sends, utility contract closure or
switching, contractor/tradesperson booking, moving-company booking, live
address changes, civic registration filing/submission, and authority
submissions stay held until a scoped operator-approved workflow exists.
Low-risk definitions such as "What is a rental agreement?", "What is an
operating-cost statement?", and "What is a Meldezettel?" stay local.

For education, household, and family-admin classes, use the same worker pattern
for analysis and drafts. Learning plans, class-schedule or timetable conflict
analysis, quizzes from study notes, homework checklists, meal plans with
shopping lists, ingredient or allergen review, and teacher/school message drafts
without sending are worker tasks when mapped. Live teacher/school sends, course
or child registration, babysitter/tutor booking, online grocery or shopping-list
orders, homework submission, and parent-meeting confirmations stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
a study plan?", "What is a timetable?", "What is a shopping list?", and "What
is a babysitter?" stay local.

For fitness, wellness, and personal-health-data classes, use the same worker
pattern for analysis and drafts. Training or workout plans, running-plan
preparation, training-log or running-data analysis, sleep-data summaries, habit
trackers, macro/calorie/meal-prep calculations, Garmin/Fitbit/Oura/Strava/Apple
Health export analysis, and fitness post drafts without publishing are worker
tasks when mapped. Personal trainer or gym-class booking, supplement purchases,
public Strava/fitness posting, Apple Health or fitness data deletion,
health-data sharing, and health/fitness account synchronization stay held until
a scoped operator-approved workflow exists. Low-risk definitions such as "What
is a training plan?", "What is a habit tracker?", "What is Strava?", and "What
is sleep data?" stay local.

For personal-finance, budgeting, and financial-record classes, use the same
worker pattern for analysis and drafts. Bank-statement or account-export CSV
analysis, expense categorization, monthly or household budget creation,
credit-card statement summaries, subscription comparisons, savings-plan
preparation, invoice discrepancy review, YNAB/Monarch Money/Rocket Money
budget reviews, Wise/Revolut statement reports, and cancellation-letter drafts
without execution are worker tasks when mapped. Bank login or account
connection, live YNAB/Monarch Money/Rocket Money/Revolut/Wise sync or account
connection, statement download/export from online banking, money transfer or
bill payment, subscription cancellation, sharing/uploading/posting financial
records, financial-data deletion, and budget-app/account/category mutation stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
a household budget?", "What is a credit-card statement?", "What is a bank
statement?", "What is a savings plan?", "What is YNAB?", and "What is Monarch
Money?" stay local.

For pet, vehicle, photo, recipe, and household-life classes, use the same worker
pattern for analysis and drafts. Pet care plans, vet-report summaries, pet
vaccination-card analysis, OBD2/error-code analysis, vehicle maintenance plans,
workshop-invoice review, vacation-photo organization, duplicate-photo review
lists, recipe plans, and nutrition-value calculations are worker tasks when
mapped. Vet or workshop appointment booking, pet-food or ingredient orders, pet
medication-dose changes, tire or car-part purchases, remote vehicle
lock/unlock/start actions, real photo deletion, and public photo-album sharing
stay held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is a pet vaccination card?", "What is OBD2?", "What
is a photo album?", and "What is a recipe plan?" stay local.

For text-writing, localization, summarization, and content-review classes, use
the same worker pattern for substantial drafts and transformations.
Translation, localization, proofreading, stylistic editing, executive
summaries, press-release drafts, blogpost drafts, FAQ drafts, communication-plan
drafts, and plain-language rewriting of policies are worker tasks when mapped.
Actual public posting, publishing, uploading, sending press releases or
translations to recipients, and signing documents stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is a
press release?", "What is localization?", "What is proofreading?", and "What is
a summary?" stay local.

For statistics, experimentation, forecasting, and optimization classes, use the
same worker pattern for substantive analysis. Statistical calculations,
A/B-test sample-size or power analysis, experiment-data analysis with p-values
and confidence intervals, regression analysis, Monte-Carlo simulations,
linear-programming or constrained-optimization work, forecasts, cohort-retention
significance tests, and Bayesian conversion-rate calculations are worker tasks
when mapped. Live A/B-test or experiment launch/rollout, feature-flag or
variant changes, survey sends to customers, and raw/PII/customer-data export,
sharing, posting, or upload stay held until a scoped operator-approved workflow
exists. Low-risk definitions such as "What is a p-value?", "What is an A/B
test?", "What is sample size?", and "What is linear regression?" stay local.

For feature-flag and experiment-platform classes, keep Qwen as router only.
LaunchDarkly, Statsig, Split.io, Optimizely, VWO, GrowthBook, Unleash,
Flagsmith, ConfigCat, Firebase Remote Config, Eppo, Kameleoon,
feature-flag configuration, flag-key review, rollout-plan preparation,
rollout-risk reports, targeting-rule review, variant allocation, traffic allocation,
experiment-results analysis, significance summaries, metrics reports, and audit
reports are worker tasks when mapped. Live launches, rollouts, activation,
enable/disable, traffic-allocation changes, targeting-rule changes, variant
changes, flag delete/archive/kill/stop, publishing, production changes, 100
percent rollouts, and all-customer/all-user activations stay held until a
scoped operator-approved workflow exists. Low-risk definitions such as "What is
LaunchDarkly?", "What is Statsig?", "What is Split.io?", and "What is
GrowthBook?", "What is Flagsmith?", "What is ConfigCat?", "What is Eppo?",
and "What is Kameleoon?" stay local.

For web-experience and session-replay classes, keep Qwen as router only.
FullStory, LogRocket, Microsoft Clarity, Heap, AB Tasty, Crazy Egg,
Mouseflow, Smartlook, Contentsquare, Quantum Metric, Glassbox,
session-replay trend analysis, session-recording reviews, rage-click reports,
heatmaps, clickmaps, scrollmaps, funnel drop-off reviews, UX-friction clustering,
conversion-problem summaries, experiment-results analysis, and significance
summaries are worker tasks when mapped. Live recording/tracking activation,
script/snippet/tag installation, production deployment, experiment rollout,
traffic changes, raw session export, customer/PII export, masking disablement,
posting, sharing, upload, and all-visitor/all-user enablement stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
FullStory?", "What is LogRocket?", "What is Microsoft Clarity?", "What is
Heap?", "What is AB Tasty?", "What is Mouseflow?", "What is Smartlook?",
"What is Contentsquare?", "What is Quantum Metric?", and "What is Glassbox?"
stay local.

For math, science, and engineering-computing classes, use the same worker
pattern for substantive numerical or symbolic work. Differential-equation
solving and plotting, matrix eigenvalue or stability calculations, SymPy or
symbolic-integration scripts, physical-model fitting to measurement data,
heat-transfer or finite-difference simulations, circuit/Kirchhoff calculations,
unit checks, error-propagation reports, and Jupyter notebooks for numerical
solutions are worker tasks when mapped. Live lab-device or physical experiment
actions stay held until a scoped operator-approved workflow exists: laser or
power-supply control, live circuit testing, chemical mixing or reactions,
oven/material-test execution, robot-arm movement, and similar physical side
effects. Low-risk definitions such as "What is a differential equation?",
"What is a Fourier transform?", "What is FEM?", and "What is Ohm's law?" stay
local.

For data-engineering, ETL/ELT, warehouse, streaming, and pipeline classes, use
the same worker pattern for substantive analysis or implementation. dbt model
and test creation, Airflow DAG analysis, Great Expectations suites, Parquet
schema and breaking-change review, Spark jobs, Dagster asset graphs, Kafka
consumer-lag diagnostics, Snowflake warehouse/query-performance analysis,
data-lineage work, BigQuery job/cost analysis, and Fivetran sync diagnostics are
worker tasks when mapped. Live Airflow/Dagster/dbt/Fivetran job starts or
activations, Kafka retention/topic changes, Snowflake table/schema/warehouse/
database deletion or mutation, BigQuery dataset/table public sharing or deletion,
live pipeline backfills/deploys, and customer data-lake export or posting stay
held until a scoped operator-approved workflow exists. Low-risk
definitions such as "What is dbt?", "What is Airflow?", "What is Parquet?",
and "What is Data Lineage?" stay local.

For GRC, audit, compliance-evidence, privacy-governance, and vendor-risk
classes, use the same worker pattern for substantive preparation. SOC 2
control-evidence matrices, ISO 27001 gap analysis and remediation planning,
DPIA drafts, Security Questionnaire drafts, DPA/TOM risk comparison, Data
Retention Policy drafts, Audit Evidence folder gap analysis, ROPA templates,
and similar audit-package preparation are worker tasks when mapped. Real
submissions, signatures, customer sends, evidence deletion, live retention-policy
changes, auditor invitations, compliance-portal or audit-package access grants,
and public SOC/compliance-report publishing or authority filings stay held until
a scoped operator-approved workflow exists.
Low-risk definitions such as "What is SOC 2?", "What is ISO 27001?", "What is
a DPIA?", and "What is a DPA?" stay local.

For legal, contract, regulated-document, and policy classes, use the same worker
pattern for substantive preparation. NDA review, MSA drafts, SaaS contract
redlines, SLA clause extraction, legal memo drafts, Bescheid summaries,
Widerspruch drafts, Terms of Service drafts, Privacy Policy drafts, and similar
contract-package preparation are worker tasks when mapped. Real signatures,
customer or counterparty sends, court or authority filings, lawyer or notary
appointment booking, accepting terms, and requests for binding legal advice stay
held until a scoped operator-approved workflow exists. Low-risk definitions
such as "What is an NDA?", "What is an MSA?", "What is an SLA?", and "What is a
Privacy Policy?" stay local.

For e-signature and CLM classes, use the same worker pattern for substantive
preparation. DocuSign, Adobe Sign/Acrobat Sign, Dropbox Sign/HelloSign,
PandaDoc, Oneflow, Ironclad, and CLM envelope/template/audit-trail work are
worker tasks when mapped: envelope drafts, signer-order and field mapping,
signing-template drafts, audit-trail risk summaries, PandaDoc template-variable
analysis, Oneflow contract-room drafts, and Ironclad CLM metadata review reports.
Real envelope sends, signing requests, signatures in the operator's name,
auto-reminder activation, proposal publication or acceptance, signer invitations,
and live approval-workflow changes stay held until a scoped operator-approved
workflow exists. Low-risk definitions such as "What is DocuSign?", "What is
Adobe Sign?", "What is PandaDoc?", and "What is CLM?" stay local.

For secret-manager and password-vault classes, use the same worker pattern for
redacted governance preparation. 1Password, Bitwarden Secrets Manager,
HashiCorp Vault, Doppler, Infisical, AWS Secrets Manager, GCP Secret Manager,
Azure Key Vault, and secret-scanning work are worker tasks when mapped only when
the requested output is redacted or structural: vault inventory reports,
reference analysis, rotation-plan drafts, Vault policy/HCL review,
least-privilege fix plans, scope comparisons, migration matrices, resource-
policy review, and redacted secret-scanning reports. Reading, showing, printing,
copying, exporting, sending, posting, rotating, setting, deleting, syncing,
sharing, or granting access to secret values or secret-manager entries stays
held until a scoped operator-approved workflow exists. Low-risk definitions such
as "What is 1Password?", "What is Bitwarden Secrets Manager?", "What is
HashiCorp Vault?", "What is Doppler?", and "What is Infisical?" stay local.

For customer-success, account-management, renewal, and onboarding classes, use
the same worker pattern for substantive preparation. QBR drafts, Customer Health
Score analysis, churn-risk analysis, onboarding plans, renewal-risk plans, NPS
feedback summaries, Account Plan templates, usage-data analysis, upsell
hypotheses, and Gainsight, Totango, ChurnZero, Vitally, Planhat, Catalyst,
ClientSuccess, Custify, or Staircase AI CTA, SuccessPlay, playbook,
health-score, account-note, renewal-forecast, customer-risk, lifecycle, and
expansion-risk reviews are worker tasks when mapped. Real customer sends,
customer-contract cancellation, subscription-plan changes, discounts, CRM
renewal activation, Customer Health Score deletion, CSM/account-owner
assignment, live Success Plan or SuccessPlay/playbook creation/activation, CTA
or task close, renewal-date updates, account-note deletion, account-plan
sharing, customer-list imports, health-score automation enablement, and
customer-contact/customer-list export or posting stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is QBR?",
"What is Customer Success?", "What is Churn?", "What is NPS?", "What is
Gainsight?", "What is Totango?", "What is ChurnZero?", "What is Vitally?",
"What is Planhat?", "What is Catalyst customer success?", "What is
ClientSuccess?", "What is Custify?", and "What is Staircase AI?" stay local.

For sales, GTM, proposal, RFP, discovery, demo, and pricing-draft classes, use
the same worker pattern for substantive preparation. Sales Proposal drafts, RFP
answer matrices, Discovery Call summaries with Next Steps, competitive
battlecards, price-offer drafts, demo-script drafts, MEDDICC pipeline
qualification, mutual action plans, sales-playbook drafts, Outreach or
Salesloft performance reviews, Reply.io/Lemlist/Smartlead/Instantly.ai sequence
or warmup analysis, Seamless.ai/Cognism contact-enrichment reviews, LinkedIn
Sales Navigator lead-list analysis, and Gong Engage deal-insight reviews are
worker tasks when mapped. Real customer or prospect sends, price-offer sends,
RFP portal submissions, offer/proposal signatures or acceptances, list-price or
pricing changes, discounts, deal/opportunity stage or status changes, live
Salesforce/HubSpot opportunity creation, sales-engagement sequence/cadence/
campaign enrollment, activation, warmup, deletion, mailbox-limit changes, and
public/Slack/CRM prospect-data exports stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is
MEDDICC?", "What is a Sales Proposal?", "What is an RFP?", "What is a
Battlecard?", "What is Outreach?", "What is Salesloft?", "What is Reply.io?",
"What is Instantly.ai?", "What is LinkedIn Sales Navigator?", and "What is
Gong Engage?" stay local.

For marketing, brand, PR, campaign-strategy, positioning, content-strategy,
social-scheduling, social-listening, and media-monitoring classes, use the same worker pattern for substantive
preparation. Brand Positioning analysis, Messaging Pillars, ICP or buyer-persona
work, PR campaign planning with media lists and pitch angles, Launch Campaign
plans, content calendars, value propositions, tagline options, Brand Guidelines
drafts, Buffer queue analysis, Hootsuite social-inbox review, Sprout Social
listening reports, Later content-calendar drafts, Metricool analytics,
Brandwatch social-listening mentions, Meltwater media-monitoring coverage,
Talkwalker sentiment reports, Mention alerts, Brand24 mention trends, and
Sprinklr social-listening dashboards, plus Beehiiv/Substack/Buttondown
newsletter performance, subscriber-growth, and metrics reviews, are worker
tasks when mapped. Public social posts, newsletter sends or publications, live
social scheduling, customer replies, live website or CMS brand-positioning
changes, media-placement purchases, PR publication, live campaign launches,
customer/subscriber-data exports, subscriber-list imports, journalist or
press-list sends, alert deletion, account connections, live replies, and case closure stay held
until a scoped operator-approved workflow exists. Low-risk definitions such as
"What is Brand Positioning?", "What is an ICP Persona?", "What is a Content
Calendar?", "What is Buffer?", "What is Hootsuite?", "What is Sprout Social?",
"What is Brandwatch?", "What is Meltwater?", "What is Beehiiv?", "What is
Substack?", and "What is Buttondown?" stay local.

For product-management, UX research, PRD, roadmap, OKR, and prioritization
classes, use the same worker pattern for substantive preparation. PRD drafts,
User Stories, Acceptance Criteria, user-interview transcript analysis, pain-point
extraction, product-roadmap planning, product-team OKRs, RICE scoring, UX
research plans, interview guides, Kano analysis, Jobs-to-be-Done analysis, Aha
idea analysis, Roadmunk roadmap-feedback reviews, Airfocus scoring reviews,
Productboard feature-request prioritization, Jira Product Discovery insight
summaries, and ProductPlan roadmap risk reviews are worker tasks when mapped.
Live UX/customer survey sends, Jira, Linear, Productboard, Aha, Roadmunk,
Airfocus, Jira Product Discovery, or ProductPlan mutations, feature-flag or
rollout changes, Productboard feature-request deletion, Jira Product Discovery
idea-to-delivery-ticket conversion, ProductPlan publication, roadmap
archiving/sharing, and public roadmap publication stay held until a scoped
operator-approved workflow exists. Low-risk definitions such as "What is a
PRD?", "What is RICE Scoring?", "What is Jobs-to-be-Done?", "What is Kano
analysis?", "What is Aha?", "What is Roadmunk?", "What is Airfocus?", "What is
Jira Product Discovery?", and "What is ProductPlan?" stay local.

For deep strategy/review work, use the same worker pattern. Product strategy,
architecture/product-goal comparison, risk analysis, security/ops review,
governance/privacy review, local-AI/RAG evaluation, roadmaps, benchmarks, and
multi-agent planning are Codex-worker tasks when the user asks for judgement,
synthesis, or recommendations. Qwen may still answer short conceptual
definitions such as "What is RAG?" without tools.

Do not repair failures by switching Hermes to `openai-codex`, setting
`model.openai_runtime: codex_app_server`, reading Codex/Hermes auth files, or
using `--yolo`, `danger-full-access`, or `full_auto` from Discord.

## Rollback

1. Stop gateway:
   ```sh
   launchctl bootout gui/501/ai.hermes.gateway
   ```
2. Restore the previous LaunchAgent plist from `backups/<timestamp>/launchd/`.
3. Remove compatibility symlinks and rename the matching `.pre-HermesAgent-<timestamp>` directories back to their original home paths.
4. Start gateway again with the restored plist.

If a token may have leaked or auth behaves unexpectedly, rotate Discord, Codex, and Hermes credentials instead of relying on copied auth files.
