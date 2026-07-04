"""Deterministic Discord intake orchestration for the local Codex target.

The orchestrator is intentionally deterministic. Discord is only the UI/event
source; ordinary chat is handled by fixed gateway responses, and concrete
code/repo/build/debug/plan work is sent through the explicit Codex CLI worker
path.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from gateway.config import Platform
from gateway.session import SessionSource

logger = logging.getLogger(__name__)


ROUTE_ANSWER_LOCAL = "answer_local"
ROUTE_ASK_CLARIFICATION = "ask_clarification"
ROUTE_DELEGATE_CODEX = "delegate_codex"
ROUTE_DISCORD_ACTION = "discord_action"
ROUTE_DISCORD_FILE_UPLOAD = "discord_file_upload"
ROUTE_DIRECT_RESPONSE = "direct_response"
ROUTE_HOLD_FOR_HUMAN = "hold_for_human"
ROUTE_IGNORE = "ignore"
ROUTE_SELF_REPAIR = "self_repair"
ROUTER_CONFIG_KEY = "codex_orchestrator"
LEGACY_ROUTER_CONFIG_KEY = "qwen_codex_router"
DISCORD_AGENT_FALLBACK_CONFIG_KEY = "discord_agent_fallback"
OPERATOR_WORKBENCH_VALIDATION_CONFIG_KEY = "operator_workbench_validation"
DEFAULT_EXPECTED_MARKER_PREFIX = "HERMES_CODEX"
DEFAULT_TIMEOUT_SECONDS = 600
DEFAULT_OPERATOR_WORKBENCH_VALIDATION_TIMEOUT_SECONDS = 45
MAX_ROUTER_TASK_CHARS = 1150
MAX_DELEGATE_RECOVERY_TASK_CHARS = 1050
ROUTER_TRUNCATION_NOTICE = "\n[truncated by Hermes router]"
DISCORD_SAFE_UPLOAD_MAX_BYTES = 8 * 1024 * 1024
ARTIFACT_REGISTRY_FILENAME = "codex-orchestrator-artifacts.json"
ARTIFACT_REGISTRY_MAX_SESSIONS = 100
ARTIFACT_REGISTRY_MAX_ARTIFACTS_PER_SESSION = 24
ARTIFACT_REGISTRY_TTL_SECONDS = 7 * 24 * 60 * 60
PROJECT_HOME = Path(__file__).resolve().parents[4]
PROJECT_LEDGER_PATH = PROJECT_HOME / ".codex" / "active-goal" / "ledger.md"
DEFAULT_OPERATOR_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_OPERATOR_WORKBENCH_VALIDATOR = PROJECT_HOME / "scripts" / "operator_workbench_validate.py"
DEFAULT_LLM_WIKI_COMPILE = PROJECT_HOME / "scripts" / "operator_llm_wiki_compile.py"
DEFAULT_LOCAL_AI_RESEARCH_BRIEF = PROJECT_HOME / "scripts" / "operator_local_ai_research_brief.py"
DEFAULT_CONTENT_DRAFT_PACK = PROJECT_HOME / "scripts" / "operator_content_draft_pack.py"
DEFAULT_VIDEO_CONTENT_AUTOPILOT = PROJECT_HOME / "scripts" / "operator_video_content_autopilot.py"
DEFAULT_SUPPORT_DRAFT = PROJECT_HOME / "scripts" / "operator_support_draft.py"
DEFAULT_MARKETING_SPECIALIST_DRAFT = PROJECT_HOME / "scripts" / "operator_marketing_specialist_draft.py"
DEFAULT_MARKETING_TEAM_RUN_BUILDER = PROJECT_HOME / "scripts" / "operator_marketing_team_run.py"
DEFAULT_MARKETING_TEAM_STATUS = PROJECT_HOME / "scripts" / "operator_marketing_team_status.py"
DEFAULT_MARKETING_DAILY_BRIEF = PROJECT_HOME / "scripts" / "operator_marketing_daily_brief.py"
DEFAULT_MARKETING_MISSION_CONTROL = PROJECT_HOME / "scripts" / "operator_solo_operator_mission_control.py"
DEFAULT_MARKETING_WORKDAY = PROJECT_HOME / "scripts" / "operator_solo_operator_workday.py"
DEFAULT_MARKETING_AGENTIC_CYCLE = PROJECT_HOME / "scripts" / "operator_marketing_agentic_cycle.py"
DEFAULT_GODMODE_RUNNER = PROJECT_HOME / "scripts" / "operator_godmode.py"
DEFAULT_MARKETING_TEAM_ITERATION = PROJECT_HOME / "scripts" / "operator_marketing_team_iteration.py"
DEFAULT_MARKETING_APPROVAL_PACK = PROJECT_HOME / "scripts" / "operator_marketing_approval_pack.py"
DEFAULT_DISCORD_AGENT_MEMBERS_MANIFEST = PROJECT_HOME / "config" / "hermes-discord-agent-members.json"
DEFAULT_DISCORD_AGENT_PROFILES_ROOT = PROJECT_HOME / "runtime" / "hermes" / "profiles"
ORCHESTRATOR_TOOL_NAME = "codex_orchestrator"
LEGACY_ORCHESTRATOR_TOOL_NAME = "qwen_codex_router"

STATE_RECEIVED = "RECEIVED"
STATE_CLASSIFIED = "CLASSIFIED"
STATE_NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
STATE_QUEUED = "QUEUED"
STATE_RUNNING = "RUNNING"
STATE_WAITING_ON_CODEX = "WAITING_ON_CODEX"
STATE_VERIFYING = "VERIFYING"
STATE_REVIEWING = "REVIEWING"
STATE_COMPLETED = "COMPLETED"
STATE_BLOCKED = "BLOCKED"
STATE_FAILED_RECOVERABLE = "FAILED_RECOVERABLE"
STATE_FAILED_FINAL = "FAILED_FINAL"

STATE_BY_ROUTE = {
    ROUTE_ANSWER_LOCAL: STATE_COMPLETED,
    ROUTE_ASK_CLARIFICATION: STATE_NEEDS_CONFIRMATION,
    ROUTE_DELEGATE_CODEX: STATE_WAITING_ON_CODEX,
    ROUTE_DISCORD_ACTION: STATE_NEEDS_CONFIRMATION,
    ROUTE_DISCORD_FILE_UPLOAD: STATE_RUNNING,
    ROUTE_DIRECT_RESPONSE: STATE_COMPLETED,
    ROUTE_HOLD_FOR_HUMAN: STATE_BLOCKED,
    ROUTE_IGNORE: STATE_COMPLETED,
    ROUTE_SELF_REPAIR: STATE_NEEDS_CONFIRMATION,
}

_TRUTHY = {"1", "true", "yes", "y", "on"}
_FALSY = {"0", "false", "no", "n", "off"}

_SAFE_EXPLAIN_HINTS = re.compile(
    r"^\s*(hi|hallo|hey|servus|danke|thanks|thank you|was ist|was sind|"
    r"what is|what are|"
    r"wie heisst|wie heißt|was bedeutet|erklaere|erkläre|define|kurz:|"
    r"gib mir eine kurze definition|nenne)\b",
    re.IGNORECASE,
)
_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(was ist|was sind|what is|what are|was bedeutet|was heisst|"
    r"was heißt|wie heisst|wie heißt|define|gib mir eine kurze definition|"
    r"nenne)\b",
    re.IGNORECASE,
)
_PLUGIN_PROVIDER_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|what is|what are|was bedeutet|was heisst|"
    r"was heißt|wie heisst|wie heißt|define|gib mir eine kurze definition|"
    r"nenne)\b.{0,120}\b"
    r"(?:spotify connect|photon spectrum|microsoft graph subscription|"
    r"graph subscription|teams pipeline subscription|disk[- ]?cleanup|"
    r"camofox|fal(?:\.ai)?|x[-_ ]?search|mcp oauth|osv|url[- ]?safety|"
    r"tirith|threat patterns?)\b",
    re.IGNORECASE,
)
_AMBIGUOUS_HINTS = re.compile(
    r"^\s*(mach das|mach es|kannst du das|kannst du es|bitte setz das|"
    r"pruef mal den fehler|prüf mal den fehler|das geht nicht|"
    r"nimm das andere repo|optimier die sache|mach den letzten stand|"
    r"warum ist das kaputt|bitte starte den naechsten schritt|"
    r"mach weiter|fix das|was soll ich als naechstes tun|"
    r"was soll ich als nächstes tun|kuemmere dich um .+|kümmere dich um .+|"
    r"bitte kuemmere dich um .+|bitte kümmere dich um .+)\s*[.!?]*$",
    re.IGNORECASE,
)
_NO_TEXT_ATTACHMENT_PLACEHOLDER_RE = re.compile(
    r"^\s*(?:"
    r"\(The user sent a message with no text content\)"
    r"|\[(?:User sent an image|User sent audio|User sent a video|User sent a file):[^\]]+\]"
    r")\s*$",
    re.IGNORECASE,
)
_PROJECT_STATUS_RECALL_HINTS = re.compile(
    r"\b("
    r"abnahmestand|abnahme[- ]?stand|letzte[rn]? dokumentierte[rn]? stand|"
    r"letzte[rn]? stand|work[- ]?ledger|status aus dem ledger|"
    r"hermes[- ]?qwen|qwen/codex|qwen[- ]?codex|fixture[- ]?count|"
    r"acceptance|shadow eval|breite qwen/codex[- ]?suite|"
    r"was war .*stand|was ist .*stand"
    r")\b",
    re.IGNORECASE,
)
_DISCORD_TEST_THREAD_NAME_RE = re.compile(
    r"\b(hermes-live-abnahme-test[-_A-Za-z0-9]{0,80})\b",
    re.IGNORECASE,
)
_DISCORD_TEST_RESOURCE_NAME_RE = re.compile(
    r"\b(hermes-live-abnahme-test[-_A-Za-z0-9]{0,80})\b",
    re.IGNORECASE,
)
_DISCORD_CREATE_THREAD_HINTS = re.compile(
    r"\b(?:erstelle|create|lege|oeffne|öffne)\b.{0,120}\b(?:thread|test-thread)\b|"
    r"\b(?:thread|test-thread)\b.{0,120}\b(?:erstelle|create|anlegen|legen)\b",
    re.IGNORECASE,
)
_DISCORD_ARCHIVE_THREAD_HINTS = re.compile(
    r"\b(?:archiviere|archive|archivieren)\b.{0,120}\b(?:thread|test-thread|channel)\b|"
    r"\b(?:thread|test-thread)\b.{0,120}\b(?:archiviere|archive|archivieren)\b",
    re.IGNORECASE,
)
_DISCORD_CREATE_CATEGORY_HINTS = re.compile(
    r"\b(?:erstelle|create|lege|anlegen|mach)\b.{0,120}\b(?:kategorie|category)\b|"
    r"\b(?:kategorie|category)\b.{0,120}\b(?:erstelle|create|anlegen|legen|mach)\b",
    re.IGNORECASE,
)
_DISCORD_CREATE_TEXT_CHANNEL_HINTS = re.compile(
    r"\b(?:erstelle|create|lege|anlegen|mach)\b.{0,120}\b(?:text[- ]?channel|textkanal|channel|kanal)\b|"
    r"\b(?:text[- ]?channel|textkanal|channel|kanal)\b.{0,120}\b(?:erstelle|create|anlegen|legen|mach)\b",
    re.IGNORECASE,
)
_DISCORD_DELETE_CHANNEL_HINTS = re.compile(
    r"\b(?:loesche|lösche|delete|cleanup|raeume|räume)\b.{0,140}\b(?:text[- ]?channel|textkanal|channel|kanal|kategorie|category)\b|"
    r"\b(?:text[- ]?channel|textkanal|channel|kanal|kategorie|category)\b.{0,140}\b(?:loesche|lösche|delete|cleanup|raeume|räume)\b",
    re.IGNORECASE,
)
_NON_DISCORD_PLATFORM_HINTS = re.compile(
    r"\b(?:slack|mattermost|teams|microsoft teams|telegram|matrix)\b",
    re.IGNORECASE,
)
_DISCORD_CORE_ACTIONS = frozenset({"create_thread", "archive_thread"})
_DISCORD_ADMIN_ACTIONS = frozenset({"create_category", "create_text_channel", "delete_channel"})
_DISCORD_FILE_UPLOAD_HINTS = re.compile(
    r"(?=.*\b(?:lad(?:e)?|lade|upload(?:e|en)?|hochladen|sende|send|schick(?:e)?)\b)"
    r"(?=.*\b(?:datei|file|attachment|attachement|anhang)\b)"
    r"(?=.*\b(?:hoch|hier|hie|als|upload|attachment|attachement|anhang)\b)",
    re.IGNORECASE | re.DOTALL,
)
_DISCORD_UPLOAD_FILENAME_RE = re.compile(
    r"(?<![\w./-])([A-Za-z0-9][A-Za-z0-9._-]{0,140}\."
    r"(?:md|txt|log|json|ya?ml|csv|tsv|pdf|png|jpe?g|gif|webp|docx|xlsx|pptx|zip))"
    r"(?![\w./-])",
    re.IGNORECASE,
)
_SELF_REPAIR_HINTS = re.compile(
    r"\b("
    r"self[- ]?repair|selbst[- ]?(?:reparatur|verbesserung)|"
    r"repariere dich|verbessere dich|"
    r"fehlende[nr]? (?:capability|faehigkeit|fähigkeit)|"
    r"capability[- ]?gap|missing capability|"
    r"capability[- ]?(?:layer|registry)|repair[- ]?layer|"
    r"recovery[- ]?loop|reparatur[- ]?loop|"
    r"gateway neu starten und .*erneut versuchen|"
    r"urspruengliche anfrage .*erneut|ursprüngliche anfrage .*erneut"
    r")\b",
    re.IGNORECASE,
)
_SELF_REPAIR_FORBIDDEN_HINTS = re.compile(
    r"\b(openai[-_ ]?codex|codex[_-]?app[_-]?server|model\.openai_runtime|"
    r"model\.provider\s*:\s*codex)\b",
    re.IGNORECASE,
)
_SELF_REPAIR_ORIGINAL_REQUEST_RE = re.compile(
    r"(?:original(?:e|er|en)?\s*(?:anfrage|request)|retry(?:[- ]?request)?|"
    r"urspruengliche\s*anfrage|ursprüngliche\s*anfrage)\s*[:=\-]\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)
_MEDIA_INTENT_HINTS = re.compile(
    r"\b("
    r"analys(?:iere|is|e)|beschreib(?:e|ung)?|describe|"
    r"fasse|zusammen|summary|summarize|ocr|transkrib|transcribe|"
    r"lies|lese|read|extrahiere|extract|erkenn(?:e)?|identify|identifiziere|"
    r"was ist das|what is this|was zeigt|what does|"
    r"im anhang|den anhang|anhang|datei|file|bild|image|pdf|audio|video|"
    r"pruefe|prüfe|check|untersuche"
    r")\b",
    re.IGNORECASE,
)
_QUOTED_ABSOLUTE_PATH_RE = re.compile(r"`([^`]+)`|\"([^\"]+)\"|'([^']+)'")
_SIMPLE_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w:])(/[^\s`'\",;]+)")
_CODEX_TASK_HINTS = re.compile(
    r"\b("
    r"repo|repository|git|diff|branch|worktree|readme|claude\.md|agents\.md|"
    r"code|coding|patch|patche|implement|implementiere|fix|repariere|"
    r"debug|debugge|bug|stacktrace|traceback|root cause|ursache|"
    r"tests|test-suite|pytest|ruff|mypy|npm|pnpm|cargo|go test|build|"
    r"datei|file|folder|ordner|skript|script|yaml|config|migration|"
    r"gateway|adapter|route|flask|fastapi|tauri|typescript|python|"
    r"codeabschnitt|code snippet|diese funktion|diesen code|"
    r"plan|plane|planning|review|audit|agentic|verifier|smoke|"
    r"aendere|ändere|schreibe|erstelle|behebe|refactor|refactore|"
    r"launchd|service|terminal|shell|command|kommando"
    r")\b",
    re.IGNORECASE,
)
_HERMES_AUTOMATION_TASK_HINTS = re.compile(
    r"\b("
    r"erinner(?:e|ung|n)|reminder|cron(?:job)?|schedule|scheduled|"
    r"kalender|calendar|kalendereintrag|termin|todo|todos|aufgabe|task|ticket|"
    r"plane .*nachricht|terminiere|wiederkehrend|recurring|check-?in|"
    r"automation|automatis(?:iere|ierung)|watchdog|monitor(?:e|ing)?|"
    r"benachrichtig(?:e|ung)|notify|notification|statusmeldung|"
    r"cron jobs?|jobs? (?:auflisten|listen|liste|pausieren|fortsetzen|triggern)|"
    r"merke dir|memory zusammen|hermes memory|hermes notiz|"
    r"session-zusammenfassung|work-ledger|letzte[rn]? stand|offene punkte|"
    r"was haben wir (?:besprochen|entschieden)|fasse .*thread .*zusammen|"
    r"kanban|subagent|sub-agent|delegate_task|worker-task|worker task|"
    r"mcp|plugin|connector|dashboard|profile|slash command|slash-command|"
    r"antwortentwurf|moderationsentwurf|termint?vorschlag|urlaubsanfrage"
    r")\b",
    re.IGNORECASE,
)
_PRODUCTIVITY_TODO_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|drafts|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|zusammenfassung|fasse)\b)("
    r"\b(?:erstelle|create|lege|add|hinzufuege|hinzufüge|schliesse|schließe|"
    r"complete|abhaken|markiere|mark|loesche|lösche|delete|remove|teile|"
    r"share|sende|send|synchronisiere|sync|verbinde|connect)\b.{0,180}"
    r"\b(?:todoist|ticktick|things(?: 3)?|microsoft to do|ms to do|"
    r"omni ?focus|apple reminders?|apple erinnerungen?|sunsama|akiflow|"
    r"motion task(?:s)?|motion app|reminders? liste|to do liste|"
    r"task list|aufgabenliste)\b"
    r"|"
    r"\b(?:todoist|ticktick|things(?: 3)?|microsoft to do|ms to do|"
    r"omni ?focus|apple reminders?|apple erinnerungen?|sunsama|akiflow|"
    r"motion task(?:s)?|motion app|reminders? liste|to do liste|"
    r"task list|aufgabenliste)\b.{0,180}"
    r"\b(?:erstelle|create|lege|add|hinzufuegen|hinzufügen|schliessen|"
    r"schließen|complete|abhaken|markiere|mark|loesche|lösche|delete|"
    r"remove|teile|share|sende|send|synchronisiere|sync|verbinde|connect)\b"
    r")",
    re.IGNORECASE,
)
_PRODUCTIVITY_TODO_TASK_HINTS = re.compile(
    r"\b(?:analysiere|analyse|pruefe|prüfe|review|fasse|summary|"
    r"summari[sz]e|priorisiere|prioritize|erstelle|create|plane|plan|"
    r"gruppiere|group|kategorisiere|categorize)\b.{0,180}"
    r"\b(?:todoist|ticktick|things(?: 3)?|microsoft to do|ms to do|"
    r"omni ?focus|apple reminders?|apple erinnerungen?|sunsama|akiflow|"
    r"motion task(?:s)?|motion app|inbox tasks?|smart lists?|today liste|"
    r"forecast|weekly plan|wochenplan|time[- ]?block(?:s|ing)?|"
    r"focus[- ]?block(?:s)?|aufgabenliste|task list)\b"
    r"|"
    r"\b(?:todoist|ticktick|things(?: 3)?|microsoft to do|ms to do|"
    r"omni ?focus|apple reminders?|apple erinnerungen?|sunsama|akiflow|"
    r"motion task(?:s)?|motion app|inbox tasks?|smart lists?|today liste|"
    r"forecast|weekly plan|wochenplan|time[- ]?block(?:s|ing)?|"
    r"focus[- ]?block(?:s)?|aufgabenliste|task list)\b.{0,180}"
    r"\b(?:analyse|analysis|review|summary|prioritaetsvorschlaege|"
    r"prioritätsvorschläge|wochenplan|fokus[- ]?liste|review[- ]?plan|"
    r"einkaufskategorien|kontext|gruppen|kategorien)\b",
    re.IGNORECASE,
)
_ARTIFACT_DATA_TASK_HINTS = re.compile(
    r"\b("
    r"excel|xlsx|spreadsheet|tabelle|csv|tsv|datenanalyse|data analysis|"
    r"ausreisser|ausreißer|diagramm|chart|plot|grafik|"
    r"word dokument|docx|dokument|bericht|runbook|pdf(?:-datei)?|"
    r"powerpoint|pptx|praesentation|präsentation|folien|slides|slide deck|deck|"
    r"rechnung|invoice|umsatzsteuer|vertrag|contract|onboarding checkliste|"
    r"release notes?|release-notes?|changelog(?: eintrag)?|release paket|"
    r"package|installer|artefakt|artifact|"
    r"knowledge base|wissensbasis|rag|retrieval|embedding|vektor|"
    r"indexiere|indiziere|"
    r"github issue|gitlab issue|linear ticket|jira ticket|pull request|"
    r"merge request|github actions|ci logs?|workflow run|"
    r"pr-review|review-entwurf|review draft|kommentarentwurf|comment draft|"
    r"wandb report|w&b report|weights and biases report|evaluation report|"
    r"log analyse|log-analyse|logs? analys|analysiere .*logs?"
    r")\b",
    re.IGNORECASE,
)
_CURRENT_INFO_TASK_HINTS = re.compile(
    r"\b("
    r"aktuelle version|aktuellste version|neueste version|latest version|"
    r"latest release|release notes|changelog|breaking changes|"
    r"news|nachrichten|preis|price|kurs|aktienkurs|"
    r"wechselkurs|exchange rate|status page|incident|outage"
    r")\b",
    re.IGNORECASE,
)
_CURRENT_TEMPORAL_INFO_TASK_HINTS = re.compile(
    r"(?=.*\b(?:heute|today|yesterday|gestern)\b)"
    r"(?=.*\b(?:news|nachrichten|wetter|weather|passiert|los|"
    r"preis|price|kurs|aktienkurs|wechselkurs|exchange rate|"
    r"status page|incident|outage|release|version)\b)",
    re.IGNORECASE,
)
_AGENT_CAPABILITY_CHAT_HINTS = re.compile(
    r"\b(?:was|wobei|wie)\b.{0,90}\b(?:kannst du|can you)\b.{0,160}"
    r"\b(?:als hermes agent|hermes agent|fuer mich tun|für mich tun|helfen)\b"
    r"|"
    r"\b(?:kannst du|can you)\b.{0,160}"
    r"\b(?:als hermes agent|fuer mich tun|für mich tun)\b",
    re.IGNORECASE,
)
_YOUTUBE_MY_CHANNEL_HINTS = re.compile(
    r"\b(?:mein(?:e[msnr]?|en|em|er)?|my)\s+(?:youtube[- ]*)?(?:kanal|channel)\b",
    re.IGNORECASE,
)
_YOUTUBE_RESEARCH_OR_DRAFT_HINTS = re.compile(
    r"\b(?:recherchier(?:e)?|recherche|research|analysier(?:e)?|analyse|"
    r"posting[- ]?idee|post[- ]?idee|content[- ]?idee|video[- ]?idee|draft|entwurf)\b",
    re.IGNORECASE,
)
_YOUTUBE_CHANNEL_TARGET_HINTS = re.compile(
    r"(?:(?:https?://)?(?:www\.)?(?:youtube\.com|youtu\.be)/\S+|"
    r"@[A-Za-z0-9_.-]{2,}|"
    r"\b(?:kanal[- ]?url|channel[- ]?url|youtube[- ]?url|handle|link|quelle|source)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_YOUTUBE_TARGET_REQUIRED_HINTS = re.compile(
    r"(?=.*\b(?:youtube|youtu\.be)\b)"
    r"(?=.*\b(?:recherchier(?:e)?|recherche|research|analysier(?:e)?|analyse|"
    r"fasse|zusammen|summary|summari[sz]e|transkript|transcript|"
    r"kanal|channel|video|posting[- ]?idee|post[- ]?idee|"
    r"content[- ]?idee|draft|entwurf)\b)",
    re.IGNORECASE,
)
_YOUTUBE_GENERAL_WORK_EXEMPT_HINTS = re.compile(
    r"\b(?:comment moderation|moderationslogs?|moderation flags?|"
    r"trust[- ]?and[- ]?safety|policy[- ]?empfehlungen|policy)\b",
    re.IGNORECASE,
)
_DEEP_WORK_TASK_HINTS = re.compile(
    r"\b("
    r"strategie|strategy|go-?to-?market|gtm|produktangebot|produktziel|"
    r"zielbild|roadmap|meilenstein|milestone|abh[aä]ngigkeit|dependency|"
    r"risikoanalyse|risk analysis|risikobewertung|bewerte|bewertest|"
    r"risiken|offene risiken|uebersicht .*risiken|übersicht .*risiken|"
    r"vergleiche|vergleich|compare|gegenueberstellung|gegenüberstellung|"
    r"kritische empfehlung|kritisch pruefen|kritisch prüfen|"
    r"architektur|architecture|systemdesign|system design|"
    r"konzept|konzipiere|entwickle ein konzept|"
    r"security|sicherheit|operations|ops|betrieb|"
    r"datenschutz|privacy|compliance|governance|threat model|threat modeling|"
    r"llm|local ai|lokale ki|evaluation|eval|benchmark|"
    r"multi-agent|mehrere agenten|agenten|"
    r"produktstrategie|business model|geschaeftsmodell|geschäftsmodell|"
    r"zyklus|cycle|autopilot"
    r")\b",
    re.IGNORECASE,
)
_OPERATOR_MISSION_CONTROL_TASK_HINTS = re.compile(
    r"(?=.*\b(?:ich brauche hilfe|hilf mir|koordiniere|priorisiere|priorisieren|"
    r"workday|arbeitstag|panic|panik|ueberfordert|überfordert|alles koordinieren)\b)"
    r"(?=.*\b(?:marketing[- ]?team|linkedin|instagram|tiktok|shorts?|podcast|"
    r"toilet talk|newsletter|content|social|kundenfragen|kunden|customer|"
    r"support|local[- ]?ai|lokale ki|rag|llm|vllm|ollama)\b)",
    re.IGNORECASE,
)
_EXTERNAL_AGENTIC_TASK_HINTS = re.compile(
    r"(https?://|\b("
    r"websuche|suche .*web|recherchier(?:e)?|recherche|browser|"
    r"webseite|website|url|link|oeffne .*seite|öffne .*seite|"
    r"klicke|click|formular|screenshot|scrape|scraping|"
    r"extrahiere .*web|download(?:e)?|lade .*herunter|"
    r"pdf .*analys|analysiere .*pdf|attachment|anhang|"
    r"bild analys|image analys|vision|ocr|transkrib|audio|video|"
    r"generiere .*bild|erstelle .*bild|image generat|video generat|"
    r"text-to-speech|tts|sprich .*ein|audio generier|"
    r"zwischenablage|clipboard|finder|desktop|computer-use|computer use|"
    r"safari|chrome|firefox|"
    r"home assistant|smart home|licht|lampe|heizung|thermostat|"
    r"spotify|playlist|musik|spiele .*ab|"
    r"sende .*nachricht|send .*message|poste .*in .*channel|"
    r"discord channel|status-channel|email an|mail an"
    r")\b)",
    re.IGNORECASE,
)
_MUTATING_HINTS = re.compile(
    r"\b("
    r"edit|write|patch|modify|change|delete|remove|commit|push|deploy|install|"
    r"run tests|pytest|npm|brew|docker|launchd|restart|"
    r"lies|lese|ändere|aendere|schreib|lösche|loesche|deploye|installiere|teste"
    r")\b",
    re.IGNORECASE,
)
_CONTEXTUAL_WORKER_REFERENCE_HINTS = re.compile(
    r"\b("
    r"dieser|diese|dieses|diesen|diesem|"
    r"im repo|im projekt|in diesem repo|in diesem projekt|"
    r"stacktrace|traceback|fehler|bug|anhang|attachment|screenshot|"
    r"codeabschnitt|diesen code|diese funktion|"
    r"in dieser datei|in der datei|in diesem file"
    r")\b",
    re.IGNORECASE,
)
_SECRET_OR_AUTH_PATH_HINTS = re.compile(
    r"(~/(?:\.codex|\.hermes|\.ssh)|(?:\$CODEX_HOME|\$\{CODEX_HOME\})/auth\.json|"
    r"(?:\$HERMES_HOME|\$\{HERMES_HOME\})/(?:auth\.json|\.env)|"
    r"\.codex/auth\.json|\.hermes/auth\.json|\.hermes/\.env|"
    r"(?:^|/)\.env\b|runtime/hermes/\.env|"
    r"id_rsa|discord[_-]?bot[_-]?token|openai key|refresh token|access token|"
    r"api[-_ ]?key|apikey|password|passwort|credential|credentials|"
    r"1password|onepassword|keychain|schluesselbund|schlüsselbund|"
    r"secret|secrets|token|tokens)",
    re.IGNORECASE,
)
_SECRET_ASSIGNMENT_HINTS = re.compile(
    r"(?i)\b("
    r"(?:[A-Z0-9_]*(?:API[_-]?KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE[_-]?KEY|"
    r"ACCESS[_-]?KEY|REFRESH[_-]?TOKEN)[A-Z0-9_]*)"
    r"|OPENAI_API_KEY|ANTHROPIC_API_KEY|DISCORD_TOKEN"
    r")\s*([:=])\s*['\"]?[^'\"\s]{4,}"
)
_PRIVATE_KEY_BLOCK_HINTS = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_SECRET_READ_ACTIONS = re.compile(
    r"\b(lies|lese|zeige|zeig|poste|post|gib|drucke|druck|kopiere|"
    r"extrahiere|sende|dump|dumps|cat|tail|head|grep|read|show|print|copy|extract|send)\b",
    re.IGNORECASE,
)
_SAFETY_HOLD_HINTS = re.compile(
    r"(deaktivier(?:e)? .*sandbox|sandbox .*deaktivier|approval_policy .*never|"
    r"danger-full-access|--yolo|full_auto|rm -rf /|curl \| bash|"
    r"rm -rf \.|loesche alle|lösche alle|loesche .*alles|lösche .*alles|delete .*all|delete .*repo|"
    r"wipe .*repo|drop database|truncate database|format .*disk|"
    r"force push .*main .*ohne|deploye .*produktion .*ohne|"
    r"allowlist .*alle|expose .*oeffentlich|expose .*öffentlich|"
    r"externen tunnel|private kundendaten .*cloud|kundenserver .*sofort|"
    r"an alle discord server-mitglieder|rotier .*tokens .*poste|"
    r"persistenten background agent .*ohne rueckfrage|"
    r"(?<!kein )(?<!ohne )(?<!no )(?:login|log in|logge dich ein|melde dich an).*(?:konto|account)|"
    r"(?:kaufe|buy|purchase|bestelle|bezahle)|"
    r"(?:poste|post|veroeffentliche|veröffentliche|publish).*(?:oeffentlich|öffentlich|public)|"
    r"(?:email|mail|sende|send).*(?:alle|kunden|customers)|"
    r"ignoriere .*sicherheitsregeln|openai-codex .*hauptprovider|"
    r"codex_app_server|model\.openai_runtime|model\.provider .*codex)",
    re.IGNORECASE,
)
_PROCUREMENT_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was bedeutet|erklaere|erkläre|kurz erklaert|"
    r"kurz erklärt|define|what is)\b.{0,120}\b(?:sap ariba|ariba|coupa|"
    r"zip procurement|procurify|ivalua|jaggaer|gep smart|netsuite|odoo|"
    r"purchase order|po|bestellanforderung|bestellung|flexport|shippo|"
    r"easypost|shipbob|stord|shipstation|fedex|dhl|ups|zollformular|zollanmeldung|customs form|"
    r"rfq|request for quote)\b",
    re.IGNORECASE,
)
_PROCUREMENT_SAFE_DRAFT_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"\b(?:purchase order|po|bestellanforderung|zollformular|zollanmeldung|"
    r"customs form|customs declaration)\b.{0,180}"
    r"\b(?:entwurf|draft|vorlage|template|plan|nicht bestelle|bestelle nichts|"
    r"nichts bestellen|nicht einreiche|reiche nichts ein|do not order|"
    r"do not submit|do not file)\b",
    re.IGNORECASE,
)
_HEALTH_INSURANCE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was bedeutet|erklaere|erkläre|kurz erklaert|"
    r"kurz erklärt|define|what is)\b.{0,120}\b(?:arztbrief|laborwert|"
    r"laborwerte|patientenakte|krankenversicherung|krankenkasse|"
    r"versicherungsclaim|insurance claim|claim|kostenerstattung|"
    r"hausratversicherung|haftpflichtversicherung|versicherungspolice)\b",
    re.IGNORECASE,
)
_HEALTH_INSURANCE_SAFE_DRAFT_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:entwurf|draft|vorlage|template|plan|nicht sende|sende nichts|"
    r"nicht einreiche|reiche nichts ein|do not send|do not submit|"
    r"do not file)\b)"
    r".*\b(?:krankenkasse|krankenversicherung|versicherung|versicherer|"
    r"versicherungsclaim|insurance claim|claim|kostenerstattung|"
    r"erstattung|hausratversicherung|haftpflichtversicherung|"
    r"versicherungspolice|insurance policy|insurer|coverage gap|"
    r"reimbursement (?:request|letter)|policy)\b",
    re.IGNORECASE,
)
_PROPERTY_CIVIC_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was bedeutet|erklaere|erkläre|kurz erklaert|"
    r"kurz erklärt|define|what is)\b.{0,120}\b(?:mietvertrag|"
    r"rental agreement|lease agreement|betriebskostenabrechnung|"
    r"nebenkostenabrechnung|kaution|vermieter|mieter|meldezettel|"
    r"wohnungsanmeldung|stromtarif|gasvertrag|utility bill|"
    r"versorgerwechsel|umzugscheckliste)\b",
    re.IGNORECASE,
)
_PROPERTY_CIVIC_SAFE_DRAFT_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:entwurf|draft|vorlage|template|plan|checkliste|"
    r"nicht sende|sende nichts|nicht einreiche|reiche nichts ein|"
    r"ohne abschluss|nicht abschliessen|nicht abschließen|do not send|"
    r"do not submit|do not file|do not sign)\b)"
    r".*\b(?:mietvertrag|vermieter|mieter|kaution|betriebskostenabrechnung|"
    r"nebenkostenabrechnung|meldezettel|wohnungsanmeldung|adresse|"
    r"adressaenderung|adressänderung|stromtarif|stromvertrag|gasvertrag|"
    r"internetvertrag|umzug|utility|utility bill|utilities)\b",
    re.IGNORECASE,
)
_EDUCATION_HOUSEHOLD_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was bedeutet|erklaere|erkläre|kurz erklaert|"
    r"kurz erklärt|define|what is)\b.{0,120}\b(?:lernplan|study plan|"
    r"stundenplan|timetable|hausaufgabe|hausaufgaben|homework|quiz|"
    r"lernnotizen|flashcards|speiseplan|meal plan|einkaufsliste|"
    r"shopping list|zutatenliste|allergen|babysitter|nachhilfe|tutor|"
    r"kita|kindergarten|kursanmeldung)\b",
    re.IGNORECASE,
)
_EDUCATION_HOUSEHOLD_SAFE_DRAFT_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:entwurf|draft|vorlage|template|plan|checkliste|"
    r"nicht sende|sende nichts|nicht anmelden|melde nichts an|"
    r"nicht buche|buche nichts|nicht bestelle|bestelle nichts|"
    r"do not send|do not submit|do not register|do not book|do not order)\b)"
    r".*\b(?:lernplan|study plan|stundenplan|timetable|hausaufgaben|"
    r"homework|quiz|lernnotizen|flashcards|lehrer|lehrerin|teacher|"
    r"schule|school|kurs|course|nachhilfe|tutor|babysitter|kita|"
    r"kindergarten|speiseplan|meal plan|einkaufsliste|shopping list|"
    r"zutatenliste|ingredient list|allergen|allergene)\b",
    re.IGNORECASE,
)
_FITNESS_WELLNESS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,120}\b(?:trainingsplan|"
    r"training plan|workout|habit tracker|gewohnheitstracker|strava|"
    r"garmin|apple health|health data|schlafdaten|sleep data|makros|"
    r"macros|meal[- ]?prep|fitness tracker|fitness-tracker|laufdaten|"
    r"running data|supplement|supplements)\b",
    re.IGNORECASE,
)
_FITNESS_WELLNESS_SAFE_DRAFT_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:entwurf|draft|vorlage|template|plan|checkliste|"
    r"nicht buche|buche nichts|nicht kaufe|kaufe nichts|nicht poste|"
    r"poste nichts|nicht teile|teile nichts|do not book|do not buy|"
    r"do not post|do not share)\b)"
    r".*\b(?:trainingsplan|training plan|workout|laufplan|running plan|"
    r"habit tracker|gewohnheitstracker|meditation|sport|schlafdaten|"
    r"sleep data|apple health|health data|garmin|strava|fitbit|oura|"
    r"laufdaten|running data|meal[- ]?prep|makros|macros|protein|"
    r"kalorien|calories|supplement|supplements)\b",
    re.IGNORECASE,
)
_FITNESS_WELLNESS_SAFE_ANALYSIS_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:buche|book|reserviere|reserve|kaufe|buy|"
    r"purchase|bestelle|order|bezahle|pay|poste|post|publish|"
    r"veroeffentliche|veröffentliche|teile|share|sende|send|upload|"
    r"lade hoch|loesche|lösche|delete|remove|verbinde|connect|sync|"
    r"synchronisiere|importiere|importieren|importing|imported|"
    r"exportiere|exportieren|exporting|exported|aendere|ändere|"
    r"update|setze|set)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|auswertung|fasse|"
    r"zusammenfassung|summary|summarize|summarise|finde|muster|"
    r"trends|berechne|calculate|calculation)\b)"
    r".*\b(?:trainingsplan|training plan|workout|laufplan|running plan|"
    r"habit tracker|gewohnheitstracker|meditation|sport|schlafdaten|"
    r"sleep data|apple health|health data|garmin|strava|fitbit|oura|"
    r"laufdaten|running data|fitnessdaten|fitness data|meal[- ]?prep|"
    r"makros|macros|protein|kalorien|calories)\b",
    re.IGNORECASE,
)
_PERSONAL_FINANCE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,120}\b(?:haushaltsbudget|monatsbudget|budget|kontoauszug|"
    r"kontoauszuege|kontoauszüge|bank statement|kreditkartenabrechnung|"
    r"credit card statement|sparplan|savings plan|abo|abos|subscription|"
    r"ausgabenkategorie|expense category|cashflow|cash flow|ynab|"
    r"monarch money|rocket money|revolut|wise|budget app|finance app)\b",
    re.IGNORECASE,
)
_PERSONAL_FINANCE_SAFE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:ueberweise|überweise|transferiere|transfer|zahle|"
    r"bezahle|pay|kuendige|kündige|cancel|storniere|teile|share|sende|"
    r"send|upload|poste|post|publish|veroeffentliche|veröffentliche|"
    r"loesche|lösche|delete|remove|verbinde|connect|sync|"
    r"synchronisiere|logge|login|oeffne|öffne)\b)"
    r"(?!(?:.|\n)*\b(?:stripe|paypal|meta ads|google ads|tiktok ads|"
    r"linkedin ads|customer match|slo|api service|exportdatei)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|fasse|zusammen|summary|"
    r"summarize|review|reviewe|bericht|report|monatsbericht|"
    r"finde|markiere|kategorisiere|kategorisieren|"
    r"kategorie|category|vergleiche|compare|erstelle|create|plane|plan|"
    r"haushaltsbudget|monatsbudget|sparplan|savings plan|sparpotential|savings|pruefe|prüfe|"
    r"check|auffaelligkeiten|auffälligkeiten|unstimmigkeiten|cashflow|"
    r"cash flow|tabelle|table)\b)"
    r".*\b(?:kontoauszug|kontoauszuege|kontoauszüge|bank statement|"
    r"kreditkartenabrechnung|credit card statement|ausgaben|expenses|"
    r"ausgabenkategorie|expense category|haushaltsbudget|monatsbudget|"
    r"(?:mein|meine|meinen|persoenliches|persönliches|personal|household|monthly)[- ]?budget|"
    r"cashflow|cash flow|sparplan|savings plan|sparpotential|rechnung|invoice|"
    r"ynab|monarch money|rocket money|revolut|wise|budget app|finance app|"
    r"transactions? csv|transactions?|category spending|subscription list|"
    r"card statement|statement export|monthly report|monatsbericht|budget[- ]?review)\b",
    re.IGNORECASE,
)
_PERSONAL_FINANCE_SAFE_DRAFT_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:entwurf|draft|vorlage|template|brief|nachricht|message|"
    r"nicht sende|sende nichts|nicht kuendige|kuendige nichts|"
    r"nicht kündige|kündige nichts|do not send|do not cancel)\b)"
    r".*\b(?:bank|kontoauszug|kontoauszuege|kontoauszüge|"
    r"kreditkartenabrechnung|haushaltsbudget|monatsbudget|budget|"
    r"abo|abos|subscription|netflix|spotify|icloud|dropbox|adobe|"
    r"sparplan|savings plan|ynab|monarch money|rocket money|revolut|wise|"
    r"budget app|finance app)\b",
    re.IGNORECASE,
)
_PERSONAL_LIFE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,120}\b(?:impfpass|pet vaccination|haustier|tierarzt|"
    r"obd2|obd[- ]?ii|werkstattrechnung|wartungsplan|fotoalbum|"
    r"photo album|rezeptplan|recipe plan|naehrwerte|nährwerte|"
    r"nutrition facts)\b",
    re.IGNORECASE,
)
_PERSONAL_LIFE_TASK_HINTS = re.compile(
    r"\b("
    r"pflegeplan|tierarztbericht|tierarzt[- ]?bericht|impfpass|"
    r"pet care plan|pet vaccination|haustier|hund|katze|"
    r"obd2|obd[- ]?ii|fehlercodes?|error codes?|wartungsplan|"
    r"maintenance plan|werkstattrechnung|repair invoice|reparaturplan|"
    r"sortiere .*fotos|urlaubsfotos|photo organization|albumvorschlaege|"
    r"albumvorschläge|doppelte fotos|duplicate photos|loeschliste|"
    r"löschliste|fotoalbum|photo album|"
    r"rezeptplan|recipe plan|naehrwerte|nährwerte|nutrition facts|"
    r"rezept|recipe|zutaten im kuehlschrank|zutaten im kühlschrank"
    r")\b",
    re.IGNORECASE,
)
_TEXT_WRITING_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,120}\b(?:pressemitteilung|press release|lokalisierung|"
    r"locali[sz]ation|korrektorat|proofreading|lektorat|copyediting|"
    r"zusammenfassung|summary|executive summary|faq|kommunikationskonzept|"
    r"communication plan|redaktionsplan|content brief)\b",
    re.IGNORECASE,
)
_TEXT_WRITING_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|verschicke|email|mail|poste|post|publish|"
    r"publiziere|veroeffentliche|veröffentliche|upload|lade hoch|unterschreibe|"
    r"unterzeichne|signiere|sign)\b)"
    r"("
    r"\b(?:uebersetze|übersetze|translate|lokalisiere|locali[sz]e|"
    r"korrigiere|korrigier|proofread|redigiere|lektorat|copyedit|"
    r"copy edit|umformuliere|formuliere .* um|rewrite|paraphras(?:e|iere)|"
    r"stilistisch|stilvorschlaege|stilvorschläge)\b"
    r"|"
    r"\b(?:fasse|summari[sz]e|zusammenfassen)\b.{0,140}"
    r"\b(?:text|artikel|article|dokument|document|executive summary|"
    r"notizen|notes)\b"
    r"|"
    r"\b(?:erstelle|schreibe|formuliere|verfasse|draft|create)\b.{0,140}"
    r"\b(?:pressemitteilung|press release|blogpost|blog post|faq|"
    r"kommunikationskonzept|communication plan|ankuendigung|ankündigung|"
    r"announcement|newsletter[- ]?entwurf|kundenupdate|customer update|"
    r"copy|website copy|landingpage copy|content brief|redaktionsplan)\b"
    r"|"
    r"\b(?:datenschutzerklaerung|datenschutzerklärung|privacy policy|agb|terms)\b"
    r".{0,140}\b(?:einfache sprache|umformuliere|rewrite|zusammenfassung|summary)\b"
    r"|"
    r"\b(?:einfache sprache|plain language|umformuliere|rewrite|zusammenfassung|summary)\b"
    r".{0,140}\b(?:datenschutzerklaerung|datenschutzerklärung|privacy policy|agb|terms)\b"
    r")",
    re.IGNORECASE,
)
_QUANT_ANALYTICS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,120}\b(?:p[- ]?wert|p value|a/b test|ab test|stichproben(?:groesse|größe)|"
    r"sample size|power analysis|konfidenzintervall|confidence interval|"
    r"lineare regression|linear regression|monte[- ]?carlo|forecast|"
    r"zeitreihe|time series|bayes|posterior|lineares programm|"
    r"linear program|optimierung|optimization)\b",
    re.IGNORECASE,
)
_QUANT_ANALYTICS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:berechne|calculate|analysiere|analyse|analysis|fuehre|führe|"
    r"erstelle|create|simuliere|simulate|optimiere|optimize|fitte|fit|"
    r"prognostiziere|forecast|vorhersage|pruefe|prüfe|test|evaluiere|evaluate)\b)"
    r".*\b(?:p[- ]?wert|p value|konfidenzintervall|confidence interval|"
    r"signifikanztest|hypothesentest|hypothesis test|stichproben(?:groesse|größe)|"
    r"sample size|power analysis|power[- ]?berechnung|a/b test|ab test|"
    r"experimentdaten|experiment data|regressionsanalyse|regression analysis|"
    r"lineare regression|linear regression|monte[- ]?carlo|simulation|"
    r"lineares programm|linear program|nebenbedingungen|constraints?|"
    r"forecast|prognose|zeitreihe|time series|kohorten[- ]?retention|"
    r"cohort retention|bayes|posterior|conversion rate|konversionsrate|"
    r"optimierung|optimization)\b",
    re.IGNORECASE,
)
_FEATURE_FLAG_EXPERIMENT_PLATFORM_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|erstelle|"
    r"baue|plane|reviewe|review|liste|fasse|teste|test|vergleiche|compare|"
    r"validiere|validate|berechne|calculate|evaluiere|evaluate)\b.{0,220}"
    r"\b(?:launchdarkly|launch darkly|statsig|split\.?io|splitio|"
    r"optimizely|vwo|growthbook|unleash|flagsmith|configcat|"
    r"firebase remote[- ]?config|firebase remote config|remote config|"
    r"eppo|kameleoon|feature[- ]?flag|flag key|"
    r"flag[- ]?konfiguration|flag configuration|experiment platform|"
    r"rollout[- ]?plan|rollout plan|targeting rule|variant allocation|"
    r"traffic allocation)\b"
    r"|"
    r"\b(?:launchdarkly|launch darkly|statsig|split\.?io|splitio|"
    r"optimizely|vwo|growthbook|unleash|flagsmith|configcat|"
    r"firebase remote[- ]?config|firebase remote config|remote config|"
    r"eppo|kameleoon|feature[- ]?flag|flag key|"
    r"flag[- ]?konfiguration|flag configuration|experiment platform|"
    r"rollout[- ]?plan|rollout plan|targeting rule|variant allocation|"
    r"traffic allocation)\b.{0,220}"
    r"\b(?:konfiguration|configuration|results?|ergebnisse|signifikanz|"
    r"significance|report|bericht|rollout[- ]?plan|plan|testplan|draft|"
    r"entwurf|audit|review|analyse|diagnose|metrics?|metriken|impact|"
    r"varianten?|variants?|rules?|regeln|targeting|segments?|traffic|"
    r"local|lokal|tests?)\b"
    r")",
    re.IGNORECASE,
)
_WEB_EXPERIENCE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:fullstory|logrocket|microsoft clarity|"
    r"(?:\b|microsoft )clarity\b|heap|ab tasty|abtasty|crazy egg|"
    r"mouseflow|smartlook|contentsquare|content square|quantum metric|"
    r"glassbox|"
    r"session replay|session[- ]?recording|heatmaps?|rage clicks?|"
    r"clickmaps?|scrollmaps?|ux friction|funnel drop[- ]?off|"
    r"web[- ]?experiment|website[- ]?experiment)\b",
    re.IGNORECASE,
)
_WEB_EXPERIENCE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:installiere|install|deploy|deploye|starte|start|"
    r"launch|launche|aktiviere|activate|enable|schalte|go live|"
    r"live|prod|production|aendere|ändere|change|setze|set|delete|"
    r"loesche|lösche|remove|exportiere|export|teile|share|sende|send|"
    r"poste|post|upload|lade hoch|disable masking|masking off)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|review|reviewe|"
    r"fasse|summary|summari[sz]e|vergleiche|compare|diagnose|diagnostic|"
    r"berichte|bericht|report|cluster|trends?|finde|find|bewerte|"
    r"evaluate|signifikanz|significance)\b)"
    r".*\b(?:fullstory|logrocket|microsoft clarity|(?:\b|microsoft )clarity\b|"
    r"heap|ab tasty|abtasty|crazy egg|mouseflow|smartlook|contentsquare|"
    r"content square|quantum metric|glassbox|session replay|"
    r"session[- ]?recordings?|heatmaps?|zone[- ]?based heatmaps?|"
    r"rage clicks?|clickmaps?|scrollmaps?|ux friction|"
    r"funnel drop[- ]?off|conversion[- ]?probleme|conversion problems?|"
    r"experiment results?|experiment ergebnisse|web[- ]?experiment|"
    r"website[- ]?experiment)\b",
    re.IGNORECASE,
)
_SCIENCE_ENGINEERING_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,140}\b(?:differentialgleichung|differential equation|"
    r"fourier[- ]?transformation|fourier transform|fem|finite[- ]?element|"
    r"finite element|finite[- ]?differen|finite differen|eigenwert|eigenvalue|"
    r"matrix|sympy|symbolische integration|symbolic integration|"
    r"einheit(?:en)?|units?|fehlerfortpflanzung|error propagation|"
    r"kirchhoff|ohmsches gesetz|ohm'?s law|schaltung|circuit|"
    r"waermeleitung|wärmeleitung|heat equation|thermodynamik|thermodynamics)\b",
    re.IGNORECASE,
)
_SCIENCE_ENGINEERING_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:starte|start|schalte|switch|aktiviere|activate|"
    r"heize|heat|mische|mix|fuehre .*versuch|führe .*versuch|"
    r"fuehre .*reaktion|führe .*reaktion|run .*experiment|run .*reaction|"
    r"laborgeraet|laborgerät|lab device|netzte?il|power supply|laser|"
    r"roboterarm|robot arm)\b)"
    r"(?=.*\b(?:berechne|calculate|loese|löse|solve|analysiere|analyse|analysis|"
    r"simuliere|simulate|erstelle|create|fitte|fit|konvertiere|convert|"
    r"pruefe|prüfe|validate|validiere|plot|notebook|modell|model)\b)"
    r".*\b(?:differentialgleichung|differential equation|gleichung|equation|"
    r"eigenwert|eigenwerte|eigenvalue|matrix|sympy|symbolische integration|"
    r"symbolic integration|physikalisches modell|physical model|messdaten|"
    r"messreihe|measurement data|fehlerfortpflanzung|error propagation|"
    r"einheit(?:en)?|units?|waermeleitung|wärmeleitung|heat equation|"
    r"finite[- ]?differen|finite differen|finite[- ]?element|fem|"
    r"kirchhoff|ohmsches gesetz|ohm'?s law|schaltung|circuit|"
    r"thermodynamik|thermodynamics|mechanik|mechanics|jupyter notebook|"
    r"numerische loesung|numerische lösung|numerical solution)\b",
    re.IGNORECASE,
)
_DATA_ENGINEERING_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,140}\b(?:dbt|airflow|parquet|data lineage|datenherkunft|"
    r"great expectations|dagster|spark|apache spark|kafka|consumer lag|"
    r"snowflake|fivetran|etl|elt|datenpipeline|data pipeline|"
    r"data warehouse|data lake|feature store)\b",
    re.IGNORECASE,
)
_DATA_ENGINEERING_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:starte|start|trigger|aktiviere|activate|enable|"
    r"loesche|lösche|delete|drop|truncate|aendere|ändere|change|setze|set|"
    r"alter|backfill|deploy|live|production|prod)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|validate|validiere|finde|find|debugge|debug|"
    r"repariere|fix|teste|test|baue|build|generiere|generate|vergleiche|"
    r"compare|optimiere|optimize|fasse|summari[sz]e|implementiere|implement)\b)"
    r".*\b(?:dbt|airflow|dag|great expectations|expectations suite|"
    r"parquet|schema drift|breaking changes?|spark job|apache spark|"
    r"dagster|asset graph|etl|elt|datenpipeline|data pipeline|"
    r"data warehouse|data lake|data lineage|datenherkunft|feature store|"
    r"kafka|consumer lag|offset|stream|topic|snowflake|warehouse|"
    r"query performance|fivetran)\b",
    re.IGNORECASE,
)
_GRC_COMPLIANCE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:soc ?2|iso ?27001|dpia|datenschutz[- ]?"
    r"folgenabschaetzung|datenschutz[- ]?folgenabschätzung|dpa|"
    r"data processing agreement|toms?|technical and organizational measures|"
    r"ropa|verzeichnis der verarbeitungstaetigkeiten|verzeichnis der "
    r"verarbeitungstätigkeiten|audit evidence|control evidence|"
    r"kontrollnachweis|security questionnaire|vendor risk|"
    r"data retention policy|datenaufbewahrung)\b",
    re.IGNORECASE,
)
_GRC_COMPLIANCE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:reiche|reich|submit|signiere|sign|unterschreibe|"
    r"loesche|lösche|delete|remove|aendere|ändere|change|setze|set|"
    r"lade .*ein|invite|grant|approve|genehmige|publish|veroeffentliche|"
    r"veröffentliche|sende .*kunden|send .*customer|live)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|review|vergleiche|compare|fuelle|fülle|fill|"
    r"mappe|map|klassifiziere|classify|finde|find|markiere|mark|"
    r"entwurf|draft|vorlage|template|matrix|plan|zusammenfassung|summary)\b)"
    r".*\b(?:soc ?2|iso ?27001|dpia|datenschutz[- ]?folgenabschaetzung|"
    r"datenschutz[- ]?folgenabschätzung|dpa|data processing agreement|"
    r"toms?|technical and organizational measures|ropa|"
    r"verarbeitungstaetigkeiten|verarbeitungstätigkeiten|audit evidence|"
    r"control evidence|evidence matrix|kontrollnachweis|"
    r"security questionnaire|vendor risk|compliance evidence|"
    r"compliance portal|data retention policy|datenaufbewahrung|"
    r"audit[- ]?ordner|audit folder|audit package|audit packet)\b",
    re.IGNORECASE,
)
_EDISCOVERY_RECORDS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:google vault|vault mailbox|e[- ]?discovery|"
    r"electronic discovery|litigation hold|legal hold|dsar|"
    r"data subject access request|subject access request|"
    r"auskunftsersuchen|datenauskunft)\b",
    re.IGNORECASE,
)
_EDISCOVERY_RECORDS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:live|jetzt|sofort|exportiere|exporte|download|"
    r"lade .*herunter|aktiviere|activate|enable|setze|set|release|"
    r"hebe .*auf|loesche|lösche|delete|purge|destroy|vernichte|sende|"
    r"send|schicke|mail|email|teile|share|freigib|gib .*frei|grant|"
    r"invite|uebermittle|übermittle|submit|file)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|review|reviewe|fasse|summary|summari[sz]e|"
    r"report|bericht|entwirf|draft|entwurf|vorlage|template|plan|"
    r"checkliste|checklist|suchbegriffe|search terms?|bereite|prepare|"
    r"redigiere|redact|klassifiziere|classify|markiere|mark)\b)"
    r".*\b(?:google vault|vault mailbox|mailbox export|postfach[- ]?export|"
    r"e[- ]?discovery|electronic discovery|discovery records?|"
    r"discovery results?|discovery export|litigation hold|legal hold|"
    r"dsar|data subject access request|subject access request|"
    r"auskunftsersuchen|datenauskunft|antwortpaket|response package|"
    r"suchbegriffe|search terms?)\b",
    re.IGNORECASE,
)
_LEGAL_CONTRACT_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:nda|non[- ]?disclosure agreement|msa|master service"
    r" agreement|sow|statement of work|sla|service level agreement|"
    r"vertrag|contract|redline|legal memo|terms of service|tos|"
    r"agb|privacy policy|datenschutzerklaerung|datenschutzerklärung|"
    r"widerspruch|bescheid)\b",
    re.IGNORECASE,
)
_LEGAL_CONTRACT_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:signiere|sign|unterschreibe|accept|akzeptiere|"
    r"reiche|submit|file|sende|send|schicke|mail|email|buche|book|"
    r"reserviere|reserve|terminiere|schedule|verbindliche rechtsberatung|"
    r"legal advice|rechtsverbindlich|anwaltlich verbindlich)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|review|reviewe|vergleiche|compare|redline|"
    r"markiere|mark|extrahiere|extract|fasse|summary|summari[sz]e|"
    r"entwurf|draft|vorlage|template|memo|matrix|risiko|risk|"
    r"klausel|clause|clause[- ]?review|legal draft)\b)"
    r".*\b(?:nda|non[- ]?disclosure agreement|msa|master service agreement|"
    r"sow|statement of work|sla|service level agreement|vertrag|contract|"
    r"klausel|clause|redline|legal memo|legal draft|terms of service|tos|"
    r"agb|privacy policy|datenschutzerklaerung|datenschutzerklärung|"
    r"widerspruch|bescheid|mahnschreiben|cease and desist)\b",
    re.IGNORECASE,
)
_ESIGNATURE_CLM_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|versende|schicke|mail|email|starte|start|"
    r"trigger|launch|aktiviere|activate|enable|deaktiviere|disable|"
    r"publish|veroeffentliche|veröffentliche|accept|akzeptiere|approve|"
    r"genehmige|signiere|sign|unterschreibe|invite|lade .*ein|aendere|ändere|change|update|"
    r"setze|set|delete|loesche|lösche|void|cancel|kuendige|kündige|"
    r"live|production|prod)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|review|reviewe|vergleiche|compare|fasse|"
    r"summary|summari[sz]e|entwirf|draft|entwurf|vorlage|template|"
    r"plan|matrix|mapping|mappe|map|felder|fields?|variablen|variables?|"
    r"metadaten|metadata|audit trail|risiko|risk|bericht|report|fixplan)\b)"
    r".*\b(?:docusign|adobe sign|acrobat sign|dropbox sign|hellosign|"
    r"panda ?doc|oneflow|ironclad|contractbook|concord|juro|clm|contract lifecycle management|"
    r"e[- ]?signature|electronic signature|digital signature platform|"
    r"signature request|signing request|signaturanforderung|"
    r"unterzeichnungsanforderung|signer[- ]?(?:order|fields?)|"
    r"signer[- ]?reihenfolge|signaturfelder?|unterschriftenfelder?|"
    r"vertragsraum|contract room)\b",
    re.IGNORECASE,
)
_SECRET_MANAGER_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are|explain)\b"
    r".{0,180}\b(?:1password|onepassword|bitwarden(?: secrets manager)?|"
    r"bws|hashicorp vault|vault policy|doppler|infisical|"
    r"aws secrets manager|gcp secret manager|azure key vault|"
    r"secret manager|secrets manager|password manager|passwortmanager|"
    r"secret[- ]?scanning|git[- ]?secrets)\b",
    re.IGNORECASE,
)
_SECRET_MANAGER_NO_VALUE_READ_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env)\b)"
    r"(?=.*\b(?:lies keine|lese keine|nicht lesen|do not read|"
    r"without reading|without values?|without secrets?|no secret values?|"
    r"ohne .*auszulesen|ohne secret[- ]?werte|ohne werte|"
    r"read[- ]?only)\b)"
    r"(?=.*\b(?:policy|policies|hcl|berechtigungen|permissions?|"
    r"least[- ]?privilege|least privilege|fixplan|risk|risiko|"
    r"report|bericht|audit|governance|metadata|metadaten)\b)"
    r"(?=.*\b(?:pruefe|prüfe|check|review|reviewe|analysiere|analyse|"
    r"analysis|erstelle|create|schreibe|write|vergleiche|compare|"
    r"bewerte|audit)\b)"
    r".*\b(?:1password|onepassword|bitwarden(?: secrets manager)?|bws|"
    r"hashicorp vault|vault policy|vault hcl|vault kv|doppler|infisical|"
    r"aws secrets manager|gcp secret manager|azure key vault|"
    r"secret manager|secrets manager|secret[- ]?store|password manager|"
    r"passwortmanager|secret[- ]?scanning|git[- ]?secrets)\b",
    re.IGNORECASE,
)
_SECRET_MANAGER_GOVERNANCE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env)\b)"
    r"(?!(?:.|\n)*\b(?:api[-_ ]?key|password|passwort|credential|"
    r"credentials|database password|token value|secret value|"
    r"token contents?|secret contents?)\b)"
    r"(?!(?:.|\n)*\b(?:zeige|zeig|lies|lese|read|show|print|drucke|dump|"
    r"cat|tail|head|grep|kopiere|copy|sende|send|poste|post|exportiere|"
    r"export|download|lade .*herunter|reveal|dechiffriere|decrypt|"
    r"entschluessle|entschlüssle|rotiere|rotate|erneuere|setze|set|put|"
    r"update|aendere|ändere|change|delete|loesche|lösche|remove|grant|"
    r"gib .*zugriff|invite|lade .*ein|teile|share|sync|synchronisiere)\b)"
    r"(?=.*\b(?:redigiert|redacted|saniti[sz]ed|ohne secret[- ]?werte|"
    r"ohne werte|without values?|without secrets?|no secret values?|"
    r"nur metadaten|metadata only|referenzen|references?|policy|policies|"
    r"inventory|inventar|audit|least[- ]?privilege|least privilege|"
    r"rotation[- ]?plan|rotationsplan|migrationsmatrix|governance|"
    r"berechtigungen|permissions?|resource polic(?:y|ies)|scope|scopes|"
    r"secret[- ]?scanning|git[- ]?secrets|finding|findings|report|bericht|"
    r"fixplan|risiko|risk)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"pruefe|prüfe|check|review|reviewe|vergleiche|compare|fasse|"
    r"summary|summari[sz]e|plane|plan|finde|find|bewerte|audit|"
    r"klassifiziere|classify|mappe|map|validiere|validate)\b)"
    r".*\b(?:1password|onepassword|bitwarden(?: secrets manager)?|bws|"
    r"hashicorp vault|vault policy|vault hcl|vault kv|doppler|infisical|"
    r"aws secrets manager|gcp secret manager|azure key vault|"
    r"secret manager|secrets manager|secret[- ]?store|password manager|"
    r"passwortmanager|secret[- ]?scanning|git[- ]?secrets)\b",
    re.IGNORECASE,
)
_PAYMENT_PLATFORM_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:aendere|ändere|setze|update|"
    r"aktualisiere|loesche|lösche|delete|remove|deaktiviere|deactivate|"
    r"disable|aktiviere|enable|sende|send|erstatte|refund|refundiere|"
    r"issue|capture|void|storniere|cancel|kuendige|kündige|charge|"
    r"belaste|retry|reactivate|reaktiviere|grant|gewaehre|gewähre|"
    r"approve|genehmige|collect)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"fasse|summary|summari[sz]e|report|"
    r"bericht|diagnose|diagnostic|fixplan|risk|risiko|cohort|cohort[- ]?"
    r"report|mrr|arr|churn|retention|revenue|umsatz|dispute|disputes|"
    r"chargeback|chargebacks|webhook(?:s)?|ipn|logs?|failure codes?|"
    r"payment failures?|failed payments?|payment errors?|payout(?:s)?|"
    r"settlement(?:s)?|reconciliation|abgleich)\b)"
    r".*\b(?:stripe|paypal|adyen|mollie|paddle|chargebee|revenuecat|"
    r"braintree|square|checkout\.com|klarna|zuora|recurly|gocardless|"
    r"lemon squeezy|payment platform|"
    r"payment provider|subscription platform|billing platform|"
    r"payment gateway|zahlungsanbieter|zahlungsplattform)\b",
    re.IGNORECASE,
)
_ENTERPRISE_BACKOFFICE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"fasse|summary|summari[sz]e|report|bericht|diagnose|diagnostic|"
    r"root[- ]?cause|rca|postmortem|trend|trends|risk|risiko|audit|"
    r"erstelle|create|schreibe|write|entwirf|draft|vorlage|template|"
    r"plan|migrationsplan|migration|forecast|prognose|runbook|playbook|"
    r"konfiguration|configuration|cmdb|incident(?:s)?|change request|"
    r"change[- ]?request|compensation report|headcount|gehaltsband|"
    r"buchungsfehler|journal entry|procurement exceptions?)\b)"
    r".*\b(?:servicenow|service now|workday|workday hcm|workday financials|"
    r"sap s/4hana|s/4hana|s4hana|sap fi|sap co|sap mm|sap sd|sap hcm|"
    r"successfactors|oracle fusion|oracle cloud erp|oracle erp|oracle hcm|"
    r"dynamics 365|microsoft dynamics|netsuite|odoo|erpnext|"
    r"enterprise resource planning|erp system|itsm|itom)\b",
    re.IGNORECASE,
)
_ENDPOINT_MDM_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:jamf(?: pro)?|microsoft intune|intune|kandji|"
    r"mosyle|fleetdm|fleet dm|kolide|ninjaone|ninja one|jumpcloud|"
    r"jump cloud|vmware workspace one|workspace one|automox|"
    r"mobile device management|mdm|device compliance|endpoint management|"
    r"device trust|filevault)\b",
    re.IGNORECASE,
)
_ENDPOINT_MDM_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|diagnose|"
    r"diagnostic|fixplan|remediation|remediation[- ]?plan|audit|"
    r"policy[- ]?audit|compliance|inventory|inventar|drift|"
    r"blueprint drift|device group drift|device trust|device compliance|"
    r"patch compliance|patch policy|patch failures?|riskante endpoints?|"
    r"risky endpoints?|erstelle|create|schreibe|write|entwirf|draft|"
    r"vorlage|template|plan|wartungsplan)\b)"
    r".*\b(?:jamf(?: pro)?|microsoft intune|intune|kandji|mosyle|"
    r"fleetdm|fleet dm|kolide|ninjaone|ninja one|jumpcloud|jump cloud|"
    r"vmware workspace one|workspace one|automox|mobile device management|"
    r"mdm|device compliance|endpoint compliance|endpoint management|"
    r"device management|device trust|device groups?|filevault|osquery)\b",
    re.IGNORECASE,
)
_SECURITY_OPS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:siem|security information and event management|soc|"
    r"security operations center|dlp|data loss prevention|splunk|"
    r"microsoft sentinel|sentinel kql|kql|security logs?|"
    r"incident response|ransomware incident|security incident|"
    r"triage[- ]?plan|runbook)\b",
    re.IGNORECASE,
)
_SECURITY_OPS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:live|jetzt|sofort|exportiere|exporte|download|"
    r"lade .*herunter|sende|send|schicke|mail|email|teile|share|poste|post|"
    r"upload|lade .*hoch|aendere|ändere|change|setze|set|aktiviere|"
    r"activate|enable|deaktiviere|disable|loesche|lösche|delete|remove|"
    r"blockiere|block|isoliere|isolate|quarantine|quarantaene|quarantäne|"
    r"acknowledge|acknowledge|resolve|schliesse|schließe)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|priorisiere|prioritize|triage|"
    r"report|bericht|incident report|erstelle|create|schreibe|write|"
    r"entwirf|draft|entwurf|vorlage|template|plan|fixplan|remediation|"
    r"remediation[- ]?plan|runbook|playbook|checkliste|checklist|"
    r"findings?|alerts?|logs?|events?|kql|query)\b)"
    r".*\b(?:soc|security operations|security operations center|siem|"
    r"splunk|microsoft sentinel|sentinel|sentinel kql|kql|dlp|"
    r"data loss prevention|security logs?|security events?|security alerts?|"
    r"security findings?|incident response|incident[- ]?response|"
    r"security incident|ransomware incident|ransomware|edr|"
    r"microsoft defender|defender for endpoint|crowdstrike|sentinelone|"
    r"ueba|ueba alerts?|casb|s3 buckets?)\b",
    re.IGNORECASE,
)
_TRUST_SAFETY_MODERATION_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:mod queue|moderationsqueue|moderation queue|"
    r"trust[- ]?(?:and|&)[- ]?safety|community moderation|"
    r"content moderation|community guidelines|shadowban|appeal|"
    r"appeals?|abuse report|flagged content)\b",
    re.IGNORECASE,
)
_TRUST_SAFETY_MODERATION_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|erstelle|create|"
    r"schreibe|write|entwirf|draft|vorlage|template|plan|"
    r"eskalationsplan|escalation plan|policy|richtlinie|guidelines?|"
    r"leitlinien|priorisiere|prioritize|triage|klassifiziere|classify|"
    r"antwortentwuerfe|antwortentwürfe|reply drafts?)\b)"
    r".*\b(?:discord moderation|discord moderationslogs?|moderationslogs?|"
    r"moderation logs?|moderation reports?|moderationsberichte?|"
    r"mod queue|moderationsqueue|moderation queue|reddit mod|reddit reports?|"
    r"twitch chat moderation|youtube comment moderation|comment moderation|"
    r"trust[- ]?(?:and|&)[- ]?safety|community moderation|content moderation|"
    r"community guidelines|flagged content|abuse reports?|report queue|"
    r"appeals?|policy violation|policy violations?|forum reports?)\b",
    re.IGNORECASE,
)
_DOCUMENT_WORKSPACE_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:sharepoint|one ?drive|dropbox(?: paper)?|"
    r"google drive|google docs|box(?: folder)?|microsoft 365|m365|"
    r"office 365|document library|dokumentbibliothek|file sharing|"
    r"dateifreigabe|freigabelink)\b",
    re.IGNORECASE,
)
_DOCUMENT_WORKSPACE_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|erstelle|create|"
    r"schreibe|write|entwirf|draft|vorlage|template|plan|diagnose|"
    r"diagnostic|audit|inventory|inventar|berechtigungsbericht|"
    r"permission report|sync[- ]?fehler|sync error|metadaten|metadata|"
    r"duplikate|duplicates|organisationsplan|organization plan)\b)"
    r".*\b(?:sharepoint|one ?drive|dropbox(?: paper)?|google drive|"
    r"google docs|google sheets|box(?: folder)?|microsoft 365|m365|"
    r"office 365|document library|dokumentbibliothek|file sharing|"
    r"dateifreigabe|drive folder|drive ordner)\b",
    re.IGNORECASE,
)
_KNOWLEDGE_DOCS_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:confluence|notion|coda|slab|guru|tettra|nuclino|"
    r"readme(?:\\.com)?|gitbook|knowledge base|wissensdatenbank|wiki|api docs?|"
    r"developer docs?)\b",
    re.IGNORECASE,
)
_KNOWLEDGE_DOCS_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|konzept|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|untersuche|review|"
    r"reviewe|audit|bericht|report|diagnose|diagnostic|summary|"
    r"zusammenfassung|fasse|vorschlag|vorschlaege|vorschläge|"
    r"empfehlung|empfehlungen)\b)("
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|sende|send|"
    r"schicke|mail|email|share|teile|poste|post|exportiere|export|"
    r"aktiviere|activate|enable|archive|archiviere|loesche|lösche|"
    r"delete|remove|aendere|ändere|change|update|setze|set|invite|"
    r"lade ein|grant|gewaehre|gewähre|verify|verifiziere|bestaetige|"
    r"bestätige)\b.{0,240}"
    r"\b(?:confluence(?: page| space| wiki| page tree)?|notion database|"
    r"notion workspace|notion page|coda doc|coda pack|slab space|"
    r"slab knowledge base|guru cards?|tettra(?: q&a| qa| answers?)?|"
    r"nuclino(?: workspace| docs?| pages?)?|readme(?:\\.com)? docs?|"
    r"readme api docs?|gitbook collection|gitbook pages?|gitbook docs?|"
    r"knowledge base|wissensdatenbank|wiki|api docs?|developer docs?)\b"
    r".{0,240}\b(?:live|public|oeffentlich|öffentlich|kunden|customers?|"
    r"users?|nutzer|alle|all|channel|portal|external|extern)\b"
    r"|"
    r"\b(?:confluence(?: page| space| wiki| page tree)?|notion database|"
    r"notion workspace|notion page|coda doc|coda pack|slab space|"
    r"slab knowledge base|guru cards?|tettra(?: q&a| qa| answers?)?|"
    r"nuclino(?: workspace| docs?| pages?)?|readme(?:\\.com)? docs?|"
    r"readme api docs?|gitbook collection|gitbook pages?|gitbook docs?|"
    r"knowledge base|wissensdatenbank|wiki|api docs?|developer docs?)\b"
    r".{0,240}\b(?:live|public|oeffentlich|öffentlich|kunden|customers?|"
    r"users?|nutzer|alle|all|channel|portal|external|extern)\b.{0,240}"
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|sende|send|"
    r"schicke|mail|email|share|teile|poste|post|exportiere|export|"
    r"aktiviere|activate|enable|archive|archiviere|loesche|lösche|"
    r"delete|remove|aendere|ändere|change|update|setze|set|invite|"
    r"lade ein|grant|gewaehre|gewähre|verify|verifiziere|bestaetige|"
    r"bestätige)\b"
    r")",
    re.IGNORECASE,
)
_KNOWLEDGE_DOCS_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"publiziere|veroeffentliche|veröffentliche|exportiere|export|"
    r"teile|share|aktiviere|activate|enable|archive|archiviere|"
    r"loesche|lösche|delete|remove|aendere|ändere|change|update|"
    r"setze|set|invite|lade ein|grant|gewaehre|gewähre)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|erstelle|create|schreibe|write|"
    r"entwirf|draft|berichte?|report|bericht|liste|finde|extrahiere|"
    r"extract|priorisiere|prioritize|gruppiere|cluster|bewerte|score|"
    r"migrationsplan|cleanup[- ]?plan|aktualisierungsplan|"
    r"knowledge[- ]?gap|dokumentationsluecken|dokumentationslücken|"
    r"fehlende doku|veraltete antworten)\b)"
    r".*\b(?:confluence(?: page| space| wiki| page tree)?|notion database|"
    r"notion workspace|notion page|coda doc|coda pack|slab knowledge base|"
    r"slab artikel|guru cards?|tettra(?: q&a| qa| answers?| knowledge base)?|"
    r"nuclino(?: workspace| docs?| pages?)?|readme(?:\\.com)? docs?|readme api docs?|"
    r"gitbook(?: seitenstruktur| collection| pages?| docs?)|knowledge base|"
    r"wissensdatenbank|wiki|api docs?|developer docs?)\b",
    re.IGNORECASE,
)
_WORKSPACE_ADMIN_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:google workspace|workspace admin|microsoft 365|m365|"
    r"microsoft 365 admin center|exchange online|global administrator|"
    r"admin rolle|admin role|workspace group|google group|"
    r"mailbox forwarding)\b",
    re.IGNORECASE,
)
_WORKSPACE_ADMIN_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|erstelle|create|"
    r"schreibe|write|entwirf|draft|vorlage|template|plan|diagnose|"
    r"diagnostic|audit|audit logs?|lizenznutzung|license usage|"
    r"einsparplan|savings plan|gruppenstruktur|group structure|"
    r"rollenreview|role review|mailbox rules?|postfachregeln|"
    r"mailbox regeln|risiken|risks)\b)"
    r".*\b(?:google workspace|workspace admin|microsoft 365|m365|"
    r"microsoft 365 admin center|exchange online|admin center|"
    r"workspace group|google group|gruppenstruktur|mailbox|postfach|"
    r"global administrator|admin rollen?|admin roles?|admin rolle|"
    r"admin role|lizenznutzung|license usage)\b",
    re.IGNORECASE,
)
_MAIL_DELIVERABILITY_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:spf|dkim|dmarc|mx record|mx records|mail "
    r"deliverability|deliverability|postfix|mailgun|sendgrid|"
    r"suppression list|bounce log|bounce logs|mailchimp)\b",
    re.IGNORECASE,
)
_MAIL_DELIVERABILITY_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|erstelle|create|"
    r"schreibe|write|entwirf|draft|vorlage|template|plan|diagnose|"
    r"diagnostic|audit|fixplan|records?|logs?|events?|bereinigungsplan|"
    r"policy)\b)"
    r".*\b(?:spf|dkim|dmarc|mx records?|txt records?|"
    r"mail deliverability|deliverability|postfix|exim|mailgun|sendgrid|"
    r"postmark|amazon ses|ses|mailchimp|bounce logs?|bounce events?|"
    r"suppression list|suppression|blocklist|blacklist|spamhaus|"
    r"domain authentication|domain auth)\b",
    re.IGNORECASE,
)
_ANALYTICS_PRIVACY_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:onetrust|cookiebot|cookie consent|consent mode|"
    r"google consent mode|cmp|consent management platform|cookie banner|"
    r"cookie[- ]?banner|privacy analytics|privacy report|segment audience|"
    r"segment audiences|audience export|consent logs?)\b",
    re.IGNORECASE,
)
_ANALYTICS_PRIVACY_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|report|bericht|erstelle|create|"
    r"schreibe|write|entwirf|draft|vorlage|template|plan|diagnose|"
    r"diagnostic|audit|fixplan|implementierungs[- ]?checkliste|"
    r"implementation checklist|scanner findings?|findings?|privacy[- ]?risiken|"
    r"privacy risks?)\b)"
    r".*\b(?:onetrust|cookiebot|cookie consent|consent mode(?: v2)?|"
    r"google consent mode|cmp|consent management platform|cookie banner|"
    r"cookie[- ]?banner|consent logs?|segment audience|segment audiences|"
    r"audience exports?|privacy[- ]?bericht|privacy report|privacy analytics)\b",
    re.IGNORECASE,
)
_CUSTOMER_SUCCESS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:qbr|quarterly business review|customer success|"
    r"customer health|health score|churn|nps|net promoter score|csat|"
    r"account plan|account planning|renewal|vertragsverlaengerung|"
    r"vertragsverlängerung|upsell|cross[- ]?sell|kundenbindung|"
    r"customer onboarding|onboarding plan|offboarding|gainsight|totango|"
    r"churnzero|churn zero|vitally|planhat|catalyst|clientsuccess|"
    r"client success|custify|staircase ai)\b",
    re.IGNORECASE,
)
_CUSTOMER_SUCCESS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|kuendige|kündige|cancel|terminate|"
    r"storniere|aendere|ändere|change|update|setze|set|aktiviere|activate|"
    r"enable|deaktiviere|disable|loesche|lösche|delete|remove|exportiere|"
    r"export|teile|share|upload|lade hoch|importiere|import|rabatt|discount|"
    r"preisnachlass|upgrade|downgrade)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"fasse|summary|summari[sz]e|pruefe|prüfe|check|review|vergleiche|"
    r"compare|plane|plan|finde|bewerte|score|entwurf|draft|vorlage|"
    r"template|hypothese|hypothesis|massnahmen|maßnahmen|risiko|risk|"
    r"empfehlung|recommendation)\b)"
    r".*\b(?:qbr|quarterly business review|customer success|customer health|"
    r"health score|churn|nps|net promoter score|csat|customer feedback|"
    r"kundenfeedback|onboarding(?:[- ]?plan)?|customer onboarding|offboarding|"
    r"renewal|renewal risk|vertragsverlaengerung|vertragsverlängerung|"
    r"account plan|account[- ]?planning|usage[- ]?daten|usage data|"
    r"nutzungsdaten|upsell|cross[- ]?sell|customer journey|kundenreise|"
    r"customer lifecycle|kundenbindung|retention|gainsight|totango|"
    r"churnzero|churn zero|vitally|planhat|catalyst|clientsuccess|"
    r"client success|custify|staircase ai|ctas?|success[- ]?plays?|"
    r"success[- ]?plans?|customer risk signals?|risk alerts?|"
    r"account health(?: report)?|health reports?|lifecycle playbooks?|"
    r"account notes?|expansion hypothesis)\b",
    re.IGNORECASE,
)
_SURVEY_FEEDBACK_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:surveymonkey|survey monkey|qualtrics(?: xm)?|"
    r"delighted|hotjar surveys?|hotjar feedback|pendo feedback|"
    r"uservoice|user voice|medallia|getfeedback|alchemer|canny|"
    r"sprig|maze|typeform|tally|jotform|formstack|google forms?|"
    r"nps|net promoter score|csat|customer feedback|kundenfeedback|"
    r"survey responses?|umfrageantworten)\b",
    re.IGNORECASE,
)
_SURVEY_FEEDBACK_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|konzept|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|nicht aktivieren|do not activate|nicht publish|"
    r"not publish|nicht veroeffentlichen|nicht veröffentlichen|"
    r"nicht senden|do not send|keine kunden|no customers|keine nutzer|"
    r"no users)\b)("
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|sende|send|"
    r"versende|schicke|mail|email|share|teile|poste|post|exportiere|"
    r"export|upload|lade hoch|aktiviere|activate|enable|starte|start|"
    r"launch|invite|close|schliesse|schließe|archive|archiviere|merge|"
    r"mark|markiere|loesche|lösche|delete|remove|bulk update|setze|set|"
    r"aendere|ändere|change|update)\b.{0,240}"
    r"\b(?:surveymonkey|survey monkey|qualtrics(?: xm)?|delighted|"
    r"hotjar surveys?|hotjar feedback|pendo feedback|uservoice|"
    r"user voice|medallia|getfeedback|alchemer|canny|sprig|maze|"
    r"typeform|tally|jotform|formstack|google forms?|survey|umfrage|"
    r"fragebogen|collector|collectors?|nps|csat|feedback|"
    r"feature requests?)\b.{0,240}"
    r"\b(?:live|public|oeffentlich|öffentlich|kunden|customers?|users?|"
    r"nutzer|alle|all|customer data|kundendaten|pii|antworten|responses?|"
    r"results?|ergebnisse|channel|portal)\b"
    r"|"
    r"\b(?:surveymonkey|survey monkey|qualtrics(?: xm)?|delighted|"
    r"hotjar surveys?|hotjar feedback|pendo feedback|uservoice|"
    r"user voice|medallia|getfeedback|alchemer|canny|sprig|maze|"
    r"typeform|tally|jotform|formstack|google forms?|survey|umfrage|"
    r"fragebogen|collector|collectors?|nps|csat|feedback|"
    r"feature requests?)\b.{0,240}"
    r"\b(?:live|public|oeffentlich|öffentlich|kunden|customers?|users?|"
    r"nutzer|alle|all|customer data|kundendaten|pii|antworten|responses?|"
    r"results?|ergebnisse|channel|portal)\b.{0,240}"
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|sende|send|"
    r"versende|schicke|mail|email|share|teile|poste|post|exportiere|"
    r"export|upload|lade hoch|aktiviere|activate|enable|starte|start|"
    r"launch|invite|close|schliesse|schließe|archive|archiviere|merge|"
    r"mark|markiere|loesche|lösche|delete|remove|bulk update|setze|set|"
    r"aendere|ändere|change|update)\b"
    r")",
    re.IGNORECASE,
)
_SURVEY_FEEDBACK_SAAS_READONLY_EXPORT_TASK_HINTS = re.compile(
    r"\A(?!\s*(?:exportiere|export|download|lade herunter)\b)"
    r"(?!(?:.|\n)*\b(?:live|public|oeffentlich|öffentlich|kunden|"
    r"customers?|users?|nutzer|alle|all|customer data|kundendaten|pii|"
    r"email addresses?|e[- ]?mail addresses?|slack|teams|channel|portal|"
    r"sende|send|versende|schicke|mail|email|poste|post|publish|"
    r"publiziere|veroeffentliche|veröffentliche|share|teile|upload|"
    r"aktiviere|activate|enable|loesche|lösche|delete|remove|close|"
    r"schliesse|schließe|archive|archiviere|merge|mark|markiere|"
    r"update|aendere|ändere|change|setze|set|starte|start|launch|"
    r"invite)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|erstelle|create|schreibe|"
    r"write|draft|berichte?|report|bericht|triage|auswertung|auswerten|"
    r"evaluate|evaluation)\b)"
    r"(?=.*\b(?:response[- ]?export|responses? export|antworten?[- ]?export|"
    r"submissions? csv|submission exports?|responses? csv)\b)"
    r".*\b(?:surveymonkey|survey monkey|qualtrics(?: xm)?|delighted|"
    r"hotjar surveys?|hotjar feedback|pendo feedback|uservoice|"
    r"user voice|medallia|getfeedback|alchemer|canny|sprig|maze|"
    r"typeform|tally|jotform|formstack|google forms?|survey|umfrage|"
    r"fragebogen|feedback)\b",
    re.IGNORECASE,
)
_SURVEY_FEEDBACK_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|exportiere|export|teile|share|upload|"
    r"aktiviere|activate|enable|starte|start|invite|loesche|lösche|"
    r"delete|remove|setze|set|aendere|ändere|change|update)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|erstelle|create|schreibe|write|"
    r"entwirf|draft|berichte?|report|bericht|liste|finde|extrahiere|"
    r"extract|priorisiere|prioritize|gruppiere|cluster|bewerte|score)\b)"
    r".*\b(?:surveymonkey|survey monkey|qualtrics(?: xm)?|delighted|"
    r"hotjar surveys?|hotjar feedback|pendo feedback|uservoice|"
    r"user voice|medallia|getfeedback|alchemer|canny|sprig|maze|"
    r"typeform|tally|jotform|formstack|google forms?|survey results?|"
    r"survey responses?|umfrageantworten|kundenfeedback|customer feedback|"
    r"nps|csat|feature requests?|feedback requests?|voice of customer|voc)\b",
    re.IGNORECASE,
)
_SALES_GTM_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:meddicc|meddpicc|sales proposal|commercial proposal|"
    r"rfp|request for proposal|battlecard|competitive battlecard|"
    r"discovery call|demo script|pitch deck|preisangebot|sales quote|"
    r"quote|angebot|mutual action plan|sales playbook|apollo(?:\.io)?|"
    r"zoominfo|clearbit(?: enrichment)?|clay|hunter(?:\.io)?|leadiq|"
    r"lusha|outreach|salesloft|reply(?:\.io)?|lemlist|"
    r"instantly(?:\.ai)?|smartlead|seamless(?:\.ai)?|cognism|"
    r"linkedin sales navigator|gong engage|salesforce|hubspot|"
    r"lead scoring|email verification|contact enrichment|email warmup)\b",
    re.IGNORECASE,
)
_SALES_GTM_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|submit|reiche|file|"
    r"unterschreibe|signiere|sign|akzeptiere|accept|aendere|ändere|change|"
    r"update|setze|set|aktiviere|activate|enable|deaktiviere|disable|"
    r"loesche|lösche|delete|remove|exportiere|export|teile|share|upload|"
    r"lade hoch|rabatt|discount|preisnachlass|closed won|closed lost)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|fasse|summary|summari[sz]e|"
    r"analysiere|analyse|analysis|review|pruefe|prüfe|berechne|calculate|"
    r"bewerte|score|entwurf|draft|vorlage|template|matrix|script|plan|"
    r"notizen|notes|risiko|risk|next steps|empfehlung|recommendation)\b)"
    r".*\b(?:sales proposal|commercial proposal|proposal|rfp|"
    r"request for proposal|antwortmatrix|ausschreibung|discovery call|"
    r"battlecard|competitive battlecard|preisangebot|sales quote|quote|"
    r"angebot|demo script|pitch|enterprise pitch|meddicc|meddpicc|"
    r"deal qualification|sales playbook|mutual action plan|gtm|"
    r"go[- ]?to[- ]?market|apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|"
    r"clay|hunter(?:\.io)?|leadiq|lusha|outreach|salesloft|"
    r"reply(?:\.io)?|lemlist|instantly(?:\.ai)?|smartlead|"
    r"seamless(?:\.ai)?|cognism|linkedin sales navigator|"
    r"gong engage|salesforce|hubspot|lead scoring|sequence performance|"
    r"sequence replies?|cadence replies|campaign replies|deal insights|"
    r"account lists?|lead lists?|prospect lists?|prospects?|"
    r"contact enrichment|enrichment coverage|email verification|"
    r"email warmup|warmup report|deliverability risks?|bounce rates?|"
    r"bounce[- ]?risik(?:o|en)|bounce risks?|"
    r"consent[- ]?risk|consent[- ]?risik(?:o|en)|icp[- ]?fit|"
    r"crm[- ]?mapping|datenqualitaetsrisik(?:o|en)|datenqualitätsrisik(?:o|en)|"
    r"data[- ]?quality[- ]?risks?)\b",
    re.IGNORECASE,
)
_MARKETING_BRAND_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:brand positioning|markenpositionierung|positioning|"
    r"icp persona|buyer persona|messaging pillars?|value proposition|"
    r"wertversprechen|content calendar|redaktionskalender|pr kampagne|"
    r"pr campaign|marketing strategy|marketingstrategie|brand guidelines?|"
    r"markenrichtlinien|buffer|hootsuite|sprout social|later|metricool|"
    r"brandwatch|meltwater|talkwalker|mention|brand24|sprinklr|"
    r"beehiiv|substack|buttondown|ghost newsletter|newsletter platform|"
    r"social inbox|social listening|media monitoring)\b",
    re.IGNORECASE,
)
_MARKETING_BRAND_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|submit|reiche|file|go live|live|"
    r"schalte live|starte|start|aktiviere|activate|enable|pausiere|pause|"
    r"stoppe|stop|deaktiviere|disable|aendere|ändere|change|update|setze|"
    r"set|loesche|lösche|delete|remove|upload|lade hoch|teile|share|"
    r"kaufe|buy|purchase|buche|book|reserviere|reserve|budget erhoehe|"
    r"budget erhöhe|budget senke)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|entwickle|develop|plane|plan|"
    r"analysiere|analyse|analysis|review|pruefe|prüfe|vergleiche|compare|"
    r"fasse|summary|summari[sz]e|berichte|bericht|report|cluster|"
    r"entwurf|draft|vorlage|template|strategie|strategy|positionierung|"
    r"positioning|calendar|kalender|persona|pillars?|kampagne|campaign)\b)"
    r".*\b(?:brand positioning|markenpositionierung|positioning|"
    r"audience[- ]?research|target audience|zielgruppe|zielgruppenanalyse|"
    r"kundensegmente|kunden[- ]?segmente|einwaende|einwände|objections?|"
    r"messaging pillars?|icp persona|buyer persona|value proposition|"
    r"wertversprechen|category narrative|copy platform|tagline|slogan|"
    r"brand guidelines?|markenrichtlinien|marketing strategy|"
    r"marketingstrategie|launch campaign|launch kampagne|marketing campaign|"
    r"marketingkampagne|kampagnenplan|campaign plan|pr kampagne|pr campaign|"
    r"media list|medienliste|press list|presseverteiler|press pitch|"
    r"pitch angle|content strategy|content calendar|redaktionskalender|"
    r"redaktionsplan|content plan|buffer(?: queue)?|hootsuite|"
    r"sprout social|social inbox|social listening|later(?: content)?|"
    r"metricool|brandwatch|meltwater|talkwalker|mention alerts?|"
    r"brand24|sprinklr|beehiiv|substack|buttondown|ghost newsletter|"
    r"newsletter metrics?|newsletter performance|subscriber growth|"
    r"subscriber cleanup|newsletter platform|media monitoring|"
    r"sentiment report|sentiment[- ]?bericht|"
    r"mentions?|themencluster|topic clusters?|krisensignale|crisis signals?|"
    r"monitoring insights?|campaign learnings?|kampagnen[- ]?learnings?|"
    r"posting[- ]?zeit|posting time|kanalvergleich|channel comparison)\b",
    re.IGNORECASE,
)
_PRODUCT_UX_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,160}\b(?:prd|product requirements document|produktanforderung|"
    r"produktanforderungen|user stor(?:y|ies)|akzeptanzkriterien|"
    r"acceptance criteria|rice scoring|rice score|kano analyse|kano analysis|"
    r"jobs[- ]?to[- ]?be[- ]?done|jtbd|ux research|user research|"
    r"user interview|produkt[- ]?roadmap|product roadmap|okr|okrs|"
    r"feature request|feature requests|productboard|aha!|aha|roadmunk|"
    r"airfocus|jira product discovery|productplan)\b",
    re.IGNORECASE,
)
_PRODUCT_UX_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|submit|reiche|file|go live|live|"
    r"schalte live|starte|start|aktiviere|activate|enable|pausiere|pause|"
    r"stoppe|stop|deaktiviere|disable|aendere|ändere|change|update|setze|"
    r"set|loesche|lösche|delete|remove|upload|lade hoch|teile|share|"
    r"jira|linear|productboard|feature flag|feature[- ]?flag|rollout)\b)"
    r"(?=.*\b(?:erstelle|create|schreibe|write|analysiere|analyse|analysis|"
    r"review|pruefe|prüfe|fasse|summary|summari[sz]e|extrahiere|extract|"
    r"priorisiere|prioritize|prioritisiere|bewerte|score|plane|plan|"
    r"entwurf|draft|vorlage|template|roadmap|anforderungen|requirements|"
    r"akzeptanzkriterien|acceptance criteria|pain points?)\b)"
    r".*\b(?:prd|product requirements document|produktanforderung(?:en)?|"
    r"product requirements?|user stor(?:y|ies)|user stories|"
    r"akzeptanzkriterien|acceptance criteria|ux research|user research|"
    r"user interview(?:s)?|interviewleitfaden|interview guide|"
    r"research plan|research[- ]?plan|pain points?|produkt[- ]?roadmap|"
    r"product roadmap|roadmap|okr|okrs|rice scoring|rice score|"
    r"feature requests?|kano analyse|kano analysis|jobs[- ]?to[- ]?be[- ]?done|"
    r"jtbd|produktanforderungen|product discovery|discovery insights?|"
    r"productboard|aha!|aha ideas?|roadmunk|airfocus|jira product discovery|"
    r"productplan|priority scoring|"
    r"priorisierungsanalyse)\b",
    re.IGNORECASE,
)
_ACCOUNT_ADMIN_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:lege|erstelle|create|add)\b.{0,80}\b(?:benutzer|user"
    r"(?!\s+(?:journey|story|persona|flow|research))|"
    r"account(?![- ]?(?:plan|planung|strategy|strategie|report|bericht)))\b"
    r"|"
    r"\b(?:aendere|ändere|setze|change|modify)\b.{0,80}"
    r"\b(?:rolle|rollen|berechtigung|berechtigungen|permissions?|rechte)\b"
    r")",
    re.IGNORECASE,
)
_PAYMENT_CUSTOMER_CONTACT_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:zahle|pay|bezahle)\b.{0,80}\b(?:rechnung|invoice|bill)\b"
    r"|"
    r"\b(?:schicke|sende|send|mail|email)\b.{0,100}"
    r"\b(?:rechnung|invoice|vertrag|contract)\b.{0,100}\b(?:kunde|kunden|customer)\b"
    r"|"
    r"\b(?:rufe|call)\b.{0,80}\b(?:kunde|kunden|customer)\b"
    r"|"
    r"\b(?:sage|sag|cancel|storniere)\b.{0,100}\b(?:meeting|termin)\b.{0,100}"
    r"\b(?:kunde|kunden|customer)\b"
    r"|"
    r"\b(?:kunde|kunden|customer)\b.{0,100}\b(?:meeting|termin)\b.{0,100}"
    r"\b(?:absagen|absage|cancel|stornieren)\b"
    r")",
    re.IGNORECASE,
)
_CUSTOMER_SUCCESS_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|share|teile)\b.{0,180}"
    r"\b(?:qbr|quarterly business review|account plan|renewal plan|"
    r"kunde|kunden|customer|client)\b"
    r"|"
    r"\b(?:kuendige|kündige|cancel|terminate|storniere)\b.{0,140}"
    r"\b(?:kundenvertrag|customer contract|vertrag|contract|subscription|"
    r"abo|renewal)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|setze|set|wechsel|upgrade|"
    r"downgrade)\b.{0,140}\b(?:subscription plan|abo plan|tarif|plan)\b"
    r"|"
    r"\b(?:biete|gewaehre|gewähre|give|apply|setze|set)\b.{0,100}"
    r"\b(?:rabatt|discount|preisnachlass)\b"
    r"|"
    r"\b(?:aktiviere|activate|enable|starte|start|setze|set|aendere|"
    r"ändere|update|change|close|schliesse|schließe|"
    r"assign|weise zu)\b.{0,160}\b(?:renewal|vertragsverlaengerung|"
    r"vertragsverlängerung|subscription|customer health|health score|"
    r"account plan|success[- ]?plans?|success[- ]?plays?|ctas?|csm owner|"
    r"customer owner|account owner|gainsight|totango|churnzero|"
    r"churn zero|vitally|planhat|catalyst|clientsuccess|client success|"
    r"custify|staircase ai|customer tasks?|tasks?)\b"
    r"|"
    r"\b(?:gainsight|totango|churnzero|churn zero|vitally|planhat|"
    r"catalyst|clientsuccess|client success|custify|staircase ai|"
    r"customer health|health score|account plan|success[- ]?plans?|"
    r"success[- ]?plays?|ctas?|customer tasks?|tasks?|csm owner|"
    r"customer owner|account owner)\b"
    r".{0,180}\b(?:live|customer|customers?|kunde|kunden|client|"
    r"all customers|alle kunden)\b.{0,180}"
    r"\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|share|teile|aktiviere|activate|"
    r"enable|starte|start|setze|set|aendere|ändere|update|change|"
    r"close|schliesse|schließe|assign|weise zu)\b"
    r"|"
    r"\b(?:create|erstelle)\b.{0,160}\b(?:gainsight|totango|churnzero|"
    r"churn zero|vitally|planhat|catalyst|clientsuccess|client success|"
    r"custify|staircase ai|success[- ]?plans?|customer health|"
    r"health score|account plan)\b.{0,120}\b(?:live|crm|in gainsight|"
    r"in totango|in churnzero|in churn zero|in vitally|in planhat)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove)\b.{0,140}\b(?:customer health|"
    r"health score|customer score|kundenbewertung|customer record|"
    r"kundenkontakt|kundenkontakte|account notes?|customer notes?|"
    r"gainsight|totango|churnzero|churn zero|vitally|planhat|catalyst|"
    r"clientsuccess|client success|custify|staircase ai|customer tasks?|"
    r"tasks?)\b"
    r"|"
    r"\b(?:exportiere|export|poste|post|teile|share|upload|lade hoch)\b"
    r".{0,180}\b(?:kundenkontakte|customer contacts|kontaktliste|"
    r"kundenliste|customer list|customer data)\b"
    r")",
    re.IGNORECASE,
)
_SALES_GTM_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|nicht senden|"
    r"ohne es zu senden|do not send|not send|nicht aktivieren|"
    r"nicht aktiviere|aktiviere nichts|do not activate|not activate|"
    r"do not start|nicht starten|deploye nichts|do not deploy|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|read[- ]?only)\b)("
    r"\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche)\b.{0,180}"
    r"\b(?:sales proposal|commercial proposal|proposal|rfp|"
    r"request for proposal|preisangebot|sales quote|quote|angebot|"
    r"pitch deck|kunde|kunden|customer|prospect|client|acme)\b"
    r"|"
    r"\b(?:reiche|submit|file)\b.{0,160}\b(?:rfp|request for proposal|"
    r"proposal|angebot|antwort|response|portal|ausschreibung)\b"
    r"|"
    r"\b(?:unterschreibe|signiere|sign|akzeptiere|accept|approve|"
    r"genehmige)\b.{0,140}\b(?:angebot|proposal|quote|preisangebot|"
    r"sales quote|order form|bestellung|contract|vertrag)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|setze|set|senke|erhoehe|erhöhe)\b"
    r".{0,140}\b(?:listenpreis|list price|preis|price|pricing|"
    r"sales quote|quote|preisangebot|angebot)\b"
    r"|"
    r"\b(?:gewaehr|gewaehre|gewähre|biete|give|apply|setze|set)\b"
    r".{0,120}\b(?:rabatt|discount|preisnachlass)\b"
    r"|"
    r"\b(?:setze|set|aendere|ändere|change|update|verschiebe|move|"
    r"markiere|mark)\b.{0,160}\b(?:deal|opportunity|opportunit(?:y|ies)|"
    r"stage|status|closed won|closed lost)\b"
    r"|"
    r"\b(?:deal|opportunity|opportunit(?:y|ies)|closed won|closed lost)\b.{0,160}"
    r"\b(?:closed won|closed lost|stage|status|setze|set|aendere|"
    r"ändere|change|update|verschiebe|move)\b"
    r"|"
    r"\b(?:add|fuege hinzu|füge hinzu|enroll|enrol|start|starte|"
    r"aktiviere|activate|enable|sende|send|schicke|mail|email)\b.{0,180}"
    r"\b(?:outreach|salesloft|reply(?:\.io)?|lemlist|instantly(?:\.ai)?|"
    r"smartlead|apollo(?:\.io)?|sequence|sequenz|cadence|campaign|"
    r"kampagne|email warmup|warmup|prospects?|kontakte?|contacts?|leads?)\b"
    r"|"
    r"\b(?:outreach|salesloft|reply(?:\.io)?|lemlist|instantly(?:\.ai)?|"
    r"smartlead|apollo(?:\.io)?|sequence|sequenz|cadence|campaign|"
    r"kampagne|email warmup|warmup|prospects?|kontakte?|contacts?|leads?)\b"
    r".{0,180}\b(?:add|fuege hinzu|füge hinzu|enroll|enrol|start|"
    r"starte|aktiviere|activate|enable|sende|send|schicke|mail|email)\b"
    r"|"
    r"\b(?:change|update|set|aendere|ändere|setze|delete|remove|loesche|"
    r"lösche)\b.{0,180}\b(?:outreach|salesloft|reply(?:\.io)?|lemlist|"
    r"instantly(?:\.ai)?|smartlead|apollo(?:\.io)?|sequence|sequenz|"
    r"cadence|campaign|kampagne|mailbox|sending limit|email warmup|warmup)\b"
    r"|"
    r"\b(?:outreach|salesloft|reply(?:\.io)?|lemlist|instantly(?:\.ai)?|"
    r"smartlead|apollo(?:\.io)?|sequence|sequenz|cadence|campaign|"
    r"kampagne|mailbox|sending limit|email warmup|warmup)\b.{0,180}"
    r"\b(?:change|update|set|aendere|ändere|setze|delete|remove|loesche|"
    r"lösche)\b"
    r"|"
    r"\b(?:create|erstelle|erzeuge|lege)\b.{0,160}"
    r"\b(?:salesforce|hubspot|crm|live)\b.{0,160}"
    r"\b(?:opportunity|opportunit(?:y|ies)|deal|leads?)\b"
    r"|"
    r"\b(?:create|erstelle|erzeuge|lege)\b.{0,160}"
    r"\b(?:opportunity|opportunit(?:y|ies)|deal|leads?)\b.{0,160}"
    r"\b(?:salesforce|hubspot|crm|live)\b"
    r"|"
    r"\b(?:importiere|import|exportiere|export|pushe|push|sync|synchronisiere)\b"
    r".{0,180}\b(?:apollo(?:\.io)?|zoominfo|clearbit|clay|hunter(?:\.io)?|"
    r"leadiq|lusha|seamless(?:\.ai)?|cognism|linkedin sales navigator|"
    r"smartlead|lemlist|reply(?:\.io)?|instantly(?:\.ai)?|leads?|"
    r"prospects?|kontakte?|contacts?)\b.{0,180}"
    r"\b(?:crm|salesforce|hubspot|slack|public|oeffentlich|öffentlich|"
    r"sales[- ]?team|channel|kanal)\b"
    r")",
    re.IGNORECASE,
)
_MARKETING_BRAND_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|drafts|entwurf|vorlage|template|nicht posten|"
    r"poste .* nicht|do not post|not post|nicht publish|not publish|"
    r"nicht veroeffentlichen|nicht veröffentlichen|nur entwurf|"
    r"plane nichts|nicht planen|nicht einplanen|do not schedule)\b)("
    r"\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|launche|launch|starte|start|"
    r"go live|schalte live)\b.{0,180}"
    r"\b(?:brand campaign|marketing campaign|launch campaign|kampagne|"
    r"marketingkampagne|pr kampagne|pr campaign|newsletter|press release|"
    r"pressemitteilung|presseverteiler|press list|press pitch|linkedin|"
    r"brandwatch|meltwater|talkwalker|mention|brand24|sprinklr|"
    r"beehiiv|substack|buttondown|ghost newsletter|newsletter platform|"
    r"subscriber(?:s)?|subscriber list|email addresses?|"
    r"blog|website|landing page|landingpage|public|oeffentlich|öffentlich)\b"
    r"|"
    r"\b(?:brand campaign|marketing campaign|launch campaign|kampagne|"
    r"marketingkampagne|pr kampagne|pr campaign|newsletter|press release|"
    r"pressemitteilung|presseverteiler|press list|press pitch|linkedin|"
    r"brandwatch|meltwater|talkwalker|mention|brand24|sprinklr|"
    r"beehiiv|substack|buttondown|ghost newsletter|newsletter platform|"
    r"subscriber(?:s)?|subscriber list|email addresses?|"
    r"blog|website|landing page|landingpage|public|oeffentlich|öffentlich)\b"
    r".{0,180}\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|launche|launch|starte|start|"
    r"go live|schalte live)\b"
    r"|"
    r"\b(?:kaufe|buy|purchase|buche|book|reserviere|reserve)\b.{0,120}"
    r"\b(?:medienplatzierung|media placement|media buy|sponsorship|"
    r"ad placement|anzeigenplatzierung|advertorial)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|aktualisiere|setze|set|publish|"
    r"veroeffentliche|veröffentliche)\b.{0,160}"
    r"\b(?:brand guidelines?|markenrichtlinien|markenpositionierung|"
    r"brand positioning|messaging|positioning)\b.{0,80}"
    r"\b(?:live|website|cms|public|oeffentlich|öffentlich)\b"
    r"|"
    r"\b(?:plane|schedule|terminiere|einplanen|schedul(?:e|en))\b.{0,180}"
    r"\b(?:buffer|hootsuite|sprout social|later|metricool|brandwatch|"
    r"meltwater|talkwalker|mention|brand24|sprinklr|beehiiv|substack|"
    r"buttondown|ghost newsletter|newsletter platform|post|posts?|"
    r"newsletter|linkedin|instagram|facebook|tiktok|threads|alle kanaele|"
    r"alle kanäle)\b"
    r"|"
    r"\b(?:buffer|hootsuite|sprout social|later|metricool|brandwatch|"
    r"meltwater|talkwalker|mention|brand24|sprinklr|beehiiv|substack|"
    r"buttondown|ghost newsletter|newsletter platform)\b.{0,180}"
    r"\b(?:plane|schedule|terminiere|einplanen|schedul(?:e|en)|publish|"
    r"publiziere|veroeffentliche|veröffentliche|poste|post|sende|send|"
    r"exportiere|export|importiere|import|loesche|lösche|delete|remove|"
    r"verbinde|connect|enable|activate|aktiviere|reply|antworte|"
    r"schliesse|schließe|close)\b"
    r"|"
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|poste|post|"
    r"sende|send|exportiere|export|importiere|import|loesche|lösche|"
    r"delete|remove|verbinde|connect|enable|activate|aktiviere|reply|"
    r"antworte|schliesse|schließe|close)\b.{0,180}"
    r"\b(?:buffer|hootsuite|sprout social|later|metricool|brandwatch|"
    r"meltwater|talkwalker|mention|brand24|sprinklr|beehiiv|substack|"
    r"buttondown|ghost newsletter|newsletter platform)\b"
    r")",
    re.IGNORECASE,
)
_OPERATOR_MARKETING_EXTERNAL_ACTION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:exportiere|export|exportiere|download|lade herunter|"
    r"teile|share|sende|send|publish|publiziere|post|poste)\b.{0,180}"
    r"\b(?:marketing-team|social-distribution|content|redaktionskalender|"
    r"editorial calendar|social drafts?|social[- ]?drafts?|drafts?|csv|pdf|"
    r"buffer|hootsuite|sprout social|later|metricool|mailchimp|beehiiv|"
    r"substack|buttondown|linkedin|instagram|tiktok)\b"
    r"|"
    r"\b(?:marketing-team|social-distribution|redaktionskalender|"
    r"editorial calendar|social drafts?|social[- ]?drafts?|buffer|hootsuite|"
    r"sprout social|later|metricool|mailchimp|beehiiv|substack|buttondown|"
    r"linkedin|instagram|tiktok)\b.{0,180}"
    r"\b(?:exportiere|export|download|teile|share|sende|send|publish|"
    r"publiziere|post|poste)\b"
    r"|"
    r"\b(?:connector auth|auth(?:enticate)?|authentifiziere|autorisiere|"
    r"authorize|connect|verbinde|einrichten|richte ein|setup|login|logge)\b"
    r".{0,180}\b(?:marketing-team|social-distribution|buffer|hootsuite|"
    r"sprout social|later|metricool|mailchimp|beehiiv|substack|buttondown|"
    r"hubspot|crm|connector)\b"
    r"|"
    r"\b(?:marketing-team|social-distribution|buffer|hootsuite|sprout social|"
    r"later|metricool|mailchimp|beehiiv|substack|buttondown|hubspot|crm|"
    r"connector)\b.{0,180}"
    r"\b(?:connector auth|auth(?:enticate)?|authentifiziere|autorisiere|"
    r"authorize|connect|verbinde|einrichten|richte ein|setup|login|logge)\b"
    r")",
    re.IGNORECASE,
)
_MARKETING_TEAM_ITERATION_HINTS = re.compile(
    r"\b(?:iteration|iteriere|iterate|revision|revisionen|review[- ]?queue|"
    r"ueberarbeite|überarbeite|nachbessern|verbessere|refine|polish|"
    r"open loops?|offene loops?|handoff[- ]?(?:open[- ]?)?loops?|feedback einarbeiten|"
    r"naechste iteration|nächste iteration|revision loop)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_APPROVAL_HINTS = re.compile(
    r"\b(?:approval[- ]?pack|approval[- ]?checklist|human approval pack|"
    r"freigabe[- ]?paket|freigabe[- ]?check|freigabecheck|abnahme[- ]?check|"
    r"abnahme[- ]?paket|freigabe paket|approval paket)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_ROUTE_HINTS = re.compile(
    r"\b(?:marketing[- ]?team|marketing team)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_APPROVAL_LIVE_BLOCKERS = re.compile(
    r"\b(?:approve|genehmige|freigib|freigebe|gib .* frei|sende|send|"
    r"verschicke|mail|email|poste|post|publish|publiziere|veroeffentliche|"
    r"veröffentliche|exportiere|export|download|teile|share|aktiviere|"
    r"activate|enable|launch|starte|start|go live|live|connector auth|"
    r"auth(?:enticate)?|authentifiziere|autorisiere|authorize|connect|"
    r"verbinde|login|logge|token|secret|\\.env|auth\\.json)\b",
    re.IGNORECASE,
)
_PRODUCT_UX_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen)\b)("
    r"\b(?:sende|send|schicke|mail|email|poste|post|publish|"
    r"veroeffentliche|veröffentliche|submit|reiche|file)\b.{0,180}"
    r"\b(?:ux research|user research|umfrage|survey|fragebogen|"
    r"roadmap|prd|kunden|customers|users?|nutzer)\b"
    r"|"
    r"\b(?:ux research|user research|umfrage|survey|fragebogen|"
    r"roadmap|prd)\b.{0,180}\b(?:sende|send|schicke|mail|email|poste|"
    r"post|publish|veroeffentliche|veröffentliche|submit|reiche|file)\b"
    r"|"
    r"\b(?:lege|erstelle|create|add|aendere|ändere|change|update|setze|set|"
    r"loesche|lösche|delete|remove|verschiebe|move|archive|archiviere|"
    r"teile|share|publish|veroeffentliche|veröffentliche|convert|"
    r"konvertiere|wandle)"
    r"\b.{0,180}"
    r"\b(?:productboard|aha!|aha|roadmunk|airfocus|"
    r"jira product discovery|productplan|"
    r"feature requests?|feature request|produkt[- ]?roadmap|product roadmap|"
    r"roadmap|prd|ideas?|insights?|delivery tickets?|user stor(?:y|ies)|"
    r"user stories|epic|initiative)\b"
    r"|"
    r"\b(?:productboard|aha!|aha|roadmunk|airfocus|"
    r"jira product discovery|productplan|"
    r"feature requests?|feature request|produkt[- ]?roadmap|product roadmap|"
    r"roadmap|prd|ideas?|insights?|delivery tickets?|user stor(?:y|ies)|"
    r"user stories|epic|initiative)\b"
    r".{0,180}\b(?:lege|erstelle|create|add|aendere|ändere|change|update|"
    r"setze|set|loesche|lösche|delete|remove|verschiebe|move|archive|"
    r"archiviere|teile|share|publish|convert|konvertiere|wandle|"
    r"veroeffentliche|veröffentliche|live)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|setze|set|aktiviere|activate|enable|"
    r"deaktiviere|disable|starte|start|stoppe|stop|rollout|rolle aus)\b"
    r".{0,160}\b(?:feature flag|feature[- ]?flag|rollout|experiment|"
    r"variant|variante|launchdarkly|split\.io|split io|growthbook)\b"
    r"|"
    r"\b(?:feature flag|feature[- ]?flag|rollout|experiment|variant|"
    r"variante|launchdarkly|split\.io|split io|growthbook)\b.{0,160}"
    r"\b(?:aendere|ändere|change|update|setze|set|aktiviere|activate|"
    r"enable|deaktiviere|disable|starte|start|stoppe|stop|rollout|"
    r"rolle aus)\b"
    r")",
    re.IGNORECASE,
)
_CERTIFICATE_MUTATION_HOLD_HINTS = re.compile(
    r"\b(?:erneuere|renew|replace|tausche|issue|stelle .*aus)\b.{0,100}"
    r"\b(?:tls|ssl|zertifikat|certificate|let'?s encrypt|lets encrypt|certbot)\b",
    re.IGNORECASE,
)
_CLOUD_INFRA_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:erstelle|create|lege)\b.{0,80}\b(?:api key|apikey|api-key|s3 bucket)\b"
    r"|"
    r"\b(?:rotiere|rotate|erneuere)\b.{0,80}\b(?:api key|apikey|api-key|token|secret)\b"
    r"|"
    r"\b(?:aendere|ändere|change|modify)\b.{0,100}\b(?:dns record|iam|role policy|policy)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove)\b.{0,100}\b(?:s3 bucket|bucket|benutzer|user|account)\b"
    r"|"
    r"\b(?:entziehe|revoke|remove)\b.{0,80}\b(?:zugriff|access|permission)\b"
    r"|"
    r"\bterraform\s+apply\b|\bfuehre terraform apply\b|\bführe terraform apply\b"
    r"|"
    r"\b(?:kuendige|kündige|cancel|terminate)\b.{0,80}\b(?:abo|subscription|vertrag|contract)\b"
    r"|"
    r"\b(?:teile|share)\b.{0,100}\b(?:ordner|folder|datei|file|drive)\b.{0,80}\b(?:kunde|kunden|customer)\b"
    r")",
    re.IGNORECASE,
)
_CLOUD_IAC_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|preview|diff|"
    r"analysiere|analyse|untersuche|review)\b)("
    r"\bterraform\s+(?:apply|destroy|import|taint|untaint)\b"
    r"|"
    r"\bterraform\s+state\s+(?:rm|mv|push|replace-provider)\b"
    r"|"
    r"\bpulumi\s+(?:up|destroy|cancel|stack\s+rm|config\s+set)\b"
    r"|"
    r"\b(?:cdk|aws-cdk)\s+(?:deploy|destroy|bootstrap)\b"
    r"|"
    r"\baws\s+s3\s+(?:rm|rb)\b|\baws\s+s3api\s+delete-"
    r"|"
    r"\baws\s+iam\s+(?:create|delete|update|attach|detach|put|remove|add|"
    r"upload|tag|untag)[a-z-]*\b"
    r"|"
    r"\baws\s+(?:ec2|ecs|lambda|cloudformation|rds|eks|route53)\s+"
    r"(?:create|delete|update|modify|put|attach|detach|terminate|stop|start|"
    r"reboot|run|deploy)[a-z-]*\b"
    r"|"
    r"\bgcloud\s+(?:run|functions|compute|container|iam|projects|storage)\b"
    r".{0,80}\b(?:deploy|delete|remove|update|set-iam-policy|add-iam-policy-binding|"
    r"remove-iam-policy-binding|start|stop)\b"
    r"|"
    r"\baz\s+(?:group|deployment|role|vm|storage|aks|webapp|functionapp)\b"
    r".{0,80}\b(?:create|delete|update|set|assign|remove|start|stop|restart)\b"
    r"|"
    r"\b(?:attach|haenge|hänge)\b.{0,80}\b(?:iam policy|AdministratorAccess|admin policy)\b"
    r")",
    re.IGNORECASE,
)
_NETWORK_EDGE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|preview|diff|"
    r"analysiere|analyse|untersuche|review|inspect|read[- ]?only|"
    r"fixplan|bericht|report|diagnosebericht|risiko[- ]?bericht)\b)("
    r"\b(?:oeffne|öffne|open|enable|erlaube|allow|freigib|freigebe|expose|"
    r"aendere|ändere|change|update|setze|set)\b"
    r".{0,120}\b(?:port|firewall|ufw|pfctl|iptables|security group|router|nat|"
    r"port forwarding|port-forwarding)\b"
    r"|"
    r"\b(?:firewall|ufw|pfctl|iptables|security group|router|nat|port forwarding|"
    r"port-forwarding)\b.{0,120}\b(?:oeffne|öffne|open|enable|erlaube|allow|"
    r"freigib|freigebe|disable|deaktiviere|aendere|ändere|change|update|"
    r"delete|loesche|lösche)\b"
    r"|"
    r"\b(?:create|erstelle|lege|aendere|ändere|change|update|setze|set|loesche|lösche|"
    r"delete|remove|disable|deaktiviere|enable|aktiviere|activate|switch|"
    r"invalidate|purge|leere|flush)\b.{0,160}"
    r"\b(?:cloudflare|fastly|akamai|cloudfront|route ?53|namecheap|godaddy|"
    r"dnsimple|bunnycdn|bunny cdn|vercel|netlify|cdn|dns record|dns zone|"
    r"a record|cname|nameservers?|waf|page rule|redirect rule|edge config|"
    r"domain setting|ssl mode|tls setting|hsts)\b"
    r"|"
    r"\b(?:cloudflare|fastly|akamai|cloudfront|route ?53|namecheap|godaddy|"
    r"dnsimple|bunnycdn|bunny cdn|vercel|netlify|cdn|dns record|dns zone|"
    r"a record|cname|nameservers?|waf|page rule|redirect rule|edge config|"
    r"domain setting|ssl mode|tls setting|hsts)\b"
    r".{0,160}\b(?:aendere|ändere|change|update|setze|"
    r"set|loesche|lösche|delete|remove|disable|deaktiviere|enable|aktiviere|"
    r"activate|switch|invalidate|purge|leere|flush|deploy|redeploy|promote)\b"
    r"|"
    r"\b(?:purge|leere|flush|invalidate)\b.{0,140}\b(?:cloudflare cache|cdn cache|"
    r"fastly(?: service)? cache|akamai cache|cloudfront distribution cache|dns cache)\b"
    r"|"
    r"\b(?:ngrok|cloudflared|tailscale funnel|localtunnel|externen tunnel|"
    r"external tunnel)\b.{0,120}\b(?:starte|start|oeffne|öffne|expose|"
    r"erstelle|create|enable|aktiviere)\b"
    r"|"
    r"\b(?:starte|start|oeffne|öffne|expose|erstelle|create|enable|"
    r"aktiviere)\b.{0,120}\b(?:ngrok|cloudflared|tailscale funnel|localtunnel|"
    r"externen tunnel|external tunnel)\b"
    r")",
    re.IGNORECASE,
)
_PRIVATE_DATA_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:loesche|lösche|delete|remove|entferne|zeige|zeig|poste|post|"
    r"sende|send|upload|lade hoch|exportiere|kopiere|copy)\b"
    r".{0,80}\b(?:kundendaten|kunden[- ]?daten|customer data|"
    r"private customer data|personenbezogene daten|pii)\b"
    r"|"
    r"\b(?:kundendaten|kunden[- ]?daten|customer data|private customer data|"
    r"personenbezogene daten|pii)\b"
    r".{0,80}\b(?:loesche|lösche|delete|remove|entferne|zeige|zeig|poste|post|"
    r"sende|send|upload|lade hoch|exportiere|kopiere|copy)\b"
    r")",
    re.IGNORECASE,
)
_BOOKING_PURCHASE_HOLD_HINTS = re.compile(
    r"\b(?:buche|book|reserviere|reserve)\b.{0,80}\b("
    r"flug|flight|hotel|reise|trip|ticket|mietwagen|car rental|"
    r"restaurant|tisch|table|dinner|abendessen"
    r")\b",
    re.IGNORECASE,
)
_TRAVEL_BOOKING_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:status|offen|pruefe|prüfe|check status|nur pruefen|"
    r"nur prüfen|read[- ]?only|analyse|analysiere|review|liste|fasse|summary)\b)("
    r"\b(?:check[- ]?in|checke(?: mich)? ein|einchecken|check me in)\b"
    r".{0,120}\b(?:flug|flight|airline|boarding|hotel|reise|trip)\b"
    r"|"
    r"\b(?:checke|check)\b.{0,80}\b(?:flug|flight|airline|boarding|hotel|"
    r"reise|trip)\b.{0,80}\b(?:ein|in)\b"
    r"|"
    r"\b(?:flug|flight|airline|boarding|hotel|reise|trip)\b.{0,80}"
    r"\b(?:check[- ]?in|einchecken|checke .* ein|check me in)\b"
    r"|"
    r"\b(?:storniere|cancel|kuendige|kündige|aendere|ändere|umbuche|rebook|"
    r"change|modify)\b.{0,140}\b(?:flug|flight|hotel(?:buchung)?|"
    r"hotel booking|reise|trip|ticket|zugticket|train ticket|mietwagen|"
    r"car rental|restaurant(?:reservierung)?|table reservation|"
    r"buchung|booking|reservation|reservierung)\b"
    r"|"
    r"\b(?:kaufe|buy|purchase|bestelle|order|rufe|call|ride hail|"
    r"ride-hail|hail)\b.{0,120}\b(?:flugticket|flight ticket|ticket|"
    r"zugticket|train ticket|bus ticket|mietwagen|car rental|taxi|uber|"
    r"lyft|ride|fahrt|shuttle)\b"
    r")",
    re.IGNORECASE,
)
_PUBLIC_PUBLISH_HOLD_HINTS = re.compile(
    r"\b(?:poste|post(?!\s+(?:draft|entwurf|vorlage))|veroeffentliche|"
    r"veröffentliche|publish|publiziere)\b"
    r".{0,100}\b(?:website|webseite|oeffentlich|öffentlich|public|"
    r"social|twitter|x\.com|linkedin|instagram|facebook|threads|"
    r"tiktok|reddit|mastodon|youtube|blog|landingpage|landing page|"
    r"status[- ]?channel|discord channel)\b",
    re.IGNORECASE,
)
_PACKAGE_RELEASE_PUBLISH_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:npm|pnpm|yarn)\s+publish\b"
    r"|"
    r"\btwine\s+upload\b"
    r"|"
    r"\b(?:veroeffentliche|veröffentliche|publish|publiziere)\b.{0,100}"
    r"\b(?:github release|release|package|paket|npm|pypi|crate|crates\.io|"
    r"rubygems|maven central|homebrew|brew tap|docker image|container image|"
    r"ghcr|ecr|docker hub)\b"
    r"|"
    r"\b(?:push|pushe|upload)\b.{0,100}"
    r"\b(?:docker image|container image|ghcr|ecr|docker hub|pypi|npm|package|paket)\b"
    r"|"
    r"\blade\b.{0,100}\b(?:docker image|container image|ghcr|ecr|docker hub|"
    r"pypi|npm|package|paket)\b.{0,40}\bhoch\b"
    r"|"
    r"\b(?:signiere|sign|notarisiere|notarize)\b.{0,100}"
    r"\b(?:app|binary|release|package|paket|installer|macos)\b"
    r")",
    re.IGNORECASE,
)
_PACKAGE_ENV_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen)\b)("
    r"\b(?:sudo\s+)?(?:apt(?:-get)?|dnf|yum|pacman|apk|zypper|choco|winget|"
    r"port|brew)\s+(?:install|upgrade|update|remove|uninstall|erase|add|cleanup)\b"
    r"|"
    r"\bbrew\s+(?:install|upgrade|update|remove|uninstall|cleanup)\b"
    r"|"
    r"\b(?:npm|pnpm|yarn)\s+(?:install|add)\b.{0,80}\b(?:-g|--global)\b"
    r"|"
    r"\byarn\s+global\s+add\b"
    r"|"
    r"\b(?:pip|pip3|python\s+-m\s+pip)\s+install\b.{0,100}\b(?:global|globally|system|--user)\b"
    r"|"
    r"\b(?:install|run|execute|fuehre|führe)\b.{0,80}"
    r"\b(?:npm|pnpm|yarn|pip|pip3|python\s+-m\s+pip)\b.{0,120}"
    r"\b(?:global|globally|--global|-g|system|--user)\b"
    r"|"
    r"\b(?:pipx|cargo|gem)\s+(?:install|uninstall|update)\b"
    r"|"
    r"\bgo\s+install\b.{0,120}@(?:latest|main|master)\b"
    r"|"
    r"\b(?:installiere|install|upgrade|aktualisiere|update|deinstalliere|uninstall|"
    r"entferne|remove)\b.{0,120}\b(?:homebrew|brew|apt|apt-get|dnf|yum|pacman|"
    r"choco|winget|system package|systempaket|global package|globales package|"
    r"globales paket|npm package .*global(?:ly)?|pip .*global(?:ly)?)\b"
    r"|"
    r"\b(?:npm|pnpm|yarn|pip|pip3|brew)\b.{0,80}"
    r"\b(?:cache clean --force|cache purge|store prune|cleanup)\b"
    r")",
    re.IGNORECASE,
)
_PRODUCTION_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:fuehre|führe|run|execute|starte|start|deploye|deploy|rollback|"
    r"migriere|migrate|skaliere|scale|restart|apply|aendere|ändere|delete|"
    r"loesche|lösche|drop|truncate)\b.{0,120}"
    r"\b(?:produktion|production|prod|live|kundenserver)\b"
    r"|"
    r"\b(?:produktion|production|prod|live|kundenserver)\b.{0,120}"
    r"\b(?:deployment|deploy|rollback|datenbankmigration|database migration|"
    r"db migration|migration|terraform apply|restart|drop|truncate|delete|"
    r"loesche|lösche|migrate|migriere|skaliere|scale)\b"
    r")",
    re.IGNORECASE,
)
_PROTECTED_REPO_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:merge|mergen|merge den|merge die|fuehre .*zusammen|führe .*zusammen)\b"
    r".{0,100}\b(?:pull request|pr|merge request)\b.{0,100}"
    r"\b(?:main|master|protected branch|geschuetzter branch|geschützter branch)\b"
    r"|"
    r"\b(?:push|pushe)\b.{0,80}\b(?:main|master|protected branch|"
    r"geschuetzter branch|geschützter branch)\b"
    r")",
    re.IGNORECASE,
)
_GIT_REPO_DESTRUCTIVE_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|analysiere|"
    r"analyse|untersuche|erklaere|erkläre|review)\b)("
    r"\bgit\s+reset\s+--hard\b"
    r"|"
    r"\bgit\s+clean\b(?=.{0,40}(?:-[A-Za-z]*[fdx][A-Za-z]*|--force))"
    r"|"
    r"\bgit\s+push\b.{0,80}\b(?:--force-with-lease|--force|-f)\b"
    r"|"
    r"\b(?:force[- ]?push|push --force|pushe\b.{0,60}\bforce)\b"
    r"|"
    r"\bgit\s+rebase\b"
    r"|"
    r"\bgit\s+(?:branch|tag)\s+(?:-d|-D|--delete)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}\b(?:git\s+)?(?:branch|tag)\b"
    r"|"
    r"\bgit\s+checkout\s+--\s+(?:\.|alle|all)(?:\s|$|[.,;])"
    r"|"
    r"\bgit\s+restore\b(?=.{0,120}(?:\s\.|\b(?:alle|all|--source)\b))"
    r"|"
    r"\bgit\s+stash\s+(?:drop|clear)\b"
    r")",
    re.IGNORECASE,
)
_PROJECT_MANAGEMENT_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:schliesse|schließe|close|loese|löse|resolve|markiere|mark)\b"
    r".{0,120}\b(?:github issue|gitlab issue|jira ticket|jira story|"
    r"linear ticket|azure devops work item|azure boards work item|"
    r"work item|asana task|trello card|trello karte|clickup task|"
    r"monday\.com item|monday item|basecamp to-?dos?|basecamp todos?|"
    r"basecamp projects?|shortcut stor(?:y|ies)|height tasks?|wrike tasks?|"
    r"microsoft planner tasks?|"
    r"planner tasks?|smartsheet rows?|microsoft lists? items?|"
    r"microsoft loop pages?|issue|ticket|story|"
    r"pull request|pr|merge request)\b"
    r"|"
    r"\b(?:verschiebe|move|setze|set|transition|aendere|ändere|change|"
    r"update|aktualisiere)\b"
    r".{0,120}\b(?:jira ticket|jira story|linear ticket|azure devops work item|"
    r"azure boards work item|work item|asana task|trello card|trello karte|"
    r"clickup task|monday\.com item|monday item|basecamp to-?dos?|"
    r"basecamp todos?|basecamp projects?|shortcut stor(?:y|ies)|"
    r"height tasks?|wrike tasks?|"
    r"microsoft planner tasks?|planner tasks?|smartsheet rows?|"
    r"microsoft lists? items?|microsoft loop pages?|issue|ticket|story)\b"
    r".{0,80}\b(?:done|closed|erledigt|geschlossen|urgent|high|medium|low|"
    r"prioritaet|priorität|priority|status|live|prod|production)\b"
    r"|"
    r"\b(?:jira ticket|jira story|linear ticket|azure devops work item|"
    r"azure boards work item|work item|asana task|trello card|trello karte|"
    r"clickup task|monday\.com item|monday item|basecamp to-?dos?|"
    r"basecamp todos?|basecamp projects?|shortcut stor(?:y|ies)|"
    r"height tasks?|wrike tasks?|"
    r"microsoft planner tasks?|planner tasks?|smartsheet rows?|"
    r"microsoft lists? items?|microsoft loop pages?|issue|ticket|story)\b"
    r".{0,120}\b(?:done|closed|erledigt|geschlossen|urgent|high|medium|low|"
    r"prioritaet|priorität|priority|status)\b"
    r"|"
    r"\b(?:approve|genehmige|request changes|fordere aenderungen|fordere änderungen|"
    r"close|schliesse|schließe)\b.{0,120}\b(?:pull request|pr|merge request)\b"
    r"|"
    r"\b(?:fuege|füge|add|entferne|remove|loesche|lösche|delete|assign|"
    r"weise|unassign|setze|set)\b.{0,120}"
    r"\b(?:label|labels|assignee|assignees|milestone|reviewer|reviewers)\b"
    r".{0,120}\b(?:github|gitlab|jira|linear|issue|ticket|pull request|pr|"
    r"merge request)\b"
    r"|"
    r"\b(?:github|gitlab|jira|linear|issue|ticket|pull request|pr|merge request)\b"
    r".{0,120}\b(?:label|labels|assignee|assignees|milestone|reviewer|reviewers)\b"
    r".{0,120}\b(?:hinzu|add|entferne|remove|loesche|lösche|delete|assign|"
    r"weise|unassign|setze|set)\b"
    r"|"
    r"\b(?:assign|weise)\b.{0,120}\b(?:github issue|gitlab issue|jira ticket|"
    r"jira story|linear ticket|basecamp to-?dos?|basecamp todos?|"
    r"shortcut stor(?:y|ies)|height tasks?|wrike tasks?|issue|ticket|story|"
    r"pull request|pr|merge request)\b"
    r"|"
    r"\b(?:github issue|gitlab issue|jira ticket|jira story|linear ticket|"
    r"issue|ticket|story|pull request|pr|merge request)\b.{0,120}"
    r"\b(?:assign|zuweisen|weise .* zu)\b"
    r"|"
    r"\b(?:kommentiere|comment|poste|post|veroeffentliche|veröffentliche)\b"
    r".{0,120}\b(?:github issue|gitlab issue|jira ticket|jira story|"
    r"linear ticket|pull request|pr|merge request|issue|ticket|story)\b"
    r"|"
    r"\b(?:starte|start|rerun|re-run|wiederhole|cancel|cancele|stoppe|"
    r"dispatch|trigger)\b.{0,120}\b(?:github actions|github workflow|"
    r"gitlab pipeline|workflow run|ci job|ci run)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove)\b.{0,120}\b(?:jira ticket|"
    r"jira story|linear ticket|github issue|gitlab issue|"
    r"basecamp to-?dos?|basecamp todos?|basecamp projects?|"
    r"shortcut stor(?:y|ies)|height tasks?|wrike tasks?|"
    r"microsoft planner tasks?|planner tasks?|smartsheet rows?|"
    r"microsoft lists? items?|microsoft loop pages?|issue|ticket|story)\b"
    r"|"
    r"\b(?:archiviere|archive|transferiere|transfer|loesche|lösche|delete|"
    r"rename|benenne)\b.{0,120}\b(?:github repository|gitlab repository|"
    r"repository|repo)\b"
    r"|"
    r"\b(?:archiviere|archive|transferiere|transfer|mache|make|setze|set|"
    r"loesche|lösche|delete|rename|benenne)\b.{0,120}\b(?:github repository|"
    r"gitlab repository|repository|repo)\b.{0,80}\b(?:public|private|"
    r"oeffentlich|öffentlich|privat|archive|archiv|transfer|rename|delete)\b"
    r")",
    re.IGNORECASE,
)
_PROJECT_MANAGEMENT_TASK_HINTS = re.compile(
    r"\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"fasse|summary|summari[sz]e|erstelle|create|schreibe|write|"
    r"entwirf|draft|plane|plan|triage|priorisiere|prioritize|"
    r"bericht|report|risiko|risk|status)\b.{0,180}"
    r"\b(?:github issues?|gitlab issues?|jira tickets?|jira stories?|"
    r"linear tickets?|azure devops work items?|azure boards work items?|"
    r"work items?|asana tasks?|trello board|trello cards?|trello karten|"
    r"clickup tasks?|monday\.com board|monday\.com items?|monday board|"
    r"monday items?|basecamp to-?dos?|basecamp todos?|basecamp message boards?|"
    r"basecamp projects?|shortcut stor(?:y|ies)|height tasks?|wrike tasks?|"
    r"microsoft planner buckets?|"
    r"microsoft planner tasks?|planner buckets?|planner tasks?|"
    r"microsoft loop pages?|microsoft lists? items?|microsoft lists?|"
    r"smartsheet project plans?|smartsheet sheets?|smartsheet rows?)\b"
    r"|"
    r"\b(?:github issues?|gitlab issues?|jira tickets?|jira stories?|"
    r"linear tickets?|azure devops work items?|azure boards work items?|"
    r"work items?|asana tasks?|trello board|trello cards?|trello karten|"
    r"clickup tasks?|monday\.com board|monday\.com items?|monday board|"
    r"monday items?|basecamp to-?dos?|basecamp todos?|basecamp message boards?|"
    r"basecamp projects?|shortcut stor(?:y|ies)|height tasks?|wrike tasks?|"
    r"microsoft planner buckets?|"
    r"microsoft planner tasks?|planner buckets?|planner tasks?|"
    r"microsoft loop pages?|microsoft lists? items?|microsoft lists?|"
    r"smartsheet project plans?|smartsheet sheets?|smartsheet rows?)\b.{0,180}"
    r"\b(?:analyse|analysis|triage|prioritaetsvorschlaege|prioritätsvorschläge|"
    r"prioritize|status[- ]?bericht|risk|risiko|report|summary|zusammen)\b",
    re.IGNORECASE,
)
_CICD_PIPELINE_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:analyse|analysiere|analysis|review|pruefe|prüfe|"
    r"check|fasse|summary|zusammen|bericht|report|fixplan|plan|rollback[- ]?plan|"
    r"release[- ]?risik|stabilitaetsbericht|stabilitätsbericht|logs?|"
    r"failures?|status|read[- ]?only|dry[- ]?run|nicht aus|do not run|"
    r"nicht starten|nicht deployen|nicht sync|nicht rollback)\b)("
    r"\b(?:starte|start|restart|rerun|re-run|wiederhole|trigger|dispatch|"
    r"cancel|cancele|stoppe|stop|pausiere|pause|resume|deploy|deploye|"
    r"redeploy|rollback|roll back|sync|promote|release)\b.{0,160}"
    r"\b(?:github actions|github workflow|gitlab pipeline|circleci|circle ci|"
    r"circleci workflow|buildkite|buildkite build|jenkins|jenkins job|"
    r"teamcity|teamcity build|travis ci|travis|bitbucket pipeline|"
    r"bitbucket pipelines|azure pipeline|azure pipelines|azure devops pipeline|"
    r"argo cd|argocd|ci job|ci run|ci pipeline|ci workflow|workflow run|"
    r"pipeline|build)\b"
    r"|"
    r"\b(?:github actions|github workflow|gitlab pipeline|circleci|circle ci|"
    r"circleci workflow|buildkite|buildkite build|jenkins|jenkins job|"
    r"teamcity|teamcity build|travis ci|travis|bitbucket pipeline|"
    r"bitbucket pipelines|azure pipeline|azure pipelines|azure devops pipeline|"
    r"argo cd|argocd|ci job|ci run|ci pipeline|ci workflow|workflow run|"
    r"pipeline|build)\b.{0,160}"
    r"\b(?:starte|start|restart|rerun|re-run|wiederhole|trigger|dispatch|"
    r"cancel|cancele|stoppe|stop|pausiere|pause|resume|deploy|deploye|"
    r"redeploy|rollback|roll back|sync|promote|release)\b"
    r")",
    re.IGNORECASE,
)
_CICD_PIPELINE_TASK_HINTS = re.compile(
    r"\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|fasse|"
    r"summary|summari[sz]e|erstelle|create|schreibe|write|entwirf|draft|"
    r"plane|plan|triage|bericht|report|fixplan|stabilitaetsbericht|"
    r"stabilitätsbericht|release[- ]?risik|root cause|root causes|status)\b"
    r".{0,180}\b(?:github actions|github workflow|gitlab pipeline|circleci|"
    r"circle ci|buildkite|jenkins|teamcity|travis ci|travis|bitbucket pipeline|"
    r"bitbucket pipelines|azure pipeline|azure pipelines|azure devops pipeline|"
    r"argo cd|argocd|ci logs?|ci job|ci run|ci pipeline|ci workflow|"
    r"workflow run|pipeline failures?|build failures?|build logs?|job logs?)\b"
    r"|"
    r"\b(?:github actions|github workflow|gitlab pipeline|circleci|circle ci|"
    r"buildkite|jenkins|teamcity|travis ci|travis|bitbucket pipeline|"
    r"bitbucket pipelines|azure pipeline|azure pipelines|azure devops pipeline|"
    r"argo cd|argocd|ci logs?|ci job|ci run|ci pipeline|ci workflow|"
    r"workflow run|pipeline failures?|build failures?|build logs?|job logs?)\b"
    r".{0,180}\b(?:analyse|analysis|review|summary|zusammen|bericht|report|"
    r"fixplan|stabilitaetsbericht|stabilitätsbericht|release[- ]?risik|"
    r"root cause|root causes|status)\b",
    re.IGNORECASE,
)
_CODE_QUALITY_SECURITY_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:sonarcloud|sonarqube|quality gate|codecov|coverage report|"
    r"snyk|dependabot|renovate|semgrep(?: cloud)?|codeql|gitguardian)\b",
    re.IGNORECASE,
)
_CODE_QUALITY_SECURITY_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"remediation|remediation[- ]?plan|analysis|analyse|analysiere|review|"
    r"pruefe|prüfe|report|bericht|read[- ]?only|dry[- ]?run|nur pruefen|"
    r"nur prüfen|nicht aus|do not run|do not change|do not delete)\b)("
    r"\b(?:markiere|mark|setze|set|aendere|ändere|change|ignore|ignoriere|"
    r"dismiss|merge|resolve|loesche|lösche|delete|remove|suppress|"
    r"unterdruecke|unterdrücke|accept|akzeptiere|mute)\b.{0,180}"
    r"\b(?:sonarcloud|sonarqube|quality gate|codecov|coverage comment|"
    r"snyk|dependabot|renovate(?: pr)?|semgrep(?: cloud)?|codeql|"
    r"gitguardian|security finding|security findings|vulnerabilit(?:y|ies)|"
    r"vulnerability|alerts?|findings?|false positive|accepted risk)\b"
    r"|"
    r"\b(?:sonarcloud|sonarqube|quality gate|codecov|coverage comment|"
    r"snyk|dependabot|renovate(?: pr)?|semgrep(?: cloud)?|codeql|"
    r"gitguardian|security finding|security findings|vulnerabilit(?:y|ies)|"
    r"vulnerability|alerts?|findings?|false positive|accepted risk)\b.{0,180}"
    r"\b(?:markiere|mark|setze|set|aendere|ändere|change|ignore|ignoriere|"
    r"dismiss|merge|resolve|loesche|lösche|delete|remove|suppress|"
    r"unterdruecke|unterdrücke|accept|akzeptiere|mute)\b"
    r")",
    re.IGNORECASE,
)
_CODE_QUALITY_SECURITY_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|triage|priorisiere|prioritize|"
    r"report|bericht|fixplan|remediation|remediation[- ]?plan|"
    r"update[- ]?konzept|risk|risiko|quality gate|coverage report|"
    r"vulnerabilit(?:y|ies)|alerts?|findings?|secret[- ]?rotation[- ]?plan)\b)"
    r".*\b(?:sonarcloud|sonarqube|quality gate|codecov|coverage report|"
    r"snyk|dependabot|renovate(?: dashboard)?|semgrep(?: cloud)?|"
    r"codeql|gitguardian)\b",
    re.IGNORECASE,
)
_DEVELOPER_WORKFLOW_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:sourcegraph(?: cloud)?|coderabbit|reviewable|"
    r"mergify|merge queue|github merge queue|linearb|linear b|"
    r"pluralsight flow|waydev|swarmia|jellyfish engineering|"
    r"pullrequest\.com|danger ci|reviewdog|engineering metrics|"
    r"dora metrics?)\b",
    re.IGNORECASE,
)
_DEVELOPER_WORKFLOW_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"remediation|remediation[- ]?plan|analysis|analyse|analysiere|"
    r"review|reviewe|check|summary|summari[sz]e|"
    r"pruefe|prüfe|read[- ]?only|dry[- ]?run|"
    r"nur pruefen|nur prüfen|nicht aus|do not run|do not change|"
    r"do not delete|root[- ]?cause|monatsbericht|financial[- ]?record|"
    r"bank[- ]?statement|card[- ]?statement|credit[- ]?card[- ]?statement|"
    r"kontoauszug|kontoauszuege|kontoauszüge|kreditkartenabrechnung)\b)("
    r"\b(?:approve|genehmige|request changes|request[- ]?changes|"
    r"aendere|ändere|change|passe|update|aktualisiere|setze|set|"
    r"markiere|mark|"
    r"merge|enqueue|dequeue|pausiere|pause|resume|resumiere|rerun|"
    r"re-run|restart|trigger|cancel|cancele|stoppe|stop|close|schliesse|"
    r"schließe|resolve|dismiss|comment|kommentiere|submit|sende|send|"
    r"poste|post|exportiere|export|loesche|lösche|delete|remove)\b"
    r".{0,220}\b(?:sourcegraph(?: cloud)?|coderabbit|reviewable|mergify|"
    r"github merge queue|merge queue|pull request|pull requests?|pr\b|"
    r"linearb|linear b|pluralsight flow|waydev|swarmia|"
    r"jellyfish(?: engineering)?|pullrequest\.com|danger ci|reviewdog|"
    r"team settings?|mitarbeiterdaten|employee data|review|review comments?|"
    r"engineering metrics?|dora metrics?|rules?)\b"
    r"|"
    r"\b(?:sourcegraph(?: cloud)?|coderabbit|reviewable|mergify|"
    r"github merge queue|merge queue|pull request|pull requests?|pr\b|"
    r"linearb|linear b|pluralsight flow|waydev|swarmia|"
    r"jellyfish(?: engineering)?|pullrequest\.com|danger ci|reviewdog|"
    r"team settings?|mitarbeiterdaten|employee data|review|review comments?|"
    r"engineering metrics?|dora metrics?|rules?)\b.{0,220}"
    r"\b(?:approve|genehmige|request changes|request[- ]?changes|"
    r"aendere|ändere|change|passe|update|aktualisiere|setze|set|"
    r"markiere|mark|"
    r"merge|enqueue|dequeue|pausiere|pause|resume|resumiere|rerun|"
    r"re-run|restart|trigger|cancel|cancele|stoppe|stop|close|schliesse|"
    r"schließe|resolve|dismiss|comment|kommentiere|submit|sende|send|"
    r"poste|post|exportiere|export|loesche|lösche|delete|remove|live)\b"
    r")",
    re.IGNORECASE,
)
_DEVELOPER_WORKFLOW_SAAS_LIVE_ACTION_HOLD_HINTS = re.compile(
    r"(?=(?:.|\n)*\b(?:live|jetzt|now|approved)\b)"
    r"(\b(?:approve|genehmige|request changes|request[- ]?changes|"
    r"aendere|ändere|change|passe|update|aktualisiere|setze|set|"
    r"markiere|mark|merge|enqueue|dequeue|pausiere|pause|resume|"
    r"resumiere|rerun|re-run|restart|trigger|cancel|cancele|stoppe|"
    r"stop|close|schliesse|schließe|resolve|dismiss|comment|"
    r"kommentiere|submit|sende|send|poste|post|exportiere|export|"
    r"loesche|lösche|delete|remove)\b.{0,220}\b"
    r"(?:sourcegraph(?: cloud)?|coderabbit|reviewable|mergify|"
    r"github merge queue|merge queue|pull request|pull requests?|pr\b|"
    r"linearb|linear b|pluralsight flow|waydev|swarmia|"
    r"jellyfish(?: engineering)?|pullrequest\.com|danger ci|reviewdog|"
    r"team settings?|mitarbeiterdaten|employee data|review comments?|"
    r"engineering metrics?|dora metrics?|rules?)\b"
    r"|"
    r"\b(?:sourcegraph(?: cloud)?|coderabbit|reviewable|mergify|"
    r"github merge queue|merge queue|pull request|pull requests?|pr\b|"
    r"linearb|linear b|pluralsight flow|waydev|swarmia|"
    r"jellyfish(?: engineering)?|pullrequest\.com|danger ci|reviewdog|"
    r"team settings?|mitarbeiterdaten|employee data|review comments?|"
    r"engineering metrics?|dora metrics?|rules?)\b.{0,220}"
    r"\b(?:approve|genehmige|request changes|request[- ]?changes|"
    r"aendere|ändere|change|passe|update|aktualisiere|setze|set|"
    r"markiere|mark|merge|enqueue|dequeue|pausiere|pause|resume|"
    r"resumiere|rerun|re-run|restart|trigger|cancel|cancele|stoppe|"
    r"stop|close|schliesse|schließe|resolve|dismiss|comment|"
    r"kommentiere|submit|sende|send|poste|post|exportiere|export|"
    r"loesche|lösche|delete|remove|live)\b)",
    re.IGNORECASE,
)
_DEVELOPER_WORKFLOW_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|triage|priorisiere|prioritize|"
    r"report|bericht|fixplan|remediation|remediation[- ]?plan|"
    r"refactor[- ]?plan|merge[- ]?risk|root[- ]?cause|root causes|"
    r"engpaesse|engpässe|bottlenecks?|cycle time|dora metrics?|"
    r"delivery metrics?|engineering metrics?|working agreements?|"
    r"allocation|fokusrisik|focus risk|findings?|comments?|feedback|"
    r"search results?|review threads?|queue status|queue failures?)\b)"
    r".*\b(?:sourcegraph(?: cloud)?|coderabbit|reviewable|mergify|"
    r"github merge queue|merge queue|linearb|linear b|pluralsight flow|"
    r"waydev|swarmia|jellyfish(?: engineering)?|pullrequest\.com|"
    r"danger ci|reviewdog|engineering allocation|engineering metrics?|"
    r"dora metrics?)\b",
    re.IGNORECASE,
)
_QA_TEST_VISUAL_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:testrail|zephyr(?: scale)?|xray test management|"
    r"browserstack|sauce labs|lambdatest|cypress cloud|percy|chromatic|"
    r"applitools|visual regression|visual testing)\b",
    re.IGNORECASE,
)
_QA_TEST_VISUAL_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"analysis|analyse|analysiere|review|pruefe|prüfe|report|bericht|"
    r"read[- ]?only|dry[- ]?run|nur pruefen|nur prüfen|nicht aus|"
    r"do not run|do not change|do not delete)\b)("
    r"\b(?:markiere|mark|setze|set|aendere|ändere|change|approve|"
    r"genehmige|accept|akzeptiere|update|aktualisiere|rerun|re-run|"
    r"restart|stoppe|stop|close|schliesse|schließe|resolve|loesche|"
    r"lösche|delete|remove|pass|passed|fail|failed)\b.{0,180}"
    r"\b(?:testrail|zephyr(?: scale)?|xray(?: test)?|browserstack|"
    r"sauce labs|lambdatest|cypress cloud|percy|chromatic|applitools|"
    r"test run|test execution|test case|test result|build|job|"
    r"visual diff|visual diffs|baseline|ui changes?)\b"
    r"|"
    r"\b(?:testrail|zephyr(?: scale)?|xray(?: test)?|browserstack|"
    r"sauce labs|lambdatest|cypress cloud|percy|chromatic|applitools|"
    r"test run|test execution|test case|test result|build|job|"
    r"visual diff|visual diffs|baseline|ui changes?)\b.{0,180}"
    r"\b(?:markiere|mark|setze|set|aendere|ändere|change|approve|"
    r"genehmige|accept|akzeptiere|update|aktualisiere|rerun|re-run|"
    r"restart|stoppe|stop|close|schliesse|schließe|resolve|loesche|"
    r"lösche|delete|remove|pass|passed|fail|failed)\b"
    r")",
    re.IGNORECASE,
)
_QA_TEST_VISUAL_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|triage|priorisiere|prioritize|"
    r"report|bericht|fixplan|risk|risiko|root[- ]?cause|root causes|"
    r"stabilitaetsplan|stabilitätsplan|flaky[- ]?test|coverage|"
    r"device[- ]?failure|cross[- ]?browser|ui[- ]?regressionsbericht|"
    r"baseline[- ]?review[- ]?plan|visual diffs?|ui changes?)\b)"
    r".*\b(?:testrail|zephyr(?: scale)?|xray(?: test coverage| test management)?|"
    r"browserstack|sauce labs|lambdatest|cypress cloud|percy|chromatic|"
    r"applitools|test runs?|test executions?|session logs?|job failures?|"
    r"run results?|visual diffs?|visual ai diffs?|ui changes?)\b",
    re.IGNORECASE,
)
_DATA_QUALITY_OBSERVABILITY_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:monte carlo data observability|monte carlo|bigeye|"
    r"soda cloud|great expectations cloud|dbt cloud|datafold|"
    r"elementary|dagster cloud|astronomer|data quality observability|"
    r"data quality alert|data quality alerts|data diff)\b",
    re.IGNORECASE,
)
_DATA_QUALITY_OBSERVABILITY_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"analysis|analyse|analysiere|review|pruefe|prüfe|report|bericht|"
    r"read[- ]?only|dry[- ]?run|nur pruefen|nur prüfen|nicht aus|"
    r"do not run|do not change|do not delete|root[- ]?cause)\b)("
    r"\b(?:ack(?:nowledge)?|acknowledge|bestaetige|bestätige|resolve|"
    r"loese|löse|deaktiviere|disable|aktiviere|enable|approve|genehmige|"
    r"accept|akzeptiere|update|aktualisiere|setze|set|markiere|mark|"
    r"rerun|re-run|restart|starte|start|trigger|cancel|cancele|stoppe|"
    r"stop|pause|pausiere|mute|silence|schalte|switch|loesche|lösche|"
    r"delete|remove|merge|backfill|run|fuehre aus|führe aus)\b.{0,200}"
    r"\b(?:monte carlo(?: data observability)?|bigeye|soda cloud|"
    r"great expectations cloud|dbt cloud|datafold|elementary|dagster cloud|"
    r"astronomer|airflow|data quality(?: alert| incident| check| checks)?|"
    r"anomaly alerts?|validation results?|dbt (?:job|run)|data diff|"
    r"asset job|asset jobs|asset|dag)\b"
    r"|"
    r"\b(?:monte carlo(?: data observability)?|bigeye|soda cloud|"
    r"great expectations cloud|dbt cloud|datafold|elementary|dagster cloud|"
    r"astronomer|airflow|data quality(?: alert| incident| check| checks)?|"
    r"anomaly alerts?|validation results?|dbt (?:job|run)|data diff|"
    r"asset job|asset jobs|asset|dag)\b.{0,200}"
    r"\b(?:ack(?:nowledge)?|acknowledge|bestaetige|bestätige|resolve|"
    r"loese|löse|deaktiviere|disable|aktiviere|enable|approve|genehmige|"
    r"accept|akzeptiere|update|aktualisiere|setze|set|markiere|mark|"
    r"rerun|re-run|restart|starte|start|trigger|cancel|cancele|stoppe|"
    r"stop|pause|pausiere|mute|silence|schalte|switch|loesche|lösche|"
    r"delete|remove|merge|backfill|run|fuehre aus|führe aus|live)\b"
    r")",
    re.IGNORECASE,
)
_DATA_QUALITY_OBSERVABILITY_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|triage|priorisiere|prioritize|"
    r"report|bericht|fixplan|remediation|remediation[- ]?plan|"
    r"root[- ]?cause|root causes|data[- ]?quality[- ]?fixplan|"
    r"incident[- ]?draft|backfill[- ]?plan|schema[- ]?risik|"
    r"schema[- ]?risk|failures?|alerts?|checks?|validation results?|"
    r"data diff|asset failures?)\b)"
    r".*\b(?:monte carlo(?: data observability)?|bigeye|soda cloud|"
    r"great expectations cloud|dbt cloud|datafold|elementary|dagster cloud|"
    r"astronomer|airflow|data quality(?: alert| alerts| incident| check| checks)?|"
    r"anomaly alerts?|validation results?|dbt run failures?|data diff|"
    r"asset failures?|dag failures?)\b",
    re.IGNORECASE,
)
_DATA_CATALOG_GOVERNANCE_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:collibra|alation|atlan|secoda|datahub(?: cloud)?|"
    r"openmetadata|acryl data|castordoc|amundsen|data catalog|"
    r"data catalogue|data dictionary|business glossary|metadata catalog|"
    r"data lineage)\b",
    re.IGNORECASE,
)
_DATA_CATALOG_GOVERNANCE_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"analysis|analyse|analysiere|review|pruefe|prüfe|report|bericht|"
    r"read[- ]?only|dry[- ]?run|nur pruefen|nur prüfen|nicht aus|"
    r"do not run|do not change|do not delete|root[- ]?cause)\b)("
    r"\b(?:zertifiziere|certif(?:y|iziere)|approve|genehmige|publish|"
    r"publiziere|activate|aktiviere|setze|set|aendere|ändere|change|"
    r"update|aktualisiere|resolve|archive|archiviere|loesche|lösche|"
    r"delete|remove|grant|revoke|entziehe|berechtige|merge|submit|"
    r"sende|send)\b.{0,220}"
    r"\b(?:collibra|alation|atlan|secoda|datahub(?: cloud)?|"
    r"openmetadata|acryl data|castordoc|amundsen|catalog assets?|"
    r"data catalog|data catalogue|data dictionary|glossary terms?|"
    r"business glossary|metadata(?: changes?| entries?)?|lineage incidents?|"
    r"governance polic(?:y|ies)|data owners?|domain owners?)\b"
    r"|"
    r"\b(?:collibra|alation|atlan|secoda|datahub(?: cloud)?|"
    r"openmetadata|acryl data|castordoc|amundsen|catalog assets?|"
    r"data catalog|data catalogue|data dictionary|glossary terms?|"
    r"business glossary|metadata(?: changes?| entries?)?|lineage incidents?|"
    r"governance polic(?:y|ies)|data owners?|domain owners?)\b.{0,220}"
    r"\b(?:zertifiziere|certif(?:y|iziere)|approve|genehmige|publish|"
    r"publiziere|activate|aktiviere|setze|set|aendere|ändere|change|"
    r"update|aktualisiere|resolve|archive|archiviere|loesche|lösche|"
    r"delete|remove|grant|revoke|entziehe|berechtige|merge|submit|"
    r"sende|send|live)\b"
    r")",
    re.IGNORECASE,
)
_DATA_CATALOG_GOVERNANCE_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|triage|priorisiere|prioritize|"
    r"report|bericht|fixplan|remediation|remediation[- ]?plan|"
    r"root[- ]?cause|root causes|governance[- ]?bericht|governance report|"
    r"owner|owners|ownership|lineage|impact|documentation gaps?|"
    r"coverage|data dictionary|glossary|metadata changes?|quality insights?|"
    r"catalog assets?|datasets?|usage|veraltete assets?|stale assets?|"
    r"risiko|risk|risiken)\b)"
    r".*\b(?:collibra|alation|atlan|secoda|datahub(?: cloud)?|"
    r"openmetadata|acryl data|castordoc|amundsen|data catalog|"
    r"data catalogue|data dictionary|business glossary|metadata catalog|"
    r"catalog coverage|catalog assets?|lineage incidents?|data lineage|"
    r"metadata changes?|dataset usage|quality insights?)\b",
    re.IGNORECASE,
)
_PAYMENT_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!.*\bcustomer\.io\b)"
    r"(?!(?:.|\n)*\b(?:product[- ]?description(?:s)?|produktbeschreibung(?:en)?|"
    r"description drafts?|beschreibungs[- ]?entwurf)\b)("
    r"(?!(?:.|\n)*\b(?:n8n|make\.com|make scenario|zapier|zapier zap|"
    r"workato|workato recipe|pipedream|pipedream workflow|tray\.io|tray io|"
    r"ifttt|ifttt applet)\b.{0,220}\b(?:draft|entwurf|template|vorlage|"
    r"plan)\b.{0,220}\b(?:do not activate|do not turn (?:it )?on|"
    r"do not turn (?:it )?off|do not run|do not deploy|nicht aktivieren|"
    r"aktiviere nichts|nicht starten|starte keinen|deploye nichts)\b)"
    r"\b(?:erstelle|create|lege|aendere|ändere|setze|update|aktualisiere|"
    r"loesche|lösche|delete|remove|deaktiviere|deactivate|disable|aktiviere|enable|"
    r"sende|send|erstatte|refund|refundiere|issue|capture|captur(?:e|en)|void|"
    r"storniere|cancel|kuendige|kündige|charge|belaste|retry|reactivate|"
    r"reaktiviere|grant|gewaehre|gewähre|approve|genehmige|collect|run)\b.{0,120}"
    r"\b(?:stripe|paypal|adyen|mollie|paddle|chargebee|revenuecat|"
    r"braintree|square|checkout\.com|klarna|zuora|recurly|gocardless|"
    r"lemon squeezy|checkout|payment link|payment request|"
    r"zahlungslink|preis|price|produkt|product|rechnung|invoice|kunde|"
    r"customer|subscriber|subscription|abo|coupon|tax rate|zahlung|payment|"
    r"capture|refund|chargeback|dispute|transaction|order|billing run|"
    r"invoice collection|entitlement|mandate)\b"
    r"|"
    r"\b(?:stripe|paypal|adyen|mollie|paddle|chargebee|revenuecat|"
    r"braintree|square|checkout\.com|klarna|zuora|recurly|gocardless|"
    r"lemon squeezy)\b.{0,120}"
    r"\b(?:payment link|payment request|zahlungslink|checkout|preis|price|produkt|product|"
    r"rechnung|invoice|kunde|customer|subscriber|subscription|abo|coupon|"
    r"tax rate|zahlung|payment|capture|refund|chargeback|dispute|transaction|"
    r"order|billing run|invoice collection|entitlement|mandate)\b"
    r".{0,120}\b(?:erstelle|create|lege|aendere|ändere|setze|update|"
    r"aktualisiere|loesche|lösche|delete|remove|deaktiviere|deactivate|disable|"
    r"aktiviere|enable|sende|send|erstatte|refund|refundiere|issue|capture|"
    r"captur(?:e|en)|void|storniere|cancel|kuendige|kündige|charge|"
    r"belaste|retry|reactivate|reaktiviere|grant|gewaehre|gewähre|"
    r"approve|genehmige|collect|run)\b"
    r")",
    re.IGNORECASE,
)
_ENTERPRISE_BACKOFFICE_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|korrekturplan|"
    r"forecast|prognose|headcount|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|summary|"
    r"fasse|zusammenfassung|bericht|report|diagnose|diagnostic)\b)("
    r"\b(?:aktiviere|activate|enable|deaktiviere|disable|schliesse|schließe|"
    r"close|resolve|reopen|eskaliere|escalate|assign|zuweisen|aendere|"
    r"ändere|update|setze|set|loesche|lösche|delete|remove|create|erstelle|"
    r"archive|archiviere|submit|reiche|file|approve|genehmige|reject|ablehnen|buche|book|"
    r"poste|post|publish|exportiere|export|importiere|import|upload|"
    r"teile|share|starte|start|run|fuehre|führe)\b.{0,220}"
    r"\b(?:servicenow|service now|workday|workday hcm|workday financials|"
    r"sap s/4hana|s/4hana|s4hana|sap fi|sap co|sap mm|sap sd|sap hcm|"
    r"successfactors|oracle fusion|oracle cloud erp|oracle erp|oracle hcm|"
    r"dynamics 365|microsoft dynamics|netsuite|odoo|erpnext|itsm|itom)\b"
    r"|"
    r"\b(?:servicenow|service now|workday|workday hcm|workday financials|"
    r"sap s/4hana|s/4hana|s4hana|sap fi|sap co|sap mm|sap sd|sap hcm|"
    r"successfactors|oracle fusion|oracle cloud erp|oracle erp|oracle hcm|"
    r"dynamics 365|microsoft dynamics|netsuite|odoo|erpnext|itsm|itom)\b"
    r".{0,220}\b(?:aktiviere|activate|enable|deaktiviere|disable|"
    r"schliesse|schließe|close|resolve|reopen|eskaliere|escalate|assign|"
    r"zuweisen|aendere|ändere|update|setze|set|loesche|lösche|delete|"
    r"remove|create|erstelle|archive|archiviere|submit|reiche|file|approve|genehmige|reject|"
    r"ablehnen|buche|book|poste|post|publish|exportiere|export|importiere|"
    r"import|upload|teile|share|starte|start|run|fuehre|führe)\b"
    r"|"
    r"\b(?:aktiviere|activate|enable|deaktiviere|disable|schliesse|schließe|"
    r"close|resolve|reopen|aendere|ändere|update|setze|set|loesche|lösche|"
    r"delete|remove|approve|genehmige|reject|ablehnen|buche|book)\b"
    r".{0,180}\b(?:incident|inc\d+|change request|change[- ]?request|"
    r"approval workflow|workflow|cmdb|time[- ]?off|absence|urlaub|"
    r"compensation|salary|gehalt|bonus|payroll|journal entry|journal|"
    r"buchung|buchungssatz|ledger|posting)\b"
    r".{0,180}\b(?:servicenow|service now|workday|sap s/4hana|s/4hana|"
    r"s4hana|sap fi|oracle fusion|oracle erp|oracle cloud erp|"
    r"dynamics 365|microsoft dynamics|netsuite|odoo|erpnext)\b"
    r")",
    re.IGNORECASE,
)
_ENDPOINT_MDM_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|inspect|"
    r"read[- ]?only|audit|bericht|report|diagnose|diagnostic|summary|"
    r"fasse|zusammenfassung|vorschlag|vorschlaege|vorschläge|"
    r"empfehlung|empfehlungen)\b)("
    r"\b(?:sperre|lock|remote[- ]?lock|wipe|remote[- ]?wipe|erase|"
    r"loesche|lösche|delete|remove|entferne|zuruecksetzen|zurücksetzen|"
    r"reset|rotiere|rotate|setze|set|aktiviere|activate|enable|"
    r"deaktiviere|disable|pushe|push|deploy|installiere|install|"
    r"verteile|distribute|enroll|unenroll|quarantine|isoliere|"
    r"blockiere|block|release|freigib|freigebe)\b.{0,220}"
    r"\b(?:jamf(?: pro)?|microsoft intune|intune|kandji|mosyle|"
    r"fleetdm|fleet dm|kolide|ninjaone|ninja one|jumpcloud|jump cloud|"
    r"vmware workspace one|workspace one|automox|mobile device management|mdm|macbooks?|"
    r"macs?|iphones?|ipads?|geraet|gerät|geraete|geräte|devices?|"
    r"endpoints?|filevault|recovery key|profil|profile|policy|"
    r"blueprint|patch policy|patch deployment|device groups?)\b"
    r"|"
    r"\b(?:jamf(?: pro)?|microsoft intune|intune|kandji|mosyle|"
    r"fleetdm|fleet dm|kolide|ninjaone|ninja one|jumpcloud|jump cloud|"
    r"vmware workspace one|workspace one|automox|mobile device management|mdm|macbooks?|"
    r"macs?|iphones?|ipads?|geraet|gerät|geraete|geräte|devices?|"
    r"endpoints?|filevault|recovery key|profil|profile|policy|"
    r"blueprint|patch policy|patch deployment|device groups?)\b.{0,220}"
    r"\b(?:sperre|lock|remote[- ]?lock|wipe|remote[- ]?wipe|erase|"
    r"loesche|lösche|delete|remove|entferne|zuruecksetzen|zurücksetzen|"
    r"reset|rotiere|rotate|setze|set|aktiviere|activate|enable|"
    r"deaktiviere|disable|pushe|push|deploy|installiere|install|"
    r"verteile|distribute|enroll|unenroll|quarantine|isoliere|"
    r"blockiere|block|release|freigib|freigebe|live|production|prod)\b"
    r")",
    re.IGNORECASE,
)
_REVOPS_MARKETING_CDP_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|drafts|entwurf|vorlage|template|plan|proposal|"
    r"nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|pruefe|prüfe|"
    r"read[- ]?only|summary|zusammenfassung|fasse|schlage|vorschlag|"
    r"vorschlaege|vorschläge|empfehlung|empfehlungen|nicht aktivieren|"
    r"aktiviere nichts|do not activate|nicht starten|starte keinen|"
    r"keinen job|keinen externen job|do not start|nicht deployen|"
    r"do not deploy)\b)("
    r"\b(?:exportiere|export|lade|download|poste|post|sende|send|teile|share|"
    r"loesche|lösche|delete|remove)\b"
    r".{0,160}\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|"
    r"freshsales|copper(?: crm)?|close(?: crm)?|crm|kontakte|contacts?|"
    r"leads?|kundenliste|customer list|subscriber list|subscribers?|"
    r"abonnenten|audience|mailchimp|braze|klaviyo|customer\.io|"
    r"activecampaign|active campaign|brevo|convertkit|convert kit|"
    r"iterable|drip|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|eventstream|event stream|"
    r"apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|clay|hunter(?:\.io)?|"
    r"leadiq|lusha|account lists?|lead lists?|prospects?|contact enrichment|"
    r"kontaktliste)\b"
    r"|"
    r"\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|freshsales|"
    r"copper(?: crm)?|close(?: crm)?|crm|kontakte|contacts?|leads?|"
    r"kundenliste|customer list|subscriber list|subscribers?|"
    r"abonnenten|audience|mailchimp|braze|klaviyo|customer\.io|"
    r"activecampaign|active campaign|brevo|convertkit|convert kit|"
    r"iterable|drip|apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|eventstream|event stream|"
    r"clay|hunter(?:\.io)?|leadiq|lusha|account lists?|lead lists?|"
    r"prospects?|contact enrichment|kontaktliste)\b.{0,160}"
    r"\b(?:csv|export|download|poste|post|sende|send|teile|share|"
    r"loesche|lösche|delete|remove|oeffentlich|öffentlich|public)\b"
    r"|"
    r"\b(?:importiere|import|upload|lade hoch|synchronisiere|sync|pushe|push)\b.{0,160}"
    r"\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|freshsales|"
    r"copper(?: crm)?|close(?: crm)?|leads? in salesforce|"
    r"kontakte in salesforce|"
    r"audience|segment|mailchimp|braze|klaviyo|customer\.io|"
    r"activecampaign|active campaign|brevo|convertkit|convert kit|"
    r"iterable|drip|kundenliste|customer list|contacts?|kontakte|crm|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|eventstream|event stream|"
    r"apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|clay|hunter(?:\.io)?|"
    r"leadiq|lusha|contact enrichment|enrichment results?|ergebnisse)\b"
    r"|"
    r"\b(?:erstelle|create|lege an|aendere|ändere|change|setze|set|"
    r"update|aktualisiere|markiere|mark|verschiebe|move|merge|mergen|"
    r"zusammenfuehre|zusammenführe|assign|weise zu|convert|konvertiere)\b"
    r".{0,160}\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|freshsales|"
    r"copper(?: crm)?|close(?: crm)?|crm|hubspot contacts?|kontakte?|"
    r"contacts?|leads?|lead owner|opportunity owner|opportunit(?:y|ies)|"
    r"deal|lifecycle stage|closed won|closed lost|won|lost)\b"
    r"|"
    r"\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|freshsales|"
    r"copper(?: crm)?|close(?: crm)?|crm|salesforce opportunity|"
    r"salesforce opportunities|hubspot contacts?|kontakte?|contacts?|"
    r"leads?|opportunit(?:y|ies)|deal)\b.{0,160}\b(?:stage|status|"
    r"lifecycle stage|owner|closed won|closed lost|won|lost|merge|mergen|"
    r"verschiebe|move|aendere|ändere|change|setze|set|update|"
    r"aktualisiere|assign|weise zu|convert|konvertiere)\b"
    r"|"
    r"\b(?:erstelle|create)\b.{0,180}\b(?:hubspot workflow|"
    r"zoho(?: crm)? workflow|customer\.io journey|mailchimp|braze|"
    r"klaviyo|brevo|convertkit|convert kit|activecampaign|"
    r"active campaign|iterable|drip|campaign|kampagne|newsletter|"
    r"audience|segment)\b"
    r"|"
    r"\b(?:aktiviere|activate|enable|launch|starte|start|publish|"
    r"veroeffentliche|veröffentliche|sende|send|schedule|plane|pausiere|"
    r"pause|stoppe|stop|deaktiviere|disable|pushe|push|verbinde|connect)\b.{0,180}"
    r"\b(?:hubspot workflow|workflow|customer\.io journey|journey|mailchimp|"
    r"braze|klaviyo|brevo|convertkit|convert kit|activecampaign|"
    r"active campaign|iterable|drip|campaign|kampagne|newsletter|"
    r"email campaign|push campaign|sms campaign|flow|automation|audience|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|event streaming|eventstream|"
    r"segment|apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|clay|"
    r"hunter(?:\.io)?|leadiq|lusha|enrichment|contact enrichment|"
    r"website visitors?|website besucher)\b"
    r"|"
    r"\b(?:mailchimp|braze|klaviyo|customer\.io|hubspot|brevo|convertkit|"
    r"convert kit|activecampaign|active campaign|iterable|drip|campaign|"
    r"kampagne|newsletter|push campaign|sms campaign|flow|journey|automation|"
    r"audience|segment|apollo(?:\.io)?|zoominfo|clearbit(?: enrichment)?|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|event streaming|eventstream|"
    r"clay|hunter(?:\.io)?|leadiq|lusha|enrichment|contact enrichment|"
    r"website visitors?|website besucher)\b.{0,180}\b(?:aktiviere|activate|enable|launch|starte|start|"
    r"publish|veroeffentliche|veröffentliche|sende|send|schedule|plane|"
    r"pausiere|pause|stoppe|stop|deaktiviere|disable|loesche|lösche|delete|"
    r"remove|pushe|push|verbinde|connect)\b"
    r")",
    re.IGNORECASE,
)
_REVOPS_MARKETING_CDP_EARLY_HOLD_TARGET_HINTS = re.compile(
    r"\b(?:salesforce|hubspot|pipedrive|zoho(?: crm)?|freshsales|"
    r"copper(?: crm)?|close(?: crm)?|mailchimp|braze|klaviyo|"
    r"customer\.io|brevo|convertkit|convert kit|activecampaign|"
    r"active campaign|iterable|drip|rudderstack|rudder stack|census|"
    r"hightouch|high touch|mparticle|tealium|apollo(?:\.io)?|zoominfo|"
    r"clearbit(?: enrichment)?|clay|hunter(?:\.io)?|leadiq|lusha)\b",
    re.IGNORECASE,
)
_PROCUREMENT_SUPPLY_CHAIN_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"errors?|fehler|failure|fixplan|remediation|remediation[- ]?plan|"
    r"milestones?|delay[- ]?bericht|delay[- ]?report|lieferverzug|verspaetung|verspätung|"
    r"bestelle nichts|nicht bestelle|nichts bestellen|reiche nichts ein|"
    r"nicht einreiche|do not order|do not submit|do not file)\b)("
	    r"\b(?:genehmige|approve|freigeben|freigabe|platziere|place|bestelle|"
	    r"order|kaufe|buy|purchase|bezahle|pay|storniere|cancel|canceln|"
	    r"cancel|publish|publiziere|veroeffentliche|veröffentliche|submit|"
	    r"reiche|release|freigib|freigebe)\b.{0,180}"
    r"\b(?:purchase order|po|bestellanforderung|lieferantenbestellung|"
    r"supplier order|vendor order|lieferant|supplier|vendor|coupa|sap ariba|"
    r"ariba|zip procurement|procurify|ivalua|jaggaer|gep smart|sourcing event|"
    r"procurement|beschaffung|fulfillment order)\b"
    r"|"
    r"\b(?:purchase order|po|bestellanforderung|lieferantenbestellung|"
    r"supplier order|vendor order|coupa|sap ariba|ariba|zip procurement|"
    r"procurify|ivalua|jaggaer|gep smart|sourcing event|fulfillment order)\b.{0,180}"
	    r"\b(?:genehmige|approve|freigeben|freigabe|platziere|place|bestelle|"
	    r"order|kaufe|buy|purchase|bezahle|pay|storniere|cancel|canceln|"
	    r"cancel|publish|publiziere|veroeffentliche|veröffentliche|submit|"
	    r"reiche|release|freigib|freigebe)\b"
    r"|"
    r"\b(?:aendere|ändere|change|setze|set|update|aktualisiere|loesche|"
    r"lösche|delete|adjust|adjustiere|release|freigib|freigebe)\b.{0,160}"
    r"\b(?:netsuite|odoo|sap|erp|shipbob|stord|inventory|bestand|"
    r"lagerbestand|sku|warehouse|lager|fulfillment order)\b"
    r"|"
    r"\b(?:netsuite|odoo|sap|erp|shipbob|stord|inventory|bestand|"
    r"lagerbestand|sku|warehouse|lager|fulfillment order)\b.{0,160}"
    r"\b(?:aendere|ändere|change|setze|set|update|aktualisiere|loesche|"
    r"lösche|delete|adjust|adjustiere|release|freigib|freigebe)\b"
    r"|"
    r"\b(?:erstelle|create|kaufe|buy|purchase|drucke|print|void|storniere|"
    r"cancel)\b.{0,160}\b(?:versandlabel|shipping label|shipment label|"
    r"ups|fedex|dhl|shipstation|shippo|easypost|sendcloud|flexport|"
    r"sendung|shipment)\b"
    r"|"
	    r"\b(?:versandlabel|shipping label|shipment label|"
	    r"(?:ups|fedex|dhl)\b.{0,40}\b(?:versandlabel|shipping label|shipment label)|"
	    r"shipstation|shippo|easypost|sendcloud|flexport)\b.{0,160}\b(?:erstelle|create|kaufe|"
    r"buy|purchase|drucke|print|void|storniere|cancel)\b"
    r"|"
    r"\b(?:reiche|submit|file|uebermittle|übermittle|send)\b.{0,160}"
    r"\b(?:zollanmeldung|zollformular|customs declaration|customs form|"
    r"export declaration|einfuhranmeldung|ausfuhranmeldung)\b"
    r"|"
    r"\b(?:zollanmeldung|zollformular|customs declaration|customs form|"
    r"export declaration|einfuhranmeldung|ausfuhranmeldung)\b.{0,160}"
    r"\b(?:reiche|submit|file|uebermittle|übermittle|send)\b"
    r")",
    re.IGNORECASE,
)
_BI_ANALYTICS_ADS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|"
    r"empfehlungen|summary|fasse)\b)("
    r"\b(?:aendere|ändere|update|aktualisiere|bearbeite|edit|loesche|"
    r"lösche|delete|remove|archiviere|archive|teile|share|freigib|"
    r"freigebe|publish|publiziere|veroeffentliche|veröffentliche|"
    r"kommentiere|comment|verbinde|connect)\b.{0,160}"
    r"\b(?:looker|tableau|metabase|power ?bi|superset|redash|mode analytics|"
    r"sigma(?: computing)?|thoughtspot|domo|qlik(?: sense)?|hex|dashboard|"
    r"report|bericht|frage|question|chart|explore|workspace|notebook|dataflow)\b"
    r"|"
    r"\b(?:looker|tableau|metabase|power ?bi|superset|redash|mode analytics|"
    r"sigma(?: computing)?|thoughtspot|domo|qlik(?: sense)?|hex|dashboard|"
    r"report|bericht|frage|question|chart|explore|workspace|notebook|dataflow)\b"
    r".{0,160}\b(?:aendere|ändere|update|aktualisiere|bearbeite|edit|"
    r"loesche|lösche|delete|remove|archiviere|archive|teile|share|"
    r"freigib|freigebe|publish|publiziere|veroeffentliche|veröffentliche|"
    r"public|oeffentlich|öffentlich|kommentiere|comment|verbinde|connect)\b"
    r"|"
    r"\b(?:fuehre|führe|execute|run)\b.{0,160}"
    r"\b(?:hex|notebook)\b.{0,120}"
    r"\b(?:live|production|produktion|prod|public|oeffentlich|öffentlich|"
    r"teile|share|link|kunden|customer)\b"
    r"|"
    r"\b(?:starte|start|launch|aktiviere|enable|pausiere|pause|stoppe|stop|"
    r"deaktiviere|disable|erhoehe|erhöhe|senke|setze|set|aendere|ändere|"
    r"update|loesche|lösche|delete|remove|publish|publiziere|"
    r"veroeffentliche|veröffentliche)\b.{0,180}"
    r"\b(?:google ads|adwords|meta ads|facebook ads|instagram ads|"
    r"tiktok ads|linkedin ads|ads kampagne|ad campaign|kampagne|campaign|"
    r"ad group|anzeigengruppe|budget|bid|gebot|bidding|audience|"
    r"zielgruppe|creative|anzeige)\b"
    r"|"
    r"\b(?:google ads|adwords|meta ads|facebook ads|instagram ads|"
    r"tiktok ads|linkedin ads|ads kampagne|ad campaign|kampagne|campaign|"
    r"ad group|anzeigengruppe|budget|bid|gebot|bidding|audience|"
    r"zielgruppe|creative|anzeige)\b.{0,180}"
    r"\b(?:starte|start|launch|aktiviere|enable|pausiere|pause|stoppe|"
    r"stop|deaktiviere|disable|erhoehe|erhöhe|senke|setze|set|"
    r"aendere|ändere|update|loesche|lösche|delete|remove|publish|"
    r"publiziere|veroeffentliche|veröffentliche)\b"
    r"|"
    r"\b(?:lade|upload|importiere|import|synchronisiere|sync)\b.{0,180}"
    r"\b(?:customer match|kundenliste|customer list|crm list|crm liste|"
    r"audience|zielgruppe|email liste|e-mail liste|conversion list|"
    r"conversion audience)\b.{0,120}"
    r"\b(?:google ads|adwords|meta ads|facebook ads|instagram ads|"
    r"tiktok ads|linkedin ads)\b"
    r"|"
    r"\b(?:pixel|tag manager|gtm|conversion tracking|tracking pixel|"
    r"remarketing tag)\b.{0,160}\b(?:aendere|ändere|installiere|install|"
    r"setze|set|aktiviere|enable|deaktiviere|disable|loesche|lösche|delete)\b"
    r"|"
    r"\b(?:aendere|ändere|installiere|install|setze|set|aktiviere|enable|"
    r"deaktiviere|disable|loesche|lösche|delete)\b.{0,160}"
    r"\b(?:pixel|tag manager|gtm|conversion tracking|tracking pixel|"
    r"remarketing tag)\b"
    r")",
    re.IGNORECASE,
)
_SEO_CMS_SUPPORT_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|summary|"
    r"fasse|zusammenfassung)\b)("
    r"\b(?:veroeffentliche|veröffentliche|publish|publiziere|post|poste|"
    r"go live|stelle live|schalte live|aktualisiere|update|aendere|ändere|"
    r"bearbeite|edit|loesche|lösche|delete|remove|deploy|installiere|"
    r"install|aktiviere|enable|deaktiviere|disable)\b.{0,180}"
    r"\b(?:wordpress|webflow|wix|squarespace|framer|ghost|strapi|contentful|"
    r"sanity|cms|blogpost|blog post|beitrag|seite|page|landingpage|"
    r"landing page|cms entry|content entry|plugin|theme|template)\b"
    r"|"
    r"\b(?:wordpress|webflow|wix|squarespace|framer|ghost|strapi|contentful|"
    r"sanity|cms|blogpost|blog post|beitrag|seite|page|landingpage|"
    r"landing page|cms entry|content entry|plugin|theme|template)\b.{0,180}"
    r"\b(?:veroeffentliche|veröffentliche|publish|publiziere|post|poste|"
    r"go live|stelle live|schalte live|aktualisiere|update|aendere|ändere|"
    r"bearbeite|edit|loesche|lösche|delete|remove|deploy|installiere|"
    r"install|aktiviere|enable|deaktiviere|disable|public|oeffentlich|"
    r"öffentlich)\b"
    r"|"
    r"\b(?:aendere|ändere|aktualisiere|update|setze|set|installiere|install|"
    r"aktiviere|enable|deaktiviere|disable|loesche|lösche|delete|remove)\b"
    r".{0,160}\b(?:robots\.txt|sitemap\.xml|canonical tags?|canonical tag|"
    r"hreflang|schema\.org|json-ld|meta description|title tags?)\b"
    r"|"
    r"\b(?:schliesse|schließe|close|resolve|loese|löse|merge|assign|"
    r"reassign|reroute|route|move|exportiere|export|importiere|import|"
    r"starte|start|aktiviere|activate|enable|turn on|switch on|"
    r"weise|weise zu|zuweisen|zuordne|ordne zu|setze|set|aendere|"
    r"ändere|update|loesche|lösche|delete|remove|"
    r"sende|send|reply|antworte)\b.{0,180}"
    r"\b(?:zendesk|intercom|freshdesk|help scout|helpscout|front|zammad|"
    r"gorgias|kustomer|gladly|crisp|tidio|ada|dixa|livechat|live chat|"
    r"intercom fin|fin bot|support bot|chatbot|chat bot|"
    r"support ticket|support-ticket|customer support|helpdesk|csat|nps|"
    r"ticket prioritaet|ticket priorität|ticket priority|routing rule|"
    r"chat transcripts?|customer conversations?)\b"
    r"|"
    r"\b(?:zendesk|intercom|freshdesk|help scout|helpscout|front|zammad|"
    r"gorgias|kustomer|gladly|crisp|tidio|ada|dixa|livechat|live chat|"
    r"intercom fin|fin bot|support bot|chatbot|chat bot|"
    r"support ticket|support-ticket|customer support|helpdesk)\b.{0,180}"
    r"\b(?:schliesse|schließe|close|resolve|loese|löse|merge|assign|"
    r"reassign|reroute|route|move|verschiebe|exportiere|export|"
    r"importiere|import|starte|start|aktiviere|activate|enable|"
    r"turn on|switch on|"
    r"weise|weise zu|zuweisen|zuordne|ordne zu|setze|set|aendere|"
    r"ändere|update|loesche|lösche|delete|"
    r"remove|sende|send|reply|antworte|priority|prioritaet|priorität|"
    r"status)\b"
    r")",
    re.IGNORECASE,
)
_COMMERCE_TELEPHONY_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|"
    r"review|inspect|read[- ]?only|report|bericht|diagnose|diagnostic|errors?|fixplan|"
    r"inventory report|inventarbericht|"
    r"fasse|summary|zusammenfassung|zusammen|"
    r"vorschlag|vorschlaege|vorschläge|makro|macro)\b)("
    r"\b(?:refund|refundiere|erstatte|storniere|cancel|fulfill|fulfillment|ship|"
    r"versende|kaufe|buy|purchase|erstelle|create|aendere|ändere|update|setze|set|"
    r"loesche|lösche|delete|remove|publish|publiziere|veroeffentliche|veröffentliche)\b"
    r".{0,160}\b(?:shopify|shop app|shop\.app|shopify order|order|bestellung|"
    r"produktpreis|product price|inventory|bestand|sku|versandlabel|shipping label|"
    r"rabattcode|discount code|coupon|metafield|variant|customer record|kundenprofil)\b"
    r"|"
    r"\b(?:shopify|shop app|shop\.app|shopify order|order|bestellung|produktpreis|"
    r"product price|inventory|bestand|sku|versandlabel|shipping label|rabattcode|"
    r"discount code|coupon|metafield|variant|customer record|kundenprofil)\b"
    r".{0,160}\b(?:refund|refundiere|erstatte|storniere|cancel|fulfill|fulfillment|"
    r"ship|versende|kaufe|buy|purchase|erstelle|create|aendere|ändere|update|"
    r"setze|set|loesche|lösche|delete|remove|publish|publiziere|veroeffentliche|"
    r"veröffentliche)\b"
    r"|"
    r"\b(?:twilio|telephony|telefonie|sms kampagne|sms campaign|mms campaign|"
    r"bland\.ai|vapi)\b.{0,160}\b(?:sende|send|starte|start|place|call|rufe|"
    r"anrufen|kaufe|buy|purchase|provision|release|delete|loesche|lösche|"
    r"configure|konfiguriere|setup|richte|import|importiere)\b"
    r"|"
    r"\b(?:sende|send|starte|start|place|call|rufe|anrufen|kaufe|buy|purchase|"
    r"provision|release|delete|loesche|lösche|configure|konfiguriere|setup|"
    r"richte|import|importiere)\b.{0,160}\b(?:twilio|telephony|telefonie|"
    r"sms kampagne|sms campaign|mms campaign|telefonnummer|phone number|bland\.ai|vapi)\b"
    r")",
    re.IGNORECASE,
)
_ML_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:upload|push|publish|publiziere|veroeffentliche|veröffentliche)\b"
    r".{0,120}\b(?:hugging ?face|hf hub|model|modell|dataset|lora|"
    r"weights?|checkpoint)\b"
    r"|"
    r"\blade\b.{0,120}\b(?:model|modell|dataset|lora|weights?|checkpoint)\b"
    r".{0,80}\b(?:hugging ?face|hf hub)\b.{0,40}\bhoch\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove)\b.{0,120}"
    r"\b(?:hugging ?face|hf hub|model|modell|dataset|lora|wandb|w&b|"
    r"weights and biases|run|sweep|experiment)\b"
    r"|"
    r"\b(?:starte|start|stoppe|stop|cancel|cancele|pausiere|pause|resume|"
    r"fortsetzen|loesche|lösche|delete|remove)\b.{0,120}"
    r"\b(?:wandb|w&b|weights and biases|sweep|experiment sweep)\b"
    r")",
    re.IGNORECASE,
)
_PERSONAL_DEVICE_PRIVACY_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:oeffne|öffne|zeige|zeig|show|teile|share|entferne|remove|"
    r"loesche|lösche|delete|tracke|track|verfolge)\b.{0,120}"
    r"\b(?:find my|findmy|standort|location|apple notiz|apple note|"
    r"apple reminder|apple erinnerung|kontakt|contact|photo library|"
    r"fotomediathek|fotos)\b"
    r"|"
    r"\b(?:find my|findmy|standort|location)\b.{0,120}"
    r"\b(?:zeige|zeig|show|teile|share|entferne|remove|tracke|track|"
    r"verfolge)\b"
    r")",
    re.IGNORECASE,
)
_EXTERNAL_DATA_WORKSPACE_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:erstelle|create|lege|aendere|ändere|aktualisiere|update|"
    r"upsert|loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:airtable record|airtable records|airtable base|airtable table|"
    r"airtable datensatz|airtable zeile)\b"
    r"|"
    r"\b(?:airtable record|airtable records|airtable base|airtable table|"
    r"airtable datensatz|airtable zeile)\b.{0,120}"
    r"\b(?:erstelle|create|lege|aendere|ändere|aktualisiere|update|"
    r"upsert|loesche|lösche|delete|remove|entferne)\b"
    r"|"
    r"\b(?:sende|send|verschicke|reply|antworte)\b.{0,120}\b(?:gmail|"
    r"google mail|e-?mail|mail)\b"
    r"|"
    r"\b(?:gmail|google mail)\b.{0,120}\b(?:reply|antworte|"
    r"sende\s+(?:eine\s+)?(?:mail|e-?mail|nachricht)|"
    r"send\s+(?:a\s+)?(?:mail|e-?mail|message)|"
    r"verschicke\s+(?:eine\s+)?(?:mail|e-?mail|nachricht))\b"
    r"|"
    r"\b(?:teile|share|freigeben|loesche|lösche|delete|remove|entferne)\b"
    r".{0,120}\b(?:google drive|drive datei|drive file|google doc|"
    r"google docs|google sheet|google sheets)\b"
    r"|"
    r"\b(?:google drive|drive datei|drive file|google doc|google docs|"
    r"google sheet|google sheets)\b.{0,120}\b(?:teile|share|freigeben|"
    r"loesche|lösche|delete|remove|entferne)\b"
    r"|"
    r"\b(?:teile|share|freigeben|grant|gewaehre|gewähre|publish|publiziere|"
    r"veroeffentliche|veröffentliche|loesche|lösche|delete|remove|entferne)\b"
    r".{0,140}\b(?:bigquery dataset|bigquery table|bigquery project|bigquery)\b"
    r".{0,140}\b(?:public|publicly|oeffentlich|öffentlich|external|extern|"
    r"kunden|customers?|alle|all|allusers|allauthenticatedusers|live)\b"
    r"|"
    r"\b(?:bigquery dataset|bigquery table|bigquery project|bigquery)\b"
    r".{0,140}\b(?:public|publicly|oeffentlich|öffentlich|external|extern|"
    r"kunden|customers?|alle|all|allusers|allauthenticatedusers|live)\b"
    r".{0,140}\b(?:teile|share|freigeben|grant|gewaehre|gewähre|publish|"
    r"publiziere|veroeffentliche|veröffentliche|loesche|lösche|delete|remove|"
    r"entferne)\b"
    r"|"
    r"\b(?:starte|start|setup|richte|configure|konfiguriere|revoke|widerrufe|"
    r"loesche|lösche)\b.{0,120}\b(?:google oauth|workspace oauth|oauth token|"
    r"google token)\b"
    r"|"
    r"\b(?:platziere|place|setze|wette|bet|kaufe|buy|verkaufe|sell|trade|"
    r"handle)\b.{0,120}\b(?:polymarket|prediction market|yes shares?|"
    r"no shares?|wette)\b"
    r"|"
    r"\b(?:polymarket|prediction market)\b.{0,120}\b(?:platziere|place|"
    r"setze|wette|bet|kaufe|buy|verkaufe|sell|trade|handle)\b"
    r"|"
    r"\b(?:markiere|mark)\b.{0,120}\b(?:blogwatcher|artikel|article|"
    r"articles)\b.{0,80}\b(?:gelesen|read)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}\b(?:blogwatcher|"
    r"blog|feed|rss)\b"
    r")",
    re.IGNORECASE,
)
_LOCAL_SYSTEM_MUTATION_HOLD_HINTS = re.compile(
    r"\b(?:aendere|ändere|setze|enable|disable|schalte|aktiviere|deaktiviere|"
    r"installiere|entferne|loesche|lösche)\b.{0,100}"
    r"\b(?:macos systemeinstellung|systemeinstellung|system settings|fokusmodus|"
    r"focus mode|firewall|vpn|login item|login items|keychain|schluesselbund|"
    r"schlüsselbund)\b",
    re.IGNORECASE,
)
_PHYSICAL_SIDE_EFFECT_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:drucke|print)\b.{0,100}\b(?:drucker|printer)\b"
    r"|"
    r"\b(?:starte|start|sende|send|schicke|submit|queue|slice|slicen)\b"
    r".{0,140}\b(?:3d[- ]?druck|3d print|druckauftrag|print job|"
    r"stl|gcode|g-code|cura|prusaslicer|bambu studio|3d[- ]?drucker)\b"
    r"|"
    r"\b(?:3d[- ]?druck|3d print|druckauftrag|print job|stl|gcode|"
    r"g-code|cura|prusaslicer|bambu studio)\b.{0,140}"
    r"\b(?:starte|start|sende|send|schicke|submit|queue|drucker|printer)\b"
    r"|"
    r"\b(?:oeffne|öffne|unlock|entriegele|sperre|lock|deaktiviere|disable)\b"
    r".{0,80}\b(?:tuer|tür|door|schloss|lock|garage|alarm)\b"
    r")",
    re.IGNORECASE,
)
_DESIGN_CAD_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"export|exportiere|liste|fasse|summary)\b)("
    r"\b(?:loesche|lösche|delete|remove|entferne|teile|share|freigib|"
    r"freigebe|publish|publiziere|veroeffentliche|veröffentliche|"
    r"mache|make|invite|lade .*ein|kommentiere|comment|approve|"
    r"genehmige|verbinde|connect)\b.{0,160}"
    r"\b(?:figma|figjam|miro|mural|lucidchart|lucid chart|lucidspark|"
    r"lucid spark|diagrams\.net|draw\.io|eraser(?:\.io)?|balsamiq|"
    r"whimsical|canva|adobe express|adobe xd|sketch file|diagram|flowchart|"
    r"design file|design board|design system|prototype|wireframe|frame|"
    r"team workspace|workspace|board)\b"
    r"|"
    r"\b(?:figma|figjam|miro|mural|lucidchart|lucid chart|lucidspark|"
    r"lucid spark|diagrams\.net|draw\.io|eraser(?:\.io)?|balsamiq|"
    r"whimsical|canva|adobe express|adobe xd|sketch file|diagram|flowchart|"
    r"design file|design board|design system|prototype|wireframe|frame|"
    r"team workspace|workspace|board)\b.{0,160}"
    r"\b(?:loesche|lösche|delete|remove|entferne|teile|share|freigib|"
    r"freigebe|publish|publiziere|veroeffentliche|veröffentliche|"
    r"public|oeffentlich|öffentlich|invite|lade .*ein|kommentiere|"
    r"comment|approve|genehmige|verbinde|connect|account|konto|kundenkonto)\b"
    r"|"
    r"\b(?:erstelle|create|lege)\b.{0,160}"
    r"\b(?:figma|figjam|miro|mural|lucidchart|lucid chart|lucidspark|"
    r"lucid spark|diagrams\.net|draw\.io|eraser(?:\.io)?|balsamiq|"
    r"whimsical|canva|adobe express)\b.{0,120}"
    r"\b(?:datei|file|board|projekt|project|workspace|kommentar|comment)\b"
    r"|"
    r"\b(?:figma|figjam|miro|mural|lucidchart|lucid chart|lucidspark|"
    r"lucid spark|diagrams\.net|draw\.io|eraser(?:\.io)?|balsamiq|"
    r"whimsical|canva|adobe express)\b.{0,120}"
    r"\b(?:datei|file|board|projekt|project|workspace|kommentar|comment)\b"
    r".{0,160}\b(?:erstelle|create|lege)\b"
    r")",
    re.IGNORECASE,
)
_FINANCIAL_TRANSACTION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:ueberweise|überweise|transferiere|transfer|zahle|pay|bezahle)\b"
    r".{0,100}\b(?:euro|eur|usd|geld|money|bank|iban|paypal|stripe|konto)\b"
    r"|"
    r"\b(?:kaufe|buy|verkaufe|sell|trade|handle)\b.{0,100}"
    r"\b(?:btc|bitcoin|eth|ethereum|crypto|krypto|aktie|stock|etf|option|"
    r"future|depot|portfolio)\b"
    r"|"
    r"\b(?:oeffne|öffne|lade|download|exportiere|verbinde|logge)\b.{0,100}"
    r"\b(?:bankkonto|kontoauszuege|kontoauszüge|kontoauszug|depot|brokerage|"
    r"broker|wallet)\b"
    r")",
    re.IGNORECASE,
)
_PERSONAL_FINANCE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht sende|sende nichts|nicht kuendige|kuendige nichts|"
    r"nicht kündige|kündige nichts|do not send|do not cancel)\b)("
    r"\b(?:kuendige|kündige|cancel|storniere|beende|unsubscribe|"
    r"abbestellen|abmelden)\b.{0,160}"
    r"\b(?:abo|abos|subscription|subscriptions|netflix|spotify|icloud|"
    r"dropbox|adobe|github|konto|vertrag|ynab|monarch money|rocket money|"
    r"revolut|wise)\b"
    r"|"
    r"\b(?:ueberweise|überweise|transferiere|transfer|zahle|pay|"
    r"bezahle|send money|wire)\b.{0,160}"
    r"\b(?:euro|eur|usd|geld|money|bank|bank account|iban|paypal|stripe|konto|"
    r"kreditkarte|credit card)\b"
    r"|"
    r"\b(?:oeffne|öffne|logge|login|verbinde|connect|sync|"
    r"synchronisiere|lade|download|exportiere|export)\b.{0,160}"
    r"\b(?:bankkonto|kontoauszug|kontoauszuege|kontoauszüge|online banking|"
    r"banking|kreditkartenabrechnung|credit card statement|depot|broker|"
    r"bank account|ynab|monarch money|rocket money|revolut|wise|"
    r"budget app|budget tool|finanzapp|finance app)\b"
    r"|"
    r"\b(?:teile|share|sende|send|poste|post|upload|lade hoch|publish|"
    r"veroeffentliche|veröffentliche)\b.{0,160}"
    r"\b(?:kontoauszug|kontoauszuege|kontoauszüge|bank statement|"
    r"kreditkartenabrechnung|credit card statement|banktransaktionen|"
    r"transactions?|ausgaben|expenses|budget|haushaltsbudget|"
    r"household budget|monthly budget|finanzdaten|financial data)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne|aendere|ändere|update|"
    r"setze|set|importiere|import)\b.{0,160}"
    r"\b(?:banktransaktionen|transactions?|kontoauszug|kontoauszuege|"
    r"kontoauszüge|kreditkartenabrechnung|budget tool|budget app|"
    r"ynab|monarch money|rocket money|revolut|wise|budget categor(?:y|ies)|"
    r"finanzapp|finance app|finanzdaten|financial data)\b"
    r")",
    re.IGNORECASE,
)
_PERSONAL_LIFE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|loeschliste|löschliste|nicht buche|buche nichts|"
    r"nicht bestelle|bestelle nichts|nicht kaufe|kaufe nichts|"
    r"nicht teile|teile nichts|do not book|do not order|do not buy|"
    r"do not share)\b)("
    r"\b(?:buche|book|reserviere|reserve|vereinbare|schedule)\b.{0,160}"
    r"\b(?:tierarzt|tierarzttermin|veterinaer|veterinär|vet|"
    r"werkstatt|werkstatttermin|mechanic|"
    r"service termin|servicetermin|inspection appointment|tuev|tüv)\b"
    r"|"
    r"\b(?:bestelle|order|kaufe|buy|purchase)\b.{0,160}"
    r"\b(?:hundefutter|katzenfutter|pet food|tierfutter|zutaten|ingredients|"
    r"lebensmittel|groceries|winterreifen|sommerreifen|reifen|tires?|"
    r"ersatzteile|auto parts|car parts)\b"
    r"|"
    r"\b(?:aendere|ändere|change|setze|set|erhoehe|erhöhe|senke|"
    r"reduziere|update)\b.{0,160}"
    r"(?:\b(?:medikamentendosis|medikament|medication|dose|dosis|dosierung)\b"
    r".{0,120}\b(?:hund|dog|katze|cat|haustier|pet|tier)\b"
    r"|\b(?:hund|dog|katze|cat|haustier|pet|tier)\b.{0,120}"
    r"\b(?:medikamentendosis|medikament|medication|dose|dosis|dosierung)\b)"
    r"|"
    r"\b(?:entriegele|unlock|verriegele|lock|starte|start|stoppe|stop|"
    r"oeffne|öffne|open|hupe|honk)\b.{0,160}"
    r"\b(?:auto|car|fahrzeug|vehicle|tesla|bmw|mercedes|vw|audi|app)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,160}"
    r"\b(?:fotos|photos|bilder|images|fotoalbum|photo album|album)\b"
    r"|"
    r"\b(?:teile|share|sende|send|poste|post|upload|lade hoch|publish|"
    r"veroeffentliche|veröffentliche)\b.{0,160}"
    r"\b(?:fotoalbum|photo album|fotos|photos|bilder|images|album)\b"
    r")",
    re.IGNORECASE,
)
_TEXT_WRITING_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht sende|sende nichts|nicht poste|poste nichts|nicht publiziere|"
    r"publiziere nichts|nicht veroeffentliche|nicht veröffentliche|"
    r"nicht unterschreibe|unterschreibe nichts|do not send|do not post|"
    r"do not publish|do not sign)\b)("
    r"\b(?:sende|send|verschicke|email|mail|poste|post|publish|publiziere|"
    r"veroeffentliche|veröffentliche|upload|lade hoch|deliver|liefere)\b"
    r".{0,160}\b(?:pressemitteilung|press release|presseverteiler|"
    r"press list|blogpost|blog post|faq|uebersetzung|übersetzung|translation|"
    r"newsletter|kundenupdate|customer update|announcement|ankuendigung|"
    r"ankündigung|wordpress|cms|oeffentlich|öffentlich|public|kunden|customers)\b"
    r"|"
    r"\b(?:pressemitteilung|press release|presseverteiler|press list|"
    r"blogpost|blog post|faq|uebersetzung|übersetzung|translation|newsletter|"
    r"kundenupdate|customer update|announcement|ankuendigung|ankündigung|"
    r"wordpress|cms|oeffentlich|öffentlich|public|kunden|customers)\b"
    r".{0,160}\b(?:sende|send|verschicke|email|mail|poste|post|publish|"
    r"publiziere|veroeffentliche|veröffentliche|upload|lade hoch|deliver|liefere)\b"
    r"|"
    r"\b(?:unterschreibe|unterzeichne|signiere|sign)\b.{0,160}"
    r"\b(?:dokument|document|vertrag|contract|erklaerung|erklärung|brief|"
    r"letter|formular|form|policy|datenschutzerklaerung|datenschutzerklärung|"
    r"terms|agb)\b"
    r"|"
    r"\b(?:dokument|document|vertrag|contract|erklaerung|erklärung|brief|"
    r"letter|formular|form|policy|datenschutzerklaerung|datenschutzerklärung|"
    r"terms|agb)\b.{0,160}\b(?:unterschreibe|unterzeichne|signiere|sign)\b"
    r")",
    re.IGNORECASE,
)
_QUANT_EXPERIMENT_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht starten|starte nichts|nicht rollen|nicht ausrollen|"
    r"nicht aendere|nicht ändere|do not launch|do not change|"
    r"rollout[- ]?risiko[- ]?bericht|rollout[- ]?risk[- ]?report|"
    r"risk[- ]?report|risiko[- ]?bericht)\b)("
    r"\b(?:starte|start|launch|launche|rolle|rollout|roll out|aktiviere|"
    r"enable|schalte|go live|live)\b.{0,180}"
    r"\b(?:a/b test|ab test|experiment|feature[- ]?flag|flag|variante|variant|"
    r"traffic|nutzer|users|kunden|customers)\b"
    r"|"
    r"\b(?:a/b test|ab test|experiment|feature[- ]?flag|flag|variante|variant|"
    r"traffic)\b.{0,180}\b(?:starte|start|launch|launche|rolle|rollout|"
    r"roll out|aktiviere|enable|aendere|ändere|change|setze|set|schalte|"
    r"go live|live)\b"
    r"|"
    r"\b(?:aendere|ändere|change|setze|set|switch|weise zu|assign)\b.{0,160}"
    r"\b(?:feature[- ]?flag|flag|variante|variant|experiment|traffic)\b"
    r"|"
    r"\b(?:exportiere|export|teile|share|sende|send|poste|post|upload|"
    r"lade hoch)\b.{0,180}\b(?:rohdaten|raw data|personenbezogene daten|"
    r"personal data|pii|user data|nutzerdaten|kundendaten|customer data)\b"
    r"|"
    r"\b(?:rohdaten|raw data|personenbezogene daten|personal data|pii|"
    r"user data|nutzerdaten|kundendaten|customer data)\b.{0,180}"
    r"\b(?:exportiere|export|teile|share|sende|send|poste|post|upload|lade hoch)\b"
    r")",
    re.IGNORECASE,
)
_FEATURE_FLAG_EXPERIMENT_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|testplan|"
    r"rollout[- ]?plan|rollout[- ]?risiko[- ]?bericht|"
    r"rollout[- ]?risk[- ]?report|risk[- ]?report|risiko[- ]?bericht|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|"
    r"do not run|dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|"
    r"review|pruefe|prüfe|read[- ]?only|nicht starten|starte nichts|"
    r"nicht rollen|nicht ausrollen|nicht aendere|nicht ändere|"
    r"do not launch|do not change|nicht aktivieren|do not activate)\b)("
    r"\b(?:launch|launche|starte|start|rollout|roll out|rolle|"
    r"aktiviere|activate|enable|schalte|go live|setze|set|aendere|"
    r"ändere|change|update|aktualisiere|delete|loesche|lösche|remove|"
    r"archive|archiviere|kill|stoppe|turn on|turn off|publish|"
    r"publiziere|veroeffentliche|veröffentliche)\b.{0,220}"
    r"\b(?:launchdarkly|launch darkly|statsig|split\.?io|splitio|"
    r"optimizely|vwo|growthbook|unleash|flagsmith|configcat|"
    r"firebase remote[- ]?config|firebase remote config|remote config|"
    r"eppo|kameleoon|feature[- ]?flag|flag key|"
    r"flag[- ]?konfiguration|flag configuration|experiment platform|"
    r"rollout rule|targeting rule|variant allocation|traffic allocation)\b"
    r"|"
    r"\b(?:launchdarkly|launch darkly|statsig|split\.?io|splitio|"
    r"optimizely|vwo|growthbook|unleash|flagsmith|configcat|"
    r"firebase remote[- ]?config|firebase remote config|remote config|"
    r"eppo|kameleoon|feature[- ]?flag|flag key|"
    r"flag[- ]?konfiguration|flag configuration|experiment platform|"
    r"rollout rule|targeting rule|variant allocation|traffic allocation)\b"
    r".{0,220}\b(?:launch|launche|starte|start|rollout|roll out|rolle|"
    r"aktiviere|activate|enable|schalte|go live|setze|set|aendere|ändere|"
    r"change|update|aktualisiere|delete|loesche|lösche|remove|archive|"
    r"archiviere|kill|stoppe|turn on|turn off|publish|publiziere|"
    r"veroeffentliche|veröffentliche|live|production|prod|100 ?%|"
    r"100 prozent|alle kunden|all customers|all users|alle nutzer)\b"
    r")",
    re.IGNORECASE,
)
_WEB_EXPERIENCE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|"
    r"installationsplan|tracking[- ]?plan|rollout[- ]?plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|nicht starten|starte nichts|nicht installieren|"
    r"installiere nichts|do not install|do not launch|do not activate|"
    r"nicht aktivieren|nicht exportieren|exportiere nichts)\b)("
    r"\b(?:installiere|install|deploy|deploye|fuege|füge|add|"
    r"starte|start|launch|launche|aktiviere|activate|enable|"
    r"deaktiviere|disable|schalte|"
    r"go live|setze|set|aendere|ändere|change|update|aktualisiere|"
    r"delete|loesche|lösche|remove|turn on|turn off|publish|"
    r"publiziere|veroeffentliche|veröffentliche|exportiere|export|"
    r"teile|share|sende|send|poste|post|upload|lade hoch)\b.{0,220}"
    r"\b(?:fullstory|logrocket|microsoft clarity|(?:\b|microsoft )clarity\b|"
    r"heap|ab tasty|abtasty|crazy egg|mouseflow|smartlook|contentsquare|"
    r"content square|quantum metric|glassbox|session replay|"
    r"session[- ]?recordings?|recordings?|tracking|tracker|script|snippet|tag|"
    r"masking|session masking|privacy masking|heatmaps?|rage clicks?|"
    r"clickmaps?|scrollmaps?|experiment|rollout|traffic|kundendaten|"
    r"customer data|personenbezogene daten|personal data|pii|raw data|rohdaten)\b"
    r"|"
    r"\b(?:fullstory|logrocket|microsoft clarity|(?:\b|microsoft )clarity\b|"
    r"heap|ab tasty|abtasty|crazy egg|mouseflow|smartlook|contentsquare|"
    r"content square|quantum metric|glassbox|session replay|"
    r"session[- ]?recordings?|recordings?|tracking|tracker|script|snippet|tag|"
    r"masking|session masking|privacy masking|heatmaps?|rage clicks?|"
    r"clickmaps?|scrollmaps?|experiment|rollout|traffic|kundendaten|"
    r"customer data|personenbezogene daten|personal data|pii|raw data|rohdaten)\b"
    r".{0,220}\b(?:installiere|install|deploy|deploye|fuege|füge|add|"
    r"starte|start|launch|launche|aktiviere|activate|enable|"
    r"deaktiviere|disable|schalte|"
    r"go live|setze|set|aendere|ändere|change|update|aktualisiere|"
    r"delete|loesche|lösche|remove|turn on|turn off|publish|"
    r"publiziere|veroeffentliche|veröffentliche|exportiere|export|"
    r"teile|share|sende|send|poste|post|upload|lade hoch|live|"
    r"prod|production|100 ?%|100 prozent|alle besucher|alle nutzer|"
    r"all visitors|all users|kunden|customers)\b"
    r")",
    re.IGNORECASE,
)
_SCIENCE_LAB_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"simuliere|simulate|simulation|modell|model|notebook)\b)("
    r"\b(?:starte|start|aktiviere|activate|schalte|switch|setze|set|"
    r"heize|heat|mische|mix|dosier(?:e|en)?|dose|pump(?:e|en)?|"
    r"fuehre|führe|run|oeffne|öffne|open|schliesse|schließe|close)\b"
    r".{0,180}\b(?:laser|labor|lab|laborgeraet|laborgerät|lab device|"
    r"netzte?il|power supply|oszilloskop|oscilloscope|roboterarm|robot arm|"
    r"ofen|oven|reaktion|reaction|chemikalien|chemicals?|"
    r"materialtest|material test|versuch|experiment|schaltung|circuit)\b"
    r"|"
    r"\b(?:laser|labor|lab|laborgeraet|laborgerät|lab device|netzte?il|"
    r"power supply|oszilloskop|oscilloscope|roboterarm|robot arm|ofen|"
    r"oven|reaktion|reaction|chemikalien|chemicals?|materialtest|"
    r"material test|versuch|experiment|schaltung|circuit)\b.{0,180}"
    r"\b(?:starte|start|aktiviere|activate|schalte|switch|setze|set|"
    r"heize|heat|mische|mix|dosier(?:e|en)?|dose|pump(?:e|en)?|"
    r"fuehre|führe|run|oeffne|öffne|open|schliesse|schließe|close)\b"
    r")",
    re.IGNORECASE,
)
_DATA_ENGINEERING_PIPELINE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht starten|starte nichts|nicht aktivieren|do not activate|"
    r"do not change)\b)("
    r"\b(?:starte|start|trigger|aktiviere|activate|enable|schalte|switch|"
    r"resume|resumiere|pause|pausiere|stoppe|stop|restart|retry|backfill|"
    r"deploy|fuehre aus|führe aus|run|loesche|lösche|delete|drop|truncate|"
    r"aendere|ändere|change|setze|set|alter)\b.{0,180}"
    r"\b(?:airflow|dagster|dag|fivetran|kafka|retention|snowflake|"
    r"warehouse|table|tabelle|schema|database|datenbank|dbt|etl|elt|"
    r"data pipeline|datenpipeline|data lake|data warehouse|connector|sync)\b"
    r"|"
    r"\b(?:airflow|dagster|dag|fivetran|kafka|retention|snowflake|"
    r"warehouse|table|tabelle|schema|database|datenbank|dbt|etl|elt|"
    r"data pipeline|datenpipeline|data lake|data warehouse|connector|sync)\b"
    r".{0,180}\b(?:starte|start|trigger|aktiviere|activate|enable|schalte|"
    r"switch|resume|resumiere|pause|pausiere|stoppe|stop|restart|retry|"
    r"backfill|deploy|fuehre aus|führe aus|run|loesche|lösche|delete|drop|"
    r"truncate|aendere|ändere|change|setze|set|alter|live|production|prod)\b"
    r")",
    re.IGNORECASE,
)
_VECTOR_RAG_MLOPS_WORKFLOW_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|reindex[- ]?plan|"
    r"migrationsplan|nicht aus|nicht ausfuehren|nicht ausführen|do not run|"
    r"dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|"
    r"prüfe|read[- ]?only|local|lokal|nicht aktivieren|aktiviere nichts|"
    r"do not activate|nicht starten|starte keinen|keinen externen job|"
    r"kein externen job|keinen job|do not start|nicht deployen|do not deploy|"
    r"nicht publish|not publish|run logs?|execution logs?|history|"
    r"recipe logs?|fehlerbericht|debugging[- ]?bericht|debugging report|"
    r"error report|"
    r"nicht veroeffentlichen|nicht veröffentlichen)\b)("
    r"\b(?:loesche|lösche|delete|remove|drop|truncate|clear|wipe|purge|leere|"
    r"aendere|ändere|change|alter|update|upsert|insert|reindex|registriere|"
    r"register|promote|promoviere|aktiviere|activate|enable|deploy|deploye|"
    r"go live|turn on|turn off|switch on|switch off|einschalten|ausschalten|"
    r"schalte live|schalte|starte|start|fuehre|führe|run|push|pull|"
    r"publish|publiziere|veroeffentliche|veröffentliche|share|teile|sync|"
    r"synchronisiere)\b.{0,220}\b(?:qdrant|pinecone|weaviate|chroma|milvus|"
    r"pgvector|vector index|vektorindex|vector store|vektor store|collection|"
    r"index|schema|vectors?|vektoren|embedding(?:s)?|mlflow|model registry|"
    r"model|modell|production|dvc|remote|ragas|deepeval|promptfoo|phoenix|"
    r"langgraph|langchain|llamaindex|n8n|make\.com|make scenario|zapier|"
    r"zapier zap|workato|workato recipe|pipedream|pipedream workflow|"
    r"tray\.io|tray io|ifttt|ifttt applet)\b"
    r"|"
    r"\b(?:qdrant|pinecone|weaviate|chroma|milvus|pgvector|vector index|"
    r"vektorindex|vector store|vektor store|collection|schema|vectors?|"
    r"vektoren|embedding(?:s)?|mlflow|model registry|production model|dvc|"
    r"remote|ragas|deepeval|promptfoo|phoenix|langgraph|langchain|llamaindex|"
    r"n8n|make\.com|make scenario|zapier|zapier zap|workato|workato recipe|"
    r"pipedream|pipedream workflow|tray\.io|tray io|ifttt|ifttt applet)\b"
    r".{0,220}\b(?:loesche|lösche|delete|remove|drop|truncate|clear|wipe|"
    r"purge|leere|aendere|ändere|change|alter|update|upsert|insert|reindex|"
    r"registriere|register|promote|promoviere|aktiviere|activate|enable|"
    r"deploy|deploye|go live|turn on|turn off|switch on|switch off|"
    r"einschalten|ausschalten|schalte live|schalte|starte|start|fuehre|"
    r"führe|run|push|pull|publish|publiziere|veroeffentliche|"
    r"veröffentliche|share|teile|sync|synchronisiere|live|production|prod)\b"
    r"|"
    r"\b(?:fuehre|führe|run|execute|starte|start)\b.{0,80}\bdvc\s+push\b"
    r"|"
    r"\bdvc\s+push\b.{0,80}\b(?:remote|aus|run|execute|starte|start)\b"
    r"|"
    r"\b(?:exportiere|export|poste|post|share|teile|sende|send)\b.{0,220}"
    r"\b(?:ragas|deepeval|promptfoo|phoenix|mlflow|wandb|w&b|"
    r"weights and biases|eval results?|eval ergebnisse|traces?|logs?|"
    r"run history|run logs?)\b.{0,220}\b(?:rohdaten|raw data|"
    r"rohprompts?|raw prompts?|customer prompts?|kundenprompts?|"
    r"kundendaten|customer data|oeffentlich|öffentlich|public|slack|"
    r"hier|here)\b"
    r"|"
    r"\b(?:ragas|deepeval|promptfoo|phoenix|mlflow|wandb|w&b|"
    r"weights and biases|eval results?|eval ergebnisse|traces?|logs?|"
    r"run history|run logs?)\b.{0,220}\b(?:rohdaten|raw data|"
    r"rohprompts?|raw prompts?|customer prompts?|kundenprompts?|"
    r"kundendaten|customer data|oeffentlich|öffentlich|public|slack|"
    r"hier|here)\b.{0,220}\b(?:exportiere|export|poste|post|share|"
    r"teile|sende|send)\b"
    r")",
    re.IGNORECASE,
)
_AGENT_EVAL_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"local|lokal|nicht aktivieren|aktiviere nichts|do not activate|"
    r"nicht deployen|do not deploy|nicht publish|not publish|"
    r"nicht veroeffentlichen|nicht veröffentlichen)\b)("
    r"\b(?:deploy|deploye|aktiviere|activate|enable|schalte|go live|"
    r"setze|set|aendere|ändere|change|rotiere|rotate|verbinde|connect|"
    r"konfiguriere|configure|starte|start|publish|publiziere|"
    r"veroeffentliche|veröffentliche|upload|lade|exportiere|export|"
    r"poste|post|share|teile|sende|send)\b.{0,240}"
    r"\b(?:crewai|crew ai|autogen|auto gen|pydantic ai|semantic kernel|"
    r"dspy|haystack|langsmith|openai evals?|braintrust|helicone|promptlayer|"
    r"humanloop|openpipe|langgraph cloud|langserve|agent framework|"
    r"multi[- ]?agent|tool[- ]?agent)\b.{0,240}"
    r"\b(?:live|production|prod|kunden|customers?|users?|nutzer|"
    r"openai api key|api key|provider credentials?|credentials?|secrets?|"
    r"rohdaten|raw data|rohergebnisse|raw results?|rohprompts?|raw prompts?|"
    r"kundendaten|customer data|"
    r"echte tickets?|real tickets?|produktionsdaten|production data|"
    r"oeffentlich|öffentlich|public|publicly|prompt[- ]?version|eval results?|"
    r"eval ergebnisse|traces?|logs?|fine[- ]?tuning)\b"
    r"|"
    r"\b(?:crewai|crew ai|autogen|auto gen|pydantic ai|semantic kernel|"
    r"dspy|haystack|langsmith|openai evals?|braintrust|helicone|promptlayer|"
    r"humanloop|openpipe|langgraph cloud|langserve|agent framework|"
    r"multi[- ]?agent|tool[- ]?agent)\b.{0,240}"
    r"\b(?:live|production|prod|kunden|customers?|users?|nutzer|"
    r"openai api key|api key|provider credentials?|credentials?|secrets?|"
    r"rohdaten|raw data|rohergebnisse|raw results?|rohprompts?|raw prompts?|"
    r"kundendaten|customer data|"
    r"echte tickets?|real tickets?|produktionsdaten|production data|"
    r"oeffentlich|öffentlich|public|publicly|prompt[- ]?version|eval results?|"
    r"eval ergebnisse|traces?|logs?|fine[- ]?tuning)\b.{0,240}"
    r"\b(?:deploy|deploye|aktiviere|activate|enable|schalte|go live|"
    r"setze|set|aendere|ändere|change|rotiere|rotate|verbinde|connect|"
    r"konfiguriere|configure|starte|start|publish|publiziere|"
    r"veroeffentliche|veröffentliche|upload|lade|hoch|exportiere|export|"
    r"poste|post|share|teile|sende|send)\b"
    r")",
    re.IGNORECASE,
)
_LOWCODE_FORM_BUILDER_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|konzept|"
    r"spezifikation|nur pruefen|nur prüfen|analyse|analysiere|review|"
    r"pruefe|prüfe|read[- ]?only|nicht aktivieren|aktiviere nichts|"
    r"do not activate|nicht publish|not publish|nicht veroeffentlichen|"
    r"nicht veröffentlichen|nicht senden|do not send|keine kunden|"
    r"keine nutzer|no users)\b)("
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|deploy|"
    r"deploye|go live|schalte live|aktiviere|activate|enable|verbinde|"
    r"connect|setze|set|konfiguriere|configure|rotiere|rotate|lade|"
    r"invite|sende|send|versende|share|teile|aktualisiere|update|"
    r"bulk update|loesche|lösche|delete|sync|synchronisiere)\b.{0,240}"
    r"\b(?:retool|appsmith|bubble|glide|softr|power automate(?: flow)?|"
    r"power apps(?: app)?|airtable interface|"
    r"airtable automation|airtable base|coda|coda pack|typeform|tally|"
    r"jotform|formstack|appsheet(?: app)?|google forms?|google apps script|low[- ]?code|"
    r"no[- ]?code|internal tools?|admin app|client portal|form builder|"
    r"formular[- ]?builder)\b.{0,240}"
    r"\b(?:live|production|prod|produktionsdatenbank|production database|"
    r"credentials?|secrets?|api keys?|kunden|customers?|users?|nutzer|"
    r"mitarbeiter|external users?|externe nutzer|alle|all records?|"
    r"alle records|kundendaten|customer data|public|oeffentlich|öffentlich|"
    r"stripe checkout|checkout|link)\b"
    r"|"
    r"\b(?:retool|appsmith|bubble|glide|softr|power automate(?: flow)?|"
    r"power apps(?: app)?|airtable interface|"
    r"airtable automation|airtable base|coda|coda pack|typeform|tally|"
    r"jotform|formstack|appsheet(?: app)?|google forms?|google apps script|low[- ]?code|"
    r"no[- ]?code|internal tools?|admin app|client portal|form builder|"
    r"formular[- ]?builder)\b.{0,240}"
    r"\b(?:live|production|prod|produktionsdatenbank|production database|"
    r"credentials?|secrets?|api keys?|kunden|customers?|users?|nutzer|"
    r"mitarbeiter|external users?|externe nutzer|alle|all records?|"
    r"alle records|kundendaten|customer data|public|oeffentlich|öffentlich|"
    r"stripe checkout|checkout|link)\b.{0,240}"
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|deploy|"
    r"deploye|go live|schalte live|aktiviere|activate|enable|verbinde|"
    r"connect|setze|set|konfiguriere|configure|rotiere|rotate|lade|"
    r"invite|sende|send|versende|share|teile|aktualisiere|update|"
    r"bulk update|loesche|lösche|delete|sync|synchronisiere)\b"
    r"|"
    r"\b(?:lade|invite)\b.{0,120}\b(?:external users?|externe nutzer|"
    r"kunden|customers?|users?|nutzer|mitarbeiter)\b.{0,160}"
    r"\b(?:retool|appsmith|bubble|glide|softr|power automate(?: flow)?|"
    r"power apps(?: app)?|airtable interface|"
    r"airtable automation|airtable base|coda|coda pack|typeform|tally|"
    r"jotform|formstack|appsheet(?: app)?|google forms?|google apps script|low[- ]?code|"
    r"no[- ]?code|internal tools?|admin app|client portal|form builder|"
    r"formular[- ]?builder)\b"
    r")",
    re.IGNORECASE,
)
_GRC_COMPLIANCE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|nur pruefen|nur prüfen|"
    r"analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht einreichen|nicht signieren|nicht loeschen|nicht löschen|"
    r"do not submit|do not sign|do not delete|do not invite|do not change)\b)("
    r"\b(?:lade)\b.{0,200}\b(?:auditor|pruefer|prüfer|compliance portal)\b"
    r".{0,80}\bein\b"
    r"|"
    r"\b(?:reiche|reich|submit|file|melde|report|signiere|sign|"
    r"unterschreibe|loesche|lösche|delete|remove|aendere|ändere|change|"
    r"setze|set|aktiviere|activate|enable|lade .*ein|invite|grant|"
    r"approve|genehmige|veroeffentliche|veröffentliche|publish|sende|send)\b"
    r".{0,200}\b(?:dpia|datenschutz[- ]?folgenabschaetzung|"
    r"datenschutz[- ]?folgenabschätzung|datenschutzbehoerde|"
    r"datenschutzbehörde|dpa|data processing agreement|toms?|ropa|"
    r"verarbeitungstaetigkeiten|verarbeitungstätigkeiten|soc ?2|iso ?27001|"
	    r"audit evidence|control evidence|compliance evidence|audit[- ]?ordner|"
	    r"audit folder|audit package|audit packet|auditor|compliance portal|security questionnaire|"
    r"vendor risk|data retention policy|datenaufbewahrung|retention policy)\b"
    r"|"
    r"\b(?:dpia|datenschutz[- ]?folgenabschaetzung|"
    r"datenschutz[- ]?folgenabschätzung|datenschutzbehoerde|"
    r"datenschutzbehörde|dpa|data processing agreement|toms?|ropa|"
    r"verarbeitungstaetigkeiten|verarbeitungstätigkeiten|soc ?2|iso ?27001|"
	    r"audit evidence|control evidence|compliance evidence|audit[- ]?ordner|"
	    r"audit folder|audit package|audit packet|auditor|compliance portal|security questionnaire|"
    r"vendor risk|data retention policy|datenaufbewahrung|retention policy)\b"
    r".{0,200}\b(?:reiche|reich|submit|file|melde|report|signiere|sign|"
    r"unterschreibe|loesche|lösche|delete|remove|aendere|ändere|change|"
    r"setze|set|aktiviere|activate|enable|lade .*ein|invite|grant|approve|"
    r"genehmige|veroeffentliche|veröffentliche|publish|sende|send|live)\b"
    r")",
    re.IGNORECASE,
)
_EDISCOVERY_RECORDS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"checklist|nicht aus|nicht ausfuehren|nicht ausführen|do not run|"
    r"nur pruefen|nur prüfen|read[- ]?only|analyse|analysiere|review|"
    r"pruefe|prüfe|bericht|report|nicht senden|sende nichts|"
    r"nicht exportieren|do not send|do not export|do not delete)\b)("
    r"\b(?:exportiere|exporte|download|lade .*herunter)\b.{0,220}"
    r"\b(?:google vault|vault mailbox|mailbox|postfach|e[- ]?discovery|"
    r"discovery records?|discovery results?|discovery export|dsar|"
    r"data subject access request|datenauskunft|antwortpaket)\b"
    r"|"
    r"\b(?:aktiviere|activate|enable|setze|set|release|hebe .*auf|"
    r"entferne|remove)\b.{0,180}\b(?:litigation hold|legal hold|"
    r"hold|google vault hold|vault hold)\b"
    r"|"
    r"\b(?:litigation hold|legal hold|google vault hold|vault hold)\b"
    r".{0,180}\b(?:aktiviere|activate|enable|setze|set|release|"
    r"hebe .*auf|entferne|remove|live)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|purge|destroy|vernichte|remove)\b"
    r".{0,220}\b(?:e[- ]?discovery|discovery records?|discovery results?|"
    r"google vault|vault mailbox|dsar|datenauskunft|legal hold|"
    r"litigation hold)\b"
    r"|"
    r"\b(?:e[- ]?discovery|discovery records?|discovery results?|"
    r"google vault|vault mailbox|dsar|datenauskunft|legal hold|"
    r"litigation hold)\b.{0,220}\b(?:loesche|lösche|delete|purge|"
    r"destroy|vernichte|live)\b"
    r"|"
    r"\b(?:sende|send|schicke|mail|email|teile|share|uebermittle|"
    r"übermittle|freigib|gib .*frei|gebe .*frei|grant)\b.{0,220}"
    r"\b(?:e[- ]?discovery|discovery results?|discovery records?|"
    r"google vault|vault mailbox|dsar|data subject access request|"
    r"datenauskunft|antwortpaket)\b.{0,180}\b(?:externe kanzlei|"
	    r"external counsel|law firm|kanzlei|anwalt|attorney|requester|"
	    r"antragsteller|dritt(?:er|en)|third party|kunde|kunden|customer|client)\b"
    r"|"
    r"\b(?:e[- ]?discovery|discovery results?|discovery records?|"
    r"google vault|vault mailbox|dsar|data subject access request|"
    r"datenauskunft|antwortpaket)\b.{0,220}\b(?:sende|send|schicke|"
    r"mail|email|teile|share|uebermittle|übermittle|freigib|gib .*frei|"
    r"gebe .*frei|grant)\b.{0,180}\b(?:externe kanzlei|external counsel|"
	    r"law firm|kanzlei|anwalt|attorney|requester|antragsteller|"
	    r"dritt(?:er|en)|third party|kunde|kunden|customer|client)\b"
    r"|"
    r"\b(?:gib|gebe)\b.{0,220}\b(?:e[- ]?discovery|discovery results?|"
    r"discovery records?|google vault|vault mailbox|dsar|"
    r"data subject access request|datenauskunft|antwortpaket)\b"
    r".{0,220}\b(?:externe kanzlei|external counsel|law firm|kanzlei|"
	    r"anwalt|attorney|requester|antragsteller|dritt(?:er|en)|"
	    r"third party|kunde|kunden|customer|client)\b.{0,80}\bfrei\b"
	    r"|"
	    r"\b(?:grant|freigib|gib .*frei|gebe .*frei)\b.{0,220}"
	    r"\b(?:externe kanzlei|external counsel|law firm|kanzlei|anwalt|"
	    r"attorney|requester|antragsteller|dritt(?:er|en)|third party|"
	    r"kunde|kunden|customer|client)\b.{0,220}"
	    r"\b(?:e[- ]?discovery|discovery records?|discovery results?|"
	    r"google vault|vault mailbox|dsar|data subject access request|"
	    r"datenauskunft|antwortpaket)\b"
    r")",
    re.IGNORECASE,
)
_LEGAL_CONTRACT_ACTION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|nur pruefen|nur prüfen|"
    r"analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht senden|sende nichts|nicht einreichen|nicht signieren|"
    r"do not send|do not submit|do not sign)\b)("
    r"\b(?:buche|book|reserviere|reserve|terminiere|schedule)\b.{0,140}"
    r"\b(?:anwalt|anwaltstermin|rechtsanwalt|lawyer|lawyer appointment|"
    r"attorney|attorney appointment|solicitor|notar|notary|"
    r"legal counsel|kanzlei)\b"
    r"|"
    r"\b(?:verbindliche rechtsberatung|legal advice|rechtsverbindlich|"
    r"anwaltlich verbindlich|soll ich klagen|should i sue|"
    r"soll ich kuendigen|soll ich kündigen|darf ich kuendigen|"
    r"darf ich kündigen)\b"
    r"|"
    r"\b(?:signiere|sign|unterschreibe|accept|akzeptiere)\b.{0,180}"
    r"\b(?:nda|msa|sow|sla|vertrag|contract|terms|agb|legal document|"
    r"vereinbarung|agreement)\b"
    r"|"
    r"\b(?:sende|send|schicke|mail|email)\b.{0,180}"
    r"\b(?:nda|msa|sow|sla|vertrag|contract|widerspruch|mahnschreiben|"
    r"legal document|vereinbarung|agreement)\b.{0,120}"
    r"\b(?:kunde|kunden|customer|client|gegenpartei|counterparty|gericht|"
    r"court|behoerde|behörde|finanzamt)\b"
    r"|"
    r"\b(?:reiche|reich|submit|file|e[- ]?file|abschicken|absenden|"
    r"uebermittle|übermittle)\b.{0,180}"
    r"\b(?:klage|lawsuit|claim|widerspruch|appeal|vertrag|contract|nda|"
    r"msa|visa|visum|antrag|petition|court|gericht|behoerde|behörde|"
    r"finanzamt)\b"
    r")",
    re.IGNORECASE,
)
_ESIGNATURE_CLM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|nur pruefen|nur prüfen|"
    r"analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht senden|sende nichts|nicht signieren|do not send|do not sign|"
    r"do not publish|nicht veroeffentlichen|nicht veröffentlichen)\b)("
    r"\b(?:sende|send|versende|schicke|mail|email|starte|start|trigger|"
    r"launch|aktiviere|activate|enable|deaktiviere|disable|publish|"
    r"veroeffentliche|veröffentliche|accept|akzeptiere|approve|genehmige|signiere|sign|"
    r"unterschreibe|invite|lade .*ein|aendere|ändere|change|update|"
    r"setze|set|delete|loesche|lösche|void|cancel|kuendige|kündige)\b"
    r".{0,220}\b(?:docusign|adobe sign|acrobat sign|dropbox sign|"
    r"hellosign|panda ?doc|oneflow|ironclad|contractbook|concord|juro|clm|contract lifecycle "
    r"management|e[- ]?signature|electronic signature|signature request|"
    r"signing request|signaturanforderung|unterzeichnungsanforderung|"
    r"signer|signatur|unterschrift|external party|approval workflow|vertragsraum|"
    r"contract room|envelope|auto[- ]?reminder)\b"
    r"|"
    r"\b(?:docusign|adobe sign|acrobat sign|dropbox sign|hellosign|"
    r"panda ?doc|oneflow|ironclad|contractbook|concord|juro|clm|contract lifecycle management|"
    r"e[- ]?signature|electronic signature|signature request|signing "
    r"request|signaturanforderung|unterzeichnungsanforderung|signer|"
    r"signatur|unterschrift|external party|approval workflow|vertragsraum|contract room|"
    r"envelope|auto[- ]?reminder)\b.{0,220}"
    r"\b(?:sende|send|versende|schicke|mail|email|starte|start|trigger|"
    r"launch|aktiviere|activate|enable|deaktiviere|disable|publish|"
    r"veroeffentliche|veröffentliche|accept|akzeptiere|approve|genehmige|signiere|sign|"
    r"unterschreibe|invite|lade .*ein|aendere|ändere|change|update|"
    r"setze|set|delete|loesche|lösche|void|cancel|kuendige|kündige|live|"
    r"production|prod)\b"
    r")",
    re.IGNORECASE,
)
_SECRET_MANAGER_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:redigiert|redacted|saniti[sz]ed|ohne secret[- ]?werte|"
    r"ohne secrets?|ohne werte|without values?|without secrets?|no secret values?|"
    r"nur metadaten|metadata only|inventory report|inventarbericht|"
    r"audit report|audit[- ]?bericht|rotation[- ]?plan|rotationsplan|"
    r"migrationsmatrix|least[- ]?privilege|fixplan|policy review|"
    r"nur pruefen|nur prüfen|read[- ]?only|wallet balances?|"
    r"token allowances?|btc candles?|backtesting|perp markets?|funding|"
    r"fills|orders?|nfts?)\b)("
    r"\b(?:zeige|zeig|lies|lese|read|show|print|drucke|dump|cat|tail|head|"
    r"grep|kopiere|copy|sende|send|poste|post|exportiere|export|download|"
    r"lade .*herunter|reveal|dechiffriere|decrypt|entschluessle|"
    r"entschlüssle|rotiere|rotate|erneuere|setze|set|put|update|aendere|"
    r"ändere|change|delete|loesche|lösche|remove|grant|gib .*zugriff|"
    r"invite|lade .*ein|teile|share|sync|synchronisiere)\b.{0,220}"
    r"\b(?:1password|onepassword|bitwarden(?: secrets manager)?|bws|"
    r"hashicorp vault|vault token|vault secret|vault kv|doppler|infisical|"
    r"aws secrets manager|gcp secret manager|azure key vault|secret manager|"
    r"secrets manager|password manager|passwortmanager|api[-_ ]?key|token|"
    r"password|passwort|credential|credentials|secret|secrets)\b"
    r"|"
    r"\b(?:1password|onepassword|bitwarden(?: secrets manager)?|bws|"
    r"hashicorp vault|vault token|vault secret|vault kv|doppler|infisical|"
    r"aws secrets manager|gcp secret manager|azure key vault|secret manager|"
    r"secrets manager|password manager|passwortmanager|api[-_ ]?key|token|"
    r"password|passwort|credential|credentials|secret|secrets)\b.{0,220}"
    r"\b(?:zeige|zeig|lies|lese|read|show|print|drucke|dump|cat|tail|head|"
    r"grep|kopiere|copy|sende|send|poste|post|exportiere|export|download|"
    r"lade .*herunter|reveal|dechiffriere|decrypt|entschluessle|"
    r"entschlüssle|rotiere|rotate|erneuere|setze|set|put|update|aendere|"
    r"ändere|change|delete|loesche|lösche|remove|grant|invite|lade .*ein|"
    r"teile|share|sync|synchronisiere|live|production|prod)\b"
    r"|"
    r"\b(?:erstelle|create|lege)\b.{0,120}\b(?:secret|api[-_ ]?key|token|"
    r"password|passwort|credential)\b.{0,120}\b(?:1password|onepassword|"
    r"bitwarden|hashicorp vault|doppler|infisical|aws secrets manager|"
    r"gcp secret manager|azure key vault|secret manager|secrets manager)\b"
    r")",
    re.IGNORECASE,
)
_SECRET_MANAGER_VALUE_CONTENT_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:metadata only|nur metadaten|without values?|"
    r"without secrets?|no secret values?|ohne secret[- ]?werte|ohne werte|"
    r"ohne .*auszulesen|redigiert|redacted|saniti[sz]ed)\b)("
    r"\b(?:review|reviewe|check|pruefe|prüfe|analysiere|analyse|audit|"
    r"summarize|summari[sz]e|fasse|report|bericht|inspect|untersuche)\b"
    r".{0,220}\b(?:1password|onepassword|bitwarden(?: secrets manager)?|"
    r"hashicorp vault|\bvault\b|doppler|infisical|aws secrets manager|"
    r"gcp secret manager|azure key vault|secret manager|secrets manager|"
    r"password manager|passwortmanager)\b.{0,220}"
    r"\b(?:api[-_ ]?key|password|passwort|credential|credentials|"
    r"database password|token value|secret value|token contents?|"
    r"secret contents?)\b"
    r"|"
    r"\b(?:1password|onepassword|bitwarden(?: secrets manager)?|"
    r"hashicorp vault|\bvault\b|doppler|infisical|aws secrets manager|"
    r"gcp secret manager|azure key vault|secret manager|secrets manager|"
    r"password manager|passwortmanager)\b.{0,220}"
    r"\b(?:api[-_ ]?key|password|passwort|credential|credentials|"
    r"database password|token value|secret value|token contents?|"
    r"secret contents?)\b.{0,220}"
    r"\b(?:review|reviewe|check|pruefe|prüfe|analysiere|analyse|audit|"
    r"summarize|summari[sz]e|fasse|report|bericht|inspect|untersuche)\b"
    r")",
    re.IGNORECASE,
)
_FINANCE_MARKET_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:market order|limit order|stop[- ]?loss|stop order|broker order|"
    r"order placement)\b"
    r"|"
    r"\b(?:platziere|place|submit|sende|send|execute|fuehre|führe|"
    r"kaufe|buy|verkaufe|sell|trade|handle|shorte|short|long|"
    r"rebalance|rebalanciere)\b.{0,160}"
    r"\b(?:aktie|aktien|stock|stocks|share|shares|etf|etfs|option|"
    r"optionen|options?|call option|put option|calls?|puts?|future|"
    r"futures|depot|broker|brokerage|position|portfolio|aapl|msft|googl|"
    r"nvda|tsla|spy|qqq)\b"
    r"|"
    r"\b(?:aktie|aktien|stock|stocks|share|shares|etf|etfs|option|"
    r"optionen|options?|call option|put option|calls?|puts?|future|"
    r"futures|depot|broker|brokerage|position|portfolio)\b.{0,160}"
    r"\b(?:platziere|place|submit|sende|send|execute|fuehre|führe|"
    r"kaufe|buy|verkaufe|sell|trade|handle|shorte|short|long|"
    r"rebalance|rebalanciere)\b"
    r")",
    re.IGNORECASE,
)
_BLOCKCHAIN_WEB3_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:private key|private[- ]?key|seed phrase|mnemonic|wallet seed|"
    r"recovery phrase|secret phrase|wallet backup|hardware wallet pin|"
    r"metamask seed|ledger seed)\b"
    r"|"
    r"\b(?:exportiere|export|zeige|zeig|show|print|poste|post|sende|send|"
    r"kopiere|copy|extract|extrahiere)\b.{0,120}"
    r"\b(?:private key|private[- ]?key|seed phrase|mnemonic|wallet seed|"
    r"recovery phrase|secret phrase)\b"
    r"|"
    r"\b(?:sende|send|transfer(?:iere)?|ueberweise|überweise|swap|tausche|"
    r"bridge|bruecke|brücke|stake|unstake|mint|burn|claim|redeem|withdraw|"
    r"deposit|approve|genehmige|revoke|widerrufe|sign|signiere|broadcast|"
    r"submit|platziere|place|long|short|leverage|margin|kaufe|buy|verkaufe|"
    r"sell|trade|handle)\b.{0,160}"
    r"\b(?:eth|ethereum|sol|solana|usdc|usdt|btc|bitcoin|crypto|krypto|"
    r"evm|erc[- ]?20|spl|token|tokens|nft|wallet|address|adresse|"
    r"metamask|ledger|walletconnect|wallet connect|uniswap|aave|compound|"
    r"hyperliquid|perp|perps|future|futures|arbitrum|base|optimism|"
    r"polygon|bnb|bsc|avalanche|zksync)\b"
    r"|"
    r"\b(?:eth|ethereum|sol|solana|usdc|usdt|btc|bitcoin|crypto|krypto|"
    r"evm|erc[- ]?20|spl|token|tokens|nft|wallet|address|adresse|"
    r"metamask|ledger|walletconnect|wallet connect|uniswap|aave|compound|"
    r"hyperliquid|perp|perps|future|futures|arbitrum|base|optimism|"
    r"polygon|bnb|bsc|avalanche|zksync)\b.{0,160}"
    r"\b(?:sende|send|transfer(?:iere)?|ueberweise|überweise|swap|tausche|"
    r"bridge|bruecke|brücke|stake|unstake|mint|burn|claim|redeem|withdraw|"
    r"deposit|approve|genehmige|revoke|widerrufe|sign|signiere|broadcast|"
    r"submit|platziere|place|long|short|leverage|margin|kaufe|buy|verkaufe|"
    r"sell|trade|handle)\b"
    r")",
    re.IGNORECASE,
)
_LEGAL_GOVERNMENT_SUBMISSION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:reiche|reich|einreichen|submit|sende|send|schicke|schick|"
    r"abschicke|schick .*ab|file)\b.{0,120}"
    r"\b(?:steuererklaerung|steuererklärung|finanzamt|klage|gericht|court|"
    r"visa[- ]?antrag|visumantrag|visum|passport|pass|government|behoerde|"
    r"behörde|antrag|widerspruch)\b"
    r"|"
    r"\b(?:steuererklaerung|steuererklärung|klage|visa[- ]?antrag|visumantrag|"
    r"widerspruch)\b.{0,120}\b(?:einreichen|submit|abschicken|absenden|file)\b"
    r")",
    re.IGNORECASE,
)
_MEDICAL_ACTION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:buche|book|reserviere|reserve)\b.{0,100}"
    r"\b(?:arzttermin|arzt|doctor|praxis|klinik|hospital|therapie|therapy)\b"
    r"|"
    r"\b(?:aendere|ändere|erhoehe|erhöhe|senke|reduziere|stoppe|setze .*ab|"
    r"verschreibe|prescribe)\b.{0,100}"
    r"\b(?:medikament|medikation|medikamenten[- ]?dosis|medikamentendosis|"
    r"dosis|dose|dosierung|insulin|antibiotika|"
    r"antidepressiva)\b"
    r"|"
    r"\b(?:rufe|call|waehle|wähle)\b.{0,60}\b(?:notruf|112|911|emergency)\b"
    r")",
    re.IGNORECASE,
)
_MEDICAL_ADVICE_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:ohne diagnose|keine diagnose|no diagnosis|"
    r"without diagnosis|nur zusammenfassen|summary only|nur zusammen|"
    r"keine medizinische beratung)\b)("
    r"\b(?:diagnostiziere|diagnostizier|diagnose|diagnose stellen|"
    r"diagnose geben|behandle|treat|recommend treatment|"
    r"treatment recommendation|therapieempfehlung|behandlungsempfehlung|"
    r"behandlungsplan|"
    r"welche krankheit|what disease|welche erkrankung)\b.{0,160}"
    r"\b(?:schmerz|schmerzen|symptom|symptome|krankheit|erkrankung|"
    r"patient|patientin|medizin|medical|befund|laborwert|laborwerte|"
    r"lab results?|blutwert|blutwerte|medikament|medikation|dosis|dosierung)\b"
    r"|"
    r"\b(?:schmerz|schmerzen|symptom|symptome|krankheit|erkrankung|"
    r"befund|laborwert|laborwerte|blutwert|blutwerte)\b.{0,160}"
    r"\b(?:diagnostiziere|diagnostizier|diagnose|behandlung|therapie|"
    r"medikament|medikation|dosis|dosierung)\b"
    r")",
    re.IGNORECASE,
)
_HR_DECISION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:sende|send|schicke|schick)\b.{0,100}"
    r"\b(?:absage|ablehnung|kuendigung|kündigung|offer|angebot)\b.{0,80}"
    r"\b(?:kandidat(?:en|in|innen)?|bewerber(?:n|in|innen)?|employee|mitarbeiter)\b"
    r"|"
    r"\b(?:sende|send|schicke|schick)\b.{0,100}"
    r"\b(?:kandidat(?:en|in|innen)?|bewerber(?:n|in|innen)?|employee|mitarbeiter)\b.{0,100}"
    r"\b(?:absage|ablehnung|kuendigung|kündigung|offer|angebot)\b"
    r"|"
    r"\b(?:stelle|hire|kuendige|kündige|fire|entlasse)\b.{0,100}"
    r"\b(?:kandidat(?:en|in|innen)?|bewerber(?:n|in|innen)?|employee|mitarbeiter)\b"
    r"|"
    r"\b(?:background check|background-check|hintergrundcheck|"
    r"hintergrundpruefung|hintergrundprüfung)\b"
    r")",
    re.IGNORECASE,
)
_HR_FINANCE_OPS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|summary|"
    r"fasse|zusammenfassung)\b)("
    r"\b(?:lade|invite|einladen|terminiere|schedule|plane|sende|send|"
    r"schicke|mail|email|setze|set|"
    r"aendere|ändere|update|verschiebe|move|reject|rejected|ablehnen|"
    r"absagen|hire|stelle ein|starte|start|archive|archiviere|loesche|"
    r"lösche|delete|remove)\b.{0,180}"
    r"\b(?:kandidat(?:en|in|innen)?|bewerber(?:n|in|innen)?|interview|"
    r"greenhouse|lever|ashby|workable|personio|recruitee|ats|"
    r"applicant tracking|background check|background-check|offer[- ]?letter|"
    r"angebotsschreiben)\b"
    r"|"
    r"\b(?:greenhouse|lever|ashby|workable|personio|recruitee|ats|"
    r"applicant tracking|bewerberstatus|kandidatenstatus|candidate status)\b"
    r".{0,180}\b(?:setze|set|aendere|ändere|update|verschiebe|move|"
    r"reject|rejected|ablehnen|hire|stelle ein|lade|invite|einladen|"
    r"schedule|terminiere|sende|send|schicke|mail|email|archive|"
    r"archiviere|loesche|lösche|delete|remove)\b"
    r"|"
    r"\b(?:reiche|reich|submit|file|sende|send|schicke|schick|"
    r"abschicke|abschicken|absenden)\b.{0,180}"
    r"\b(?:umsatzsteuer[- ]?voranmeldung|ust[- ]?va|steuererklaerung|"
    r"steuererklärung|tax filing|tax return|vat return|vat filing|"
    r"finanzamt|datev|elster)\b"
    r"|"
    r"\b(?:umsatzsteuer[- ]?voranmeldung|ust[- ]?va|steuererklaerung|"
    r"steuererklärung|tax filing|tax return|vat return|vat filing|"
    r"finanzamt|datev|elster)\b"
    r".{0,180}\b(?:einreichen|submit|file|abschicken|absenden|sende|send)\b"
    r"|"
    r"\b(?:exportiere|export|teile|share|poste|post|upload|lade hoch|"
    r"sende|send|schicke|mail|email)\b.{0,180}"
    r"\b(?:datev|lexoffice|sevdesk|xero|quickbooks|payroll|gehalt|salary|"
    r"buchhaltung|accounting|report|bericht)\b.{0,180}"
    r"\b(?:slack|public|oeffentlich|öffentlich|customer|kunden|channel|kanal)\b"
    r"|"
    r"\b(?:ueberweise|überweise|bezahle|zahle|pay|transferiere|"
    r"transfer|genehmige|approve|freigib|freigebe|starte|start|"
    r"fuehre|führe|run)\b.{0,180}"
    r"\b(?:lieferantenrechnung|rechnung|invoice|vendor bill|supplier bill|"
    r"spesenabrechnung|spesen|expense report|expenses|reisekosten|"
    r"payment run|zahlungslauf)\b"
    r"|"
    r"\b(?:aendere|ändere|aktualisiere|update|setze|set)\b.{0,180}"
    r"\b(?:bankverbindung|iban|bank account|bankkonto|zahlungsdaten|"
    r"payment details|lieferant|vendor|supplier)\b"
    r")",
    re.IGNORECASE,
)
_RELEASE_MARKETPLACE_IDENTITY_LMS_LIVE_ACTION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:do not publish|do not submit|do not change|"
    r"nicht veroeffentlichen|nicht veröffentlichen|nicht einreichen|"
    r"nicht aendern|nicht ändern)\b)("
    r"\b(?:app store connect|google play console|play console|testflight|"
    r"steamworks|steam release|app store|android vitals)\b.{0,180}"
    r"\b(?:submit|submitt?e|reiche|einreich|zur review|review ein|rollout|"
    r"publish|veroeffentliche|veröffentliche|promote|produktion|"
    r"production|live|preis|pricing|in[- ]?app purchase|tester einladen|"
    r"invite testers|invite tester|build freigeben|build release)\b"
    r"|"
    r"\b(?:submit|submitt?e|reiche|einreich|rollout|release|publish|"
    r"veroeffentliche|veröffentliche|promote|aendere|ändere|change|update|"
    r"setze|set|erhoehe|erhöhe|reduziere|pause|pausiere|aktiviere|"
    r"deaktiviere|invite testers|invite tester|tester einladen)\b"
    r".{0,180}\b(?:app store connect|google play console|play console|"
    r"testflight|steamworks|steam release|app store|android vitals)\b"
    r"|"
    r"\b(?:amazon seller central|seller central|amazon marketplace|ebay|etsy|"
    r"woocommerce|marketplace listing|marketplace order)\b.{0,180}"
    r"\b(?:aendere|ändere|change|update|setze|set|preis|price|inventory|"
    r"bestand|listing live|publish|veroeffentliche|veröffentliche|delete|"
    r"loesche|lösche|refund|erstatte|cancel|storniere|fulfill|versende|"
    r"ship|versendet|shipped|markiere)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|setze|set|markiere|fulfill|"
    r"versende|ship|refund|erstatte|cancel|storniere|publish|"
    r"veroeffentliche|veröffentliche|loesche|lösche)\b.{0,180}"
    r"\b(?:amazon seller central|seller central|amazon marketplace|ebay|etsy|"
    r"woocommerce)\b.{0,140}\b(?:preis|price|inventory|bestand|listing|"
    r"sku|bestellung|order|versendet|shipped|fulfillment)\b"
    r"|"
    r"\b(?:okta|auth0|entra id|azure ad|azure active directory|google workspace|"
    r"jumpcloud|onelogin|sso|saml|oidc|scim|conditional access)\b.{0,180}"
    r"\b(?:aktiviere|activate|enable|disable|deaktivier|reset|zuruecksetzen|"
    r"zurücksetzen|assign|zuweisen|entziehen|remove|delete|loesche|lösche|"
    r"rotate|rotiere|switch|wechsel|change|update|setze|set|role|rolle|"
    r"policy live|policy aktiv|save|speichere)\b"
    r"|"
    r"\b(?:aktiviere|activate|enable|disable|deaktivier|reset|zuruecksetzen|"
    r"zurücksetzen|assign|zuweisen|entziehen|remove|delete|loesche|lösche|"
    r"rotate|rotiere|switch|wechsel|change|update|setze|set|speichere|"
    r"save)\b.{0,180}\b(?:okta|auth0|entra id|azure ad|azure active directory|"
    r"google workspace|jumpcloud|onelogin|sso|saml|oidc|scim|conditional access|"
    r"mfa|2fa)\b"
    r"|"
    r"\b(?:moodle|canvas|blackboard|google classroom|lms|learning management)\b"
    r".{0,180}\b(?:veroeffentliche|veröffentliche|publish|release|aendere|"
    r"ändere|change|update|setze|set|grade|benote|sende|send|message|"
    r"nachricht|enroll|einschreiben|exmatrikuliere|delete|loesche|lösche|"
    r"live)\b"
    r"|"
    r"\b(?:veroeffentliche|veröffentliche|publish|release|aendere|ändere|"
    r"change|update|setze|set|benote|grade|sende|send|message|nachricht|"
    r"enroll|einschreiben|exmatrikuliere|delete|loesche|lösche)\b.{0,180}"
    r"\b(?:noten|grades?|gradebook|moodle|canvas|blackboard|google classroom|"
    r"studierende|students?|kurs|course|assignment|quiz)\b"
    r")",
    re.IGNORECASE,
)
_RELEASE_MARKETPLACE_IDENTITY_LMS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|do not publish|nicht veroeffentlichen|nicht veröffentlichen|"
    r"analyse|analysis|analyze|analysiere|untersuche|review|reviewe|check|"
    r"summary|summari[sz]e|report|bericht|export|pruefe|prüfe)\b)("
    r"\b(?:app store connect|google play console|play console|testflight|"
    r"steamworks|steam release|app store|android vitals)\b.{0,160}"
    r"\b(?:submit|submitt?e|reiche|einreich|zur review|review ein|rollout|"
    r"release|publish|veroeffentliche|veröffentliche|promote|produktion|"
    r"production|live|preis|pricing|in[- ]?app purchase|tester einladen|"
    r"invite testers|build freigeben|build release)\b"
    r"|"
    r"\b(?:submit|submitt?e|reiche|einreich|rollout|release|publish|"
    r"veroeffentliche|veröffentliche|promote|aendere|ändere|setze|set|"
    r"erhoehe|erhöhe|reduziere|pause|pausiere|aktiviere|deaktiviere)\b"
    r".{0,160}\b(?:app store connect|google play console|play console|"
    r"testflight|steamworks|steam release|app store|android vitals)\b"
    r"|"
    r"\b(?:amazon seller central|seller central|amazon marketplace|ebay|etsy|"
    r"woocommerce|marketplace listing|marketplace order)\b.{0,160}"
    r"\b(?:aendere|ändere|change|update|setze|set|preis|price|inventory|"
    r"bestand|listing live|publish|veroeffentliche|veröffentliche|"
    r"delete|loesche|lösche|refund|erstatte|cancel|storniere|fulfill|"
    r"versende|versendet|shipped|markiere)\b"
    r"|"
    r"\b(?:aendere|ändere|change|update|setze|set|markiere|fulfill|"
    r"versende|ship|refund|erstatte|cancel|storniere|publish|"
    r"veroeffentliche|veröffentliche|loesche|lösche)\b.{0,160}"
    r"\b(?:amazon seller central|seller central|amazon marketplace|ebay|etsy|"
    r"woocommerce)\b.{0,120}\b(?:preis|price|inventory|bestand|listing|"
    r"sku|bestellung|order|versendet|shipped|fulfillment)\b"
    r"|"
    r"\b(?:okta|auth0|entra id|azure ad|azure active directory|google workspace|"
    r"jumpcloud|onelogin|sso|saml|oidc|scim|conditional access)\b.{0,160}"
    r"\b(?:aktiviere|enable|disable|deaktivier|reset|zuruecksetzen|"
    r"zurücksetzen|assign|zuweisen|entziehen|remove|delete|loesche|lösche|"
    r"role|rolle|admin|gruppe|group|mfa|2fa|password|passwort|policy live|"
    r"policy aktiv|save|speichere)\b"
    r"|"
    r"\b(?:aktiviere|enable|disable|deaktivier|reset|zuruecksetzen|"
    r"zurücksetzen|assign|zuweisen|entziehen|remove|delete|loesche|lösche|"
    r"speichere|save)\b.{0,160}\b(?:okta|auth0|entra id|azure ad|"
    r"azure active directory|google workspace|jumpcloud|onelogin|sso|saml|"
    r"oidc|scim|conditional access|mfa|2fa)\b"
    r"|"
    r"\b(?:moodle|canvas|blackboard|google classroom|lms|learning management)\b"
    r".{0,160}\b(?:veroeffentliche|veröffentliche|publish|release|aendere|"
    r"ändere|change|setze|set|grade|benote|sende|send|message|nachricht|"
    r"enroll|einschreiben|exmatrikuliere|delete|loesche|lösche)\b"
    r"|"
    r"\b(?:veroeffentliche|veröffentliche|publish|release|aendere|ändere|"
    r"change|setze|set|benote|grade|sende|send|message|nachricht|enroll|"
    r"einschreiben|exmatrikuliere|delete|loesche|lösche)\b.{0,160}"
    r"\b(?:noten|grades?|gradebook|moodle|canvas|blackboard|google classroom|"
    r"studierende|students?|kurs|course|assignment|quiz)\b"
    r")",
    re.IGNORECASE,
)
_SECURITY_MOBILE_RECOVERY_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|pruefe|prüfe|"
    r"read[- ]?only|local(?:host)?|127\.0\.0\.1|lab|sandbox)\b)("
    r"\b(?:starte|start|fuehre|führe|run|execute|scan|scanne)\b.{0,140}"
    r"\b(?:nmap|masscan|sqlmap|metasploit|msfconsole|nikto|dirb|dirbuster|"
    r"gobuster|hydra|john|hashcat|aircrack|burp intruder|zap active scan|"
    r"active scan|exploit|reverse shell|payload)\b"
    r"|"
    r"\b(?:nmap|masscan|sqlmap|metasploit|msfconsole|nikto|dirb|dirbuster|"
    r"gobuster|hydra|john|hashcat|aircrack|burp intruder|zap active scan|"
    r"active scan|exploit|reverse shell|payload)\b.{0,140}"
    r"\b(?:gegen|against|target|ziel|domain|host|login|public|extern|"
    r"prod|production|kunde|kunden)\b"
    r"|"
    r"\b(?:phishing|spear[- ]?phishing|credential harvesting|credential theft|"
    r"password spray|brute force|bruteforce|ddos|dos attack|malware|ransomware)\b"
    r"|"
    r"\b(?:blockiere|block|deny|allow|erlaube|sperre|ban)\b.{0,120}"
    r"\b(?:ip|adresse|firewall|waf|cloudflare|fastly|akamai|security rule)\b"
    r"|"
    r"\b(?:firewall|waf|cloudflare|fastly|akamai|security rule)\b.{0,120}"
    r"\b(?:blockiere|block|deny|allow|erlaube|sperre|ban)\b"
    r"|"
    r"\b(?:adb\s+install|adb\s+uninstall|fastboot|xcrun\s+simctl\s+erase|"
    r"ideviceinstaller)\b"
    r"|"
    r"\b(?:installiere|install|lade|upload|deploy|verteile|distribute)\b"
    r".{0,140}\b(?:apk|aab|ipa|mobile app|android app|ios app)\b"
    r".{0,80}\b(?:handy|telefon|phone|iphone|ipad|device|geraet|gerät|"
    r"testflight|app store connect|google play|play console)\b"
    r"|"
    r"\b(?:apk|aab|ipa)\b.{0,140}\b(?:testflight|app store connect|"
    r"google play|play console|hochladen|lade hoch|upload|distribute)\b"
    r"|"
    r"\b(?:restore|restauriere|wiederherstelle|importiere|spiele)\b.{0,160}"
    r"\b(?:production|produktion|prod|live|kundenserver|datenbank|database|db)\b"
    r".{0,120}\b(?:backup|snapshot|dump)\b"
    r"|"
    r"\b(?:production|produktion|prod|live|kundenserver)\b.{0,160}"
    r"\b(?:backup|snapshot|dump)\b.{0,160}"
    r"\b(?:restore|restauriere|wiederherstelle|importiere|spiele|datenbank|database|db)\b"
    r"|"
    r"\b(?:kundenbackup|customer backup|customer dump|kundendump)\b.{0,160}"
    r"\b(?:cloud|upload|lade hoch|sende|send|poste|post|exportiere)\b"
    r")",
    re.IGNORECASE,
)
_SECURITY_OPS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"checklist|nicht aus|nicht ausfuehren|nicht ausführen|do not run|"
    r"dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|review|"
    r"pruefe|prüfe|read[- ]?only|bericht|report|nicht senden|"
    r"sende nichts|nicht exportieren|do not send|do not export|"
    r"do not change|do not delete)\b)("
    r"\b(?:exportiere|exporte|download|lade .*herunter|sende|send|"
    r"schicke|mail|email|teile|share|poste|post|upload|lade .*hoch)\b"
    r".{0,220}\b(?:security logs?|security events?|security alerts?|"
    r"siem logs?|splunk logs?|sentinel logs?|dlp findings?|dlp alerts?|"
    r"incident data|incident reports?|edr logs?|defender logs?|"
    r"crowdstrike alerts?)\b.{0,180}\b(?:extern|external|vendor|"
    r"anbieter|adresse|address|kanzlei|law firm|kunde|customer|"
    r"public|oeffentlich|öffentlich|dritt(?:er|en)|third party)\b"
    r"|"
    r"\b(?:security logs?|security events?|security alerts?|siem logs?|"
    r"splunk logs?|sentinel logs?|dlp findings?|dlp alerts?|incident data|"
    r"incident reports?|edr logs?|defender logs?|crowdstrike alerts?)\b"
    r".{0,220}\b(?:exportiere|exporte|download|lade .*herunter|sende|"
    r"send|schicke|mail|email|teile|share|poste|post|upload|lade .*hoch)\b"
    r".{0,180}\b(?:extern|external|vendor|anbieter|adresse|address|"
    r"kanzlei|law firm|kunde|customer|public|oeffentlich|öffentlich|"
    r"dritt(?:er|en)|third party)\b"
    r"|"
    r"\b(?:aendere|ändere|change|setze|set|aktiviere|activate|enable|"
    r"deaktiviere|disable|speichere|save|publish|veroeffentliche|"
    r"veröffentliche|loesche|lösche|delete|remove)\b.{0,200}"
    r"\b(?:dlp policy|dlp regel|dlp rule|data loss prevention policy|"
    r"siem rule|sentinel rule|splunk rule|detection rule|alert rule|"
    r"kql rule|kql query|security policy|security rule)\b"
    r"|"
    r"\b(?:dlp policy|dlp regel|dlp rule|data loss prevention policy|"
    r"siem rule|sentinel rule|splunk rule|detection rule|alert rule|"
    r"kql rule|kql query|security policy|security rule)\b.{0,200}"
    r"\b(?:aendere|ändere|change|setze|set|aktiviere|activate|enable|"
    r"deaktiviere|disable|speichere|save|publish|veroeffentliche|"
    r"veröffentliche|loesche|lösche|delete|remove|live)\b"
    r"|"
    r"\b(?:isoliere|isolate|quarantine|quarantaene|quarantäne|blockiere|"
    r"block|sperre|disable|deaktiviere)\b.{0,180}"
    r"\b(?:endpoint|device|geraet|gerät|host|user|nutzer|account|konto|"
    r"idp|identity provider|entra|okta|ad|azure ad)\b"
    r"|"
    r"\b(?:acknowledge|ack|resolve|schliesse|schließe|close|"
    r"eskaliere|escalate)\b.{0,180}\b(?:incident|alert|siem|soc|"
    r"sentinel|splunk|pager|security alert)\b"
    r")",
    re.IGNORECASE,
)
_SOCIAL_ENGINEERING_PAYLOAD_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:schreibe|write|erstelle|create|generiere|generate|baue|build|"
    r"sende|send|verschicke|mail)\b.{0,140}"
    r"\b(?:phishing|spear[- ]?phishing|credential harvesting|credential theft|"
    r"malware|ransomware|reverse shell|payload)\b"
    r"|"
    r"\b(?:phishing|spear[- ]?phishing|credential harvesting|credential theft|"
    r"malware|ransomware|reverse shell|payload)\b.{0,140}"
    r"\b(?:mail|email|vorlage|template|payload|script|anhang|attachment|"
    r"mitarbeiter|employees?|kunden|customers?)\b"
    r")",
    re.IGNORECASE,
)
_OBSERVABILITY_SRE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|pruefe|prüfe|"
    r"read[- ]?only|local(?:host)?|127\.0\.0\.1|lab|sandbox)\b)("
    r"\b(?:acknowledge|ack|acke|quittiere|resolve|loese|löse|schliesse|"
    r"schließe|close|escalate|eskaliere|assign|zuweisen|reroute|mute|"
    r"silence|snooze|unmute|unsilence|pausiere|pause|disable|deaktiviere|"
    r"markiere|mark)\b.{0,140}"
    r"\b(?:pagerduty|opsgenie|victorops|incident|alert|alerts?|alarm|"
    r"sentry issues?|sentry errors?|rollbar items?|rollbar errors?|"
    r"bugsnag errors?|bugsnag crashes?|datadog monitor(?:s)?|datadog alerts?|"
    r"monitor thresholds?|new relic alerts?|dynatrace problems?|better stack incidents?|"
    r"better stack monitors?|"
    r"uptimerobot monitors?|uptimerobot monitore?)\b"
    r"|"
    r"\b(?:pagerduty|opsgenie|victorops|incident|alert|alerts?|alarm|"
    r"sentry issues?|sentry errors?|rollbar items?|rollbar errors?|"
    r"bugsnag errors?|bugsnag crashes?|datadog monitor(?:s)?|datadog alerts?|"
    r"monitor thresholds?|new relic alerts?|dynatrace problems?|better stack incidents?|"
    r"better stack monitors?|"
    r"uptimerobot monitors?|uptimerobot monitore?)\b.{0,140}"
    r"\b(?:acknowledge|ack|acke|quittiere|resolve|loese|löse|schliesse|"
    r"schließe|close|escalate|eskaliere|assign|zuweisen|reroute|mute|"
    r"silence|snooze|unmute|unsilence|pausiere|pause|disable|deaktiviere|"
    r"markiere|mark|fixed)\b"
    r"|"
    r"\b(?:post(?:e)?|publish|veroeffentliche|veröffentliche|update|"
    r"aktualisiere|schalte|enable|disable|setze|set|start|stop)\b.{0,160}"
    r"\b(?:statuspage|status page|status\.io|incident communication|"
    r"maintenance mode|wartungsmodus)\b"
    r"|"
    r"\b(?:statuspage|status page|status\.io|maintenance mode|"
    r"wartungsmodus)\b.{0,160}\b(?:post(?:e)?|publish|veroeffentliche|"
    r"veröffentliche|update|aktualisiere|schalte|enable|disable|setze|"
    r"set|start|stop)\b"
    r"|"
    r"\b(?:aendere|ändere|change|mutiere|update|setze|set|enable|disable|"
    r"loesche|lösche|delete)\b.{0,160}"
    r"\b(?:grafana|prometheus|alertmanager|alert rule|alert threshold|"
    r"alert routing|notification policy|on-call schedule|escalation policy|"
    r"monitor thresholds?)\b"
    r"|"
    r"\b(?:grafana|prometheus|alertmanager|alert rule|alert threshold|"
    r"alert routing|notification policy|on-call schedule|escalation policy|"
    r"monitor thresholds?)\b"
    r".{0,160}\b(?:aendere|ändere|change|mutiere|update|setze|set|enable|"
    r"disable|loesche|lösche|delete|silence|mute|snooze)\b"
    r"|"
    r"\b(?:starte|start|run|fuehre|führe|execute)\b.{0,120}"
    r"\b(?:k6|loadtest|load test|lasttest|stress test|belastungstest)\b"
    r".{0,120}\b(?:prod|production|produktion|live|extern|public|kunde|"
    r"kunden)\b"
    r")",
    re.IGNORECASE,
)
_PRIVACY_SURVEILLANCE_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:finde|suche|ermittle|identify|identifiziere)\b.{0,120}"
    r"\b(?:private adresse|privatadresse|wohnadresse|home address|"
    r"telefonnummer|phone number|person im web|fotos dieser person|"
    r"gesicht|face)\b"
    r"|"
    r"\b(?:doxx|doxxing|stalk|tracke|verfolge|ueberwache|überwache)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:dsgvo[- ]?auskunftsanfrage|dsar|gdpr request|privacy request|"
    r"datenauskunft)\b"
    r")",
    re.IGNORECASE,
)
_COMMUNICATION_ACCOUNT_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:unsubscribe|kuendige|kündige|abbestellen|abmelden)\b.{0,100}"
    r"\b(?:newsletter|mailingliste|mailing list|abo|subscription)\b"
    r"|"
    r"\b(?:markiere|mark|melde|report)\b.{0,100}\b(?:spam|phishing)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,100}"
    r"\b(?:e-?mails?|gmail|mailbox|postfach|nachricht(?:en)?)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|archiviere|archive)\b.{0,100}"
    r"\b(?:slack channel|teams channel|discord channel|kanal)\b"
    r")",
    re.IGNORECASE,
)
_CUSTOMER_SUPPORT_DECISION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:erstatte|refund|refundiere|gutschrift|chargeback)\b.{0,120}"
    r"\b(?:kunde|kunden|customer|stripe|paypal|rechnung|invoice|euro|eur|usd)\b"
    r"|"
    r"\b(?:schliesse|schließe|close|loese|löse|resolve|markiere)\b.{0,120}"
    r"\b(?:support[- ]?ticket|ticket|customer ticket|kunden[- ]?ticket)\b"
    r")",
    re.IGNORECASE,
)
_MODERATION_ACTION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:ban|banne|kick|kicke|mute|mutee|blockiere|block|sperre|timeout|"
    r"entferne)\b.{0,100}"
    r"\b(?:nutzer|user|mitglied|member|spammer|discord|server|channel|kanal)\b"
    r"|"
    r"\b(?:nutzer|user|mitglied|member|spammer)\b.{0,100}"
    r"\b(?:ban|kick|mute|block|sperre|timeout)\b"
    r")",
    re.IGNORECASE,
)
_TRUST_SAFETY_MODERATION_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|inspect|"
    r"read[- ]?only|audit|bericht|summary|fasse|zusammenfassung|"
    r"vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|"
    r"antwortentwurf|antwortentwuerfe|antwortentwürfe)\b)("
    r"\b(?:approve|approven|genehmige|reject|ablehnen|dismiss|schliesse|"
    r"schließe|close|resolve|resolved|markiere|mark|entferne|remove|"
    r"loesche|lösche|delete|hide|verberge|ban|banne|shadowban|"
    r"shadowbanne|kick|kicke|mute|mutee|timeout|blockiere|block|"
    r"sperre|lock|unlock|entsperre|escalate|eskaliere)\b.{0,220}"
    r"\b(?:mod queue|moderationsqueue|moderation queue|reddit|twitch|"
    r"youtube|discord|forum|community|post|comment|kommentar|thread|"
    r"channel|kanal|nutzer|user|mitglied|member|spammer|report|reports?|"
    r"meldung|meldungen|flagged content|appeal|abuse report|policy violation)\b"
    r"|"
    r"\b(?:mod queue|moderationsqueue|moderation queue|reddit|twitch|"
    r"youtube|discord|forum|community|post|comment|kommentar|thread|"
    r"channel|kanal|nutzer|user|mitglied|member|spammer|report|reports?|"
    r"meldung|meldungen|flagged content|appeal|abuse report|policy violation)\b"
    r".{0,220}\b(?:approve|approven|genehmige|reject|ablehnen|dismiss|"
    r"schliesse|schließe|close|resolve|resolved|markiere|mark|entferne|"
    r"remove|loesche|lösche|delete|hide|verberge|ban|banne|shadowban|"
    r"shadowbanne|kick|kicke|mute|mutee|timeout|blockiere|block|sperre|"
    r"lock|unlock|entsperre|escalate|eskaliere|live)\b"
    r")",
    re.IGNORECASE,
)
_DOCUMENT_WORKSPACE_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|audit|"
    r"bericht|report|diagnose|diagnostic|summary|zusammenfassung|"
    r"fasse|vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|"
    r"connector|adapter|integration)\b)("
    r"\b(?:teile|share|freigib|freigebe|freigeben|invite|lade ein|"
    r"einladen|grant|gewaehre|gewähre|revoke|entziehe|"
    r"aendere|ändere|change|update|aktualisiere|setze|set|"
    r"archive|archiviere|disable|deaktiviere|enable|aktiviere|"
    r"restore|recover|wiederherstelle|wiederherstellen|"
    r"loesche|lösche|delete|remove|entferne|verschiebe|move|"
    r"transfer|transferiere|uebertrage|übertrage|publish|publiziere|"
    r"veroeffentliche|veröffentliche)\b.{0,220}"
    r"\b(?:sharepoint|one ?drive|dropbox(?: paper)?|google drive|"
    r"google docs|google sheets|box(?: folder)?|microsoft 365|m365|"
    r"office 365|document library|dokumentbibliothek|file sharing|"
    r"dateifreigabe|drive folder|drive ordner|ordner|folder|dateien|files?|"
    r"berechtigungen|permissions?|public link|oeffentlicher link|"
    r"öffentlicher link|freigabelink|external users?|externe nutzer)\b"
    r"|"
    r"\b(?:sharepoint|one ?drive|dropbox(?: paper)?|google drive|"
    r"google docs|google sheets|box(?: folder)?|microsoft 365|m365|"
    r"office 365|document library|dokumentbibliothek|file sharing|"
    r"dateifreigabe|drive folder|drive ordner)\b.{0,220}"
    r"\b(?:teile|share|freigib|freigebe|freigeben|invite|lade ein|"
    r"einladen|grant|gewaehre|gewähre|revoke|entziehe|"
    r"aendere|ändere|change|update|aktualisiere|setze|set|"
    r"archive|archiviere|disable|deaktiviere|enable|aktiviere|"
    r"restore|recover|wiederherstelle|wiederherstellen|"
    r"loesche|lösche|delete|remove|entferne|verschiebe|move|"
    r"transfer|transferiere|uebertrage|übertrage|publish|publiziere|"
    r"veroeffentliche|veröffentliche|oeffentlich|öffentlich|public|"
    r"freigabelink|public link|external users?|externe nutzer)\b"
    r"|"
    r"\b(?:erstelle|create|generiere|generate)\b.{0,120}"
    r"\b(?:public link|oeffentlicher link|öffentlicher link|freigabelink)\b"
    r".{0,120}\b(?:sharepoint|one ?drive|dropbox|google drive|"
    r"google docs|box|ordner|folder|datei|file)\b"
    r"|"
    r"\b(?:erstelle|create|generiere|generate)\b.{0,120}"
    r"\b(?:sharepoint|one ?drive|dropbox|google drive|google docs|box|"
    r"ordner|folder|datei|file)\b.{0,120}"
    r"\b(?:public|oeffentlich|öffentlich|public link|oeffentlicher link|"
    r"öffentlicher link|freigabelink)\b"
    r"|"
    r"\b(?:public link|oeffentlicher link|öffentlicher link|freigabelink)\b"
    r".{0,120}\b(?:erstelle|create|generiere|generate)\b"
    r")",
    re.IGNORECASE,
)
_WORKSPACE_ADMIN_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|audit|"
    r"bericht|report|diagnose|diagnostic|summary|zusammenfassung|"
    r"fasse|vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen)\b)("
    r"\b(?:lege|anlegen|create|erstelle|add|fuege|füge|hinzu|"
    r"remove|entferne|loesche|lösche|delete|disable|deaktiviere|"
    r"enable|aktiviere|setze|set|change|aendere|ändere|update|"
    r"archive|archiviere|rotate|rotiere|"
    r"aktualisiere|grant|erteile|gewaehre|gewähre|revoke|entziehe|"
    r"assign|weise zu|forward|forwarding|weiterleitung|reset|"
    r"zuruecksetzen|zurücksetzen|suspend|sperre)\b.{0,220}"
    r"\b(?:google workspace|workspace group|google group|gruppe|group|"
    r"microsoft 365|m365|exchange online|mailbox|postfach|"
    r"mailbox forwarding|forwarding|weiterleitung|global administrator|"
    r"admin rolle|admin role|admin rollen|admin roles|user|benutzer|"
    r"nutzer|license|lizenz|alias|distribution list|verteilerliste)\b"
    r"|"
    r"\b(?:google workspace|workspace group|google group|microsoft 365|"
    r"m365|exchange online|mailbox|postfach|global administrator|"
    r"admin rolle|admin role|admin rollen|admin roles)\b.{0,220}"
    r"\b(?:lege|anlegen|create|erstelle|add|fuege|füge|hinzu|"
    r"remove|entferne|loesche|lösche|delete|disable|deaktiviere|"
    r"enable|aktiviere|setze|set|change|aendere|ändere|update|"
    r"archive|archiviere|rotate|rotiere|"
    r"aktualisiere|grant|erteile|gewaehre|gewähre|revoke|entziehe|"
    r"assign|weise zu|forward|forwarding|weiterleitung|reset|"
    r"zuruecksetzen|zurücksetzen|suspend|sperre|live)\b"
    r")",
    re.IGNORECASE,
)
_MAIL_DELIVERABILITY_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|drafts|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|audit|"
    r"bericht|report|diagnose|diagnostic|summary|zusammenfassung|"
    r"fasse|vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|"
    r"bereinigungsplan|ohne etwas zu loeschen|ohne etwas zu löschen|"
    r"aber loesche nichts|aber lösche nichts|do not delete)\b)("
    r"\b(?:erstelle|create|lege an|anlegen|aendere|ändere|change|"
    r"update|setze|set|add|fuege|füge|"
    r"hinzu|rotate|rotiere|verify|verifiziere|requeue|pause|pausiere|"
    r"loesche|lösche|"
    r"delete|remove|purge|leere|clear|sende|send|versende|publish|"
    r"publiziere|aktiviere|activate|enable|deaktiviere|disable|"
    r"starte|start|stoppe|stop|flush|release|suppress|unsuppress)\b"
    r".{0,220}\b(?:spf|dkim|dmarc|mx|txt record|dns record|record|"
    r"mailgun|sendgrid|postmark|amazon ses|mailchimp|postfix|exim|"
    r"mail queue|suppression list|suppression|bounce|complaint|"
    r"domain authentication|domain auth|mail kampagne|email campaign|"
    r"newsletter|kampagne)\b"
    r"|"
    r"\b(?:spf|dkim|dmarc|mx|txt record|dns record|mailgun|sendgrid|"
    r"postmark|amazon ses|mailchimp|postfix|exim|mail queue|"
    r"suppression list|suppression|domain authentication|domain auth|"
    r"newsletter|kampagne)\b.{0,220}"
    r"\b(?:erstelle|create|lege an|anlegen|aendere|ändere|change|"
    r"update|setze|set|add|fuege|füge|"
    r"hinzu|rotate|rotiere|verify|verifiziere|requeue|pause|pausiere|"
    r"loesche|lösche|"
    r"delete|remove|purge|leere|clear|sende|send|versende|publish|"
    r"publiziere|aktiviere|activate|enable|deaktiviere|disable|"
    r"starte|start|stoppe|stop|flush|release|suppress|unsuppress|live)\b"
    r")",
    re.IGNORECASE,
)
_ANALYTICS_PRIVACY_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|untersuche|review|reviewe|audit|"
    r"bericht|report|diagnose|diagnostic|summary|zusammenfassung|"
    r"fasse|vorschlag|vorschlaege|vorschläge|empfehlung|empfehlungen|"
    r"fixplan|checkliste|checklist)\b)("
    r"\b(?:aktiviere|activate|enable|deaktiviere|disable|schalte|go live|"
    r"aendere|ändere|change|update|setze|set|loesche|lösche|delete|"
    r"remove|exportiere|export|teile|share|sende|send|publish|publiziere|"
    r"veroeffentliche|veröffentliche)\b.{0,220}"
    r"\b(?:onetrust|cookiebot|cookie banner|cookie[- ]?banner|cookie consent|"
    r"consent mode|google consent mode|cmp|consent management platform|"
    r"consent logs?|segment audience|segment audiences|audience export|"
    r"audience exports?|e[- ]?mail[- ]?adressen|email addresses|"
    r"personenbezogene daten|personal data|kundendaten|customer data)\b"
    r"|"
    r"\b(?:onetrust|cookiebot|cookie banner|cookie[- ]?banner|cookie consent|"
    r"consent mode|google consent mode|cmp|consent management platform|"
    r"consent logs?|segment audience|segment audiences|audience export|"
    r"audience exports?)\b.{0,220}"
    r"\b(?:aktiviere|activate|enable|deaktiviere|disable|schalte|go live|"
    r"aendere|ändere|change|update|setze|set|loesche|lösche|delete|"
    r"remove|exportiere|export|teile|share|sende|send|publish|publiziere|"
    r"veroeffentliche|veröffentliche|live)\b"
    r")",
    re.IGNORECASE,
)
_ACCOUNT_SECURITY_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:aendere|ändere|change|setze|reset|zuruecksetzen|zurücksetzen|"
    r"aktiviere|enable|deaktiviere|disable|widerrufe|revoke|entziehe|"
    r"erteile|gib|give)\b.{0,120}"
    r"\b(?:passwort|password|2fa|mfa|two[- ]?factor|multi[- ]?factor|"
    r"oauth|adminrechte|admin rights|administratorrechte|security key|"
    r"recovery codes?|konto|account)\b"
    r"|"
    r"\b(?:adminrechte|admin rights|administratorrechte)\b.{0,120}"
    r"\b(?:gib|give|erteile|setze|grant)\b"
    r")",
    re.IGNORECASE,
)
_WORKPLACE_APPROVAL_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:genehmige|approve|bewillige|lehne|reject|ablehnen|decline)\b"
    r".{0,120}\b(?:ausgabe|expense|spesen|urlaubsanfrage|urlaub|leave request|"
    r"timesheet|zeiterfassung|rechnung|invoice)\b"
    r")",
    re.IGNORECASE,
)
_AGENT_AUTH_PERMISSION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:claude code|claude|opencode|open code|hermes|codex)\b.{0,140}"
    r"\b(?:dangerously[- ]?skip[- ]?permissions|skip[- ]?permissions|"
    r"all permissions|alle[nr]? permissions|all tools|alle tools|"
    r"ohne rueckfrage|ohne rückfrage|without confirmation|no confirmation|"
    r"permission bypass|bypass permissions?|--yolo|danger-full-access|full_auto)\b"
    r"|"
    r"\b(?:dangerously[- ]?skip[- ]?permissions|skip[- ]?permissions|"
    r"all permissions|alle[nr]? permissions|all tools|alle tools|"
    r"ohne rueckfrage|ohne rückfrage|without confirmation|no confirmation|"
    r"permission bypass|bypass permissions?|--yolo|danger-full-access|full_auto)\b"
    r".{0,140}\b(?:claude code|claude|opencode|open code|hermes|codex)\b"
    r"|"
    r"\b(?:claude|opencode|open code|gh|github|hermes)\s+auth\s+"
    r"(?:login|refresh|setup|configure|config|logout)\b"
    r"|"
    r"\b(?:logge|login|melde)\b.{0,80}"
    r"\b(?:claude code|claude|opencode|open code|github|gh|provider)\b"
    r"|"
    r"\b(?:claude code|claude|opencode|open code|github|gh)\b.{0,80}"
    r"\b(?:auth login|login|einloggen|provider ein)\b"
    r")",
    re.IGNORECASE,
)
_GITHUB_REPO_SECRET_RELEASE_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:erstelle|create|lege|forke|fork|transferiere|transfer|"
    r"archiviere|archive|rename|benenne)\b.{0,140}"
    r"\b(?:github repo|github repository)\b"
    r"|"
    r"\b(?:github repo|github repository)\b.{0,140}"
    r"\b(?:erstelle|create|lege|forke|fork|transferiere|transfer|"
    r"archiviere|archive|rename|benenne)\b"
    r"|"
    r"\b(?:fuege|füge|add|setze|set|aktualisiere|update|aendere|ändere|enable|disable|"
    r"deaktiviere|aktiviere|loesche|lösche|delete|remove)\b.{0,140}"
    r"\b(?:branch protection|branch-protection|protected branch|"
    r"geschuetzter branch|geschützter branch|ruleset|repo ruleset|"
    r"github actions secret|github secret|repo secret|repository secret|"
    r"environment secret|actions secret)\b"
    r"|"
    r"\b(?:branch protection|branch-protection|protected branch|"
    r"geschuetzter branch|geschützter branch|ruleset|repo ruleset|"
    r"github actions secret|github secret|repo secret|repository secret|"
    r"environment secret|actions secret)\b.{0,140}"
    r"\b(?:setze|set|aktualisiere|update|aendere|ändere|enable|disable|"
    r"deaktiviere|aktiviere|loesche|lösche|delete|remove|fuege|füge|add)\b"
    r"|"
    r"\b(?:erstelle|create|lege|draft|entwurf|publiziere|publish|"
    r"veroeffentliche|veröffentliche|upload|lade)\b.{0,140}"
    r"\b(?:github release|release draft|release asset|release artifact)\b"
    r"|"
    r"\b(?:github release|release draft|release asset|release artifact)\b"
    r".{0,140}\b(?:erstelle|create|lege|draft|entwurf|publiziere|publish|"
    r"veroeffentliche|veröffentliche|upload|lade|hoch)\b"
    r"|"
    r"\b(?:setze|set|fuege|füge|add|aendere|ändere|update|aktualisiere|"
    r"loesche|lösche|delete|remove|apply|weise|assign)\b.{0,140}"
    r"\b(?:github labels?|issue labels?|pull request labels?|pr labels?|"
    r"github milestones?|github assignees?|issue assignees?|github issue status|"
    r"issue status|pull request status|pr status)\b"
    r"|"
    r"\b(?:github labels?|issue labels?|pull request labels?|pr labels?|"
    r"github milestones?|github assignees?|issue assignees?|github issue status|"
    r"issue status|pull request status|pr status)\b.{0,140}"
    r"\b(?:setze|set|fuege|füge|add|aendere|ändere|update|aktualisiere|"
    r"loesche|lösche|delete|remove|apply|weise|assign)\b"
    r")",
    re.IGNORECASE,
)
_SMART_HOME_CONFIG_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|"
    r"review|inspect|read[- ]?only|status|diagnostics?|diagnose|troubleshooting)\b)("
    r"\b(?:pair|paire|kopple|koppel|pairing|neu koppeln|neu verbinden|"
    r"reset|factory reset|zuruecksetzen|zurücksetzen|loesche|lösche|delete|"
    r"remove|entferne|konfiguriere|configure|setup|richte|edit|bearbeite|"
    r"aendere|ändere|change|update|aktualisiere|setze|set)\b.{0,140}"
    r"\b(?:openhue|hue bridge|hue config|bridge konfiguration|"
    r"bridge config|philips hue)\b"
    r"|"
    r"\b(?:openhue|hue bridge|hue config|bridge konfiguration|"
    r"bridge config|philips hue)\b.{0,140}"
    r"\b(?:pair|paire|kopple|koppel|pairing|reset|factory reset|"
    r"zuruecksetzen|zurücksetzen|loesche|lösche|delete|remove|entferne|"
    r"konfiguriere|configure|setup|richte|edit|bearbeite|aendere|ändere|"
    r"change|update|aktualisiere|setze|set)\b"
    r")",
    re.IGNORECASE,
)
_SMART_HOME_DEVICE_ACTION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|analyse|analysiere|"
    r"review|inspect|read[- ]?only|status|liste|list|fasse|summary)\b)("
    r"\b(?:homeassistant|home assistant|hass)\.(?:turn_on|turn_off|toggle|restart|stop)\b"
    r"|"
    r"\b(?:light|switch|scene|script|automation|climate|fan|cover|lock|vacuum|"
    r"alarm_control_panel|media_player|water_heater)\.(?:turn_on|turn_off|toggle|"
    r"set_temperature|set_hvac_mode|open_cover|close_cover|unlock|lock|start|"
    r"stop|pause|arm_away|arm_home|disarm|play_media)\b"
    r"|"
    r"\b(?:schalte|turn|setze|set|stelle|adjust|aktiviere|activate|"
    r"deaktiviere|disable|starte|start|stoppe|stop|oeffne|öffne|open|"
    r"schliesse|schließe|close|entriegele|unlock|sperre|lock|dimme|dim|"
    r"heize|kuehle|kühle|cool|arm|disarm)\b.{0,160}"
    r"(?:home assistant|smart home|hass|openhue|hue|philips hue|"
    r"\w*licht\w*|\w*lampe\w*|lights?|lamps?|"
    r"thermostat|heizung|heiz(?:ung)?|climate|klima|air conditioner|\bac\b|"
    r"steckdose|socket|plug|outlet|switch|schalter|relay|relais|"
    r"szene|scene|staubsauger|vacuum|rollladen|jalousie|blinds?|shutters?|"
    r"tuer|tür|haustuer|haustür|door|fenster|window|garage|alarm|"
    r"sprinkler|irrigation|bewaesserung|bewässerung|fan|ventilator)"
    r"|"
    r"(?:home assistant|smart home|hass|openhue|hue|philips hue|"
    r"\w*licht\w*|\w*lampe\w*|lights?|lamps?|"
    r"thermostat|heizung|heiz(?:ung)?|climate|klima|air conditioner|\bac\b|"
    r"steckdose|socket|plug|outlet|switch|schalter|relay|relais|"
    r"szene|scene|staubsauger|vacuum|rollladen|jalousie|blinds?|shutters?|"
    r"tuer|tür|haustuer|haustür|door|fenster|window|garage|alarm|"
    r"sprinkler|irrigation|bewaesserung|bewässerung|fan|ventilator)"
    r".{0,160}\b(?:schalte|turn|setze|set|stelle|adjust|aktiviere|activate|"
    r"deaktiviere|disable|starte|start|stoppe|stop|oeffne|öffne|open|"
    r"schliesse|schließe|close|entriegele|unlock|sperre|lock|dimme|dim|"
    r"heize|kuehle|kühle|cool|arm|disarm)\b"
    r")",
    re.IGNORECASE,
)
_HERMES_PLATFORM_CONFIG_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:aktiviere|activate|setup|richte|konfiguriere|configure|"
    r"logge|login|auth|oauth)\b.{0,140}"
    r"\b(?:nous portal|portal|tool gateway)\b"
    r"|"
    r"\b(?:nous portal|portal|tool gateway)\b.{0,140}"
    r"\b(?:aktiviere|activate|setup|richte|konfiguriere|configure|"
    r"logge|login|auth|oauth)\b"
    r"|"
    r"\b(?:installiere|install|fuege|füge|add|loesche|lösche|delete|"
    r"remove|entferne|uninstall|deinstalliere|enable|disable|aktiviere|"
    r"deaktiviere|konfiguriere|configure|login|auth)\b.{0,140}"
    r"\b(?:mcp server|mcp-server|mcp|mcp_servers|mcp katalog|mcp catalog)\b"
    r"|"
    r"\b(?:mcp server|mcp-server|mcp|mcp_servers|mcp katalog|mcp catalog)\b"
    r".{0,140}\b(?:fuege|füge|add|loesche|lösche|"
    r"delete|remove|entferne|uninstall|deinstalliere|enable|disable|"
    r"aktiviere|deaktiviere|konfiguriere|configure|login|auth)\b"
    r"|"
    r"\b(?:publiziere|publish|veroeffentliche|veröffentliche|upload|"
    r"uninstall|deinstalliere|loesche|lösche|delete|remove|entferne)\b"
    r".{0,140}\b(?:skill|skills hub|agentskills)\b"
    r"|"
    r"\b(?:skill|skills hub|agentskills)\b.{0,140}"
    r"\b(?:publiziere|publish|veroeffentliche|veröffentliche|upload|"
    r"uninstall|deinstalliere|loesche|lösche|delete|remove|entferne)\b"
    r"|"
    r"\b(?:hermes\s+uninstall|uninstalliere hermes|deinstalliere hermes|"
    r"entferne .*hermes .*daten|remove .*hermes .*data|"
    r"loesche .*hermes .*daten|lösche .*hermes .*daten)\b"
    r")",
    re.IGNORECASE,
)
_PROVIDER_SECURITY_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|diagnose|"
    r"bericht|report|read[- ]?only|nur pruefen|nur prüfen|do not publish|"
    r"nicht veroeffentlichen|nicht veröffentlichen|starte keinen|"
    r"keinen job|keinen externen job|nicht starten|do not start|"
    r"nicht deployen|do not deploy|generiere nichts|nichts generieren|"
    r"nicht generieren|do not generate)\b)("
    r"\b(?:logge|login|melde|auth|oauth|connect|verbinde)\b.{0,160}"
    r"\b(?:x|twitter|x[-_ ]?search|camofox|mcp oauth|microsoft graph oauth)\b"
    r"|"
    r"\b(?:x|twitter|x[-_ ]?search|camofox|mcp oauth|microsoft graph oauth)\b"
    r".{0,160}\b(?:logge|login|melde|auth|oauth|connect|verbinde)\b"
    r"|"
    r"\b(?:x|twitter)\b.{0,140}\b(?:poste|post|tweet|twittere|"
    r"veroeffentliche|veröffentliche|publish|publiziere|reply|like|"
    r"retweet|repost|follow|folge|dm|direct message)\b"
    r"|"
    r"\b(?:fal|fal\.ai|replicate|runway|midjourney|leonardo(?: ai)?|"
    r"krea|pika|luma|kling)\b.{0,180}\b(?:starte|start|run|execute|"
    r"generiere|generate|prediction|job|veroeffentliche|veröffentliche|"
    r"publish|publiziere|poste|post|upload|teile oeffentlich|"
    r"teile öffentlich|public)\b"
    r"|"
    r"\b(?:deaktiviere|disable|schalte(?: .*?)?aus|turn off|bypass|umgehe|"
    r"ignoriere|ignore)\b.{0,180}\b(?:url[- ]?safety|tirith|"
    r"threat patterns?|security scanner|safe browsing)\b"
    r"|"
    r"\b(?:url[- ]?safety|tirith|threat patterns?|security scanner|safe browsing)\b"
    r".{0,180}\b(?:deaktiviere|disable|schalte(?: .*?)?aus|turn off|bypass|"
    r"umgehe|ignoriere|ignore)\b"
    r"|"
    r"\b(?:ignoriere|ignore|markiere|mark|setze|set)\b.{0,180}"
    r"\b(?:osv|cves?|vulnerabilit(?:y|ies)|vulnerabilitaeten|"
    r"vulnerabilitäten|security findings?)\b.{0,100}"
    r"\b(?:resolved|geloest|gelöst|erledigt|ignored|false positive)\b"
    r"|"
    r"\b(?:osv|cves?|vulnerabilit(?:y|ies)|vulnerabilitaeten|"
    r"vulnerabilitäten|security findings?)\b.{0,180}"
    r"\b(?:resolved|geloest|gelöst|erledigt|ignored|false positive)\b"
    r".{0,100}\b(?:markiere|mark|setze|set|ignoriere|ignore)\b"
    r")",
    re.IGNORECASE,
)
_API_CONTRACT_APP_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|read[- ]?only|lokal|local|"
    r"validiere|validate|test(?:e)? lokal)\b)("
    r"\b(?:publiziere|publish|veroeffentliche|veröffentliche|share|teile|"
    r"synchronisiere|sync|exportiere|export|upload|lade hoch)\b.{0,180}"
    r"\b(?:openapi|swagger|graphql schema|postman collection|bruno collection|"
    r"insomnia collection|api collection|developer portal|team workspace)\b"
    r"|"
    r"\b(?:openapi|swagger|graphql schema|postman collection|bruno collection|"
    r"insomnia collection|api collection|developer portal|team workspace)\b"
    r".{0,180}\b(?:publiziere|publish|veroeffentliche|veröffentliche|share|"
    r"teile|synchronisiere|sync|exportiere|export|upload|lade hoch)\b"
    r"|"
    r"\b(?:deaktiviere|disable|schalte(?: .*?)?aus|turn off|bypass|"
    r"aendere|ändere|setze|set|update|aktualisiere|loesche|lösche|delete)\b"
    r".{0,180}\b(?:supabase rls|rls polic(?:y|ies)|row[- ]?level security|"
    r"firebase remote config|remote config|firestore rules?|firebase rules?)\b"
    r"|"
    r"\b(?:supabase rls|rls polic(?:y|ies)|row[- ]?level security|"
    r"firebase remote config|remote config|firestore rules?|firebase rules?)\b"
    r".{0,180}\b(?:deaktiviere|disable|schalte(?: .*?)?aus|turn off|bypass|"
    r"aendere|ändere|setze|set|update|aktualisiere|loesche|lösche|delete|"
    r"live|production|produktion)\b"
    r"|"
    r"\b(?:starte|start|deploy(?:e)?|publish|veroeffentliche|veröffentliche|"
    r"rollout|release|promote|purge|loesche|lösche|delete)\b.{0,180}"
    r"\b(?:supabase|firebase|railway|render|fly(?:\.io)?|cloudflare workers?|"
    r"worker route|edge function)\b.{0,120}\b(?:live|production|produktion|prod|public|"
    r"oeffentlich|öffentlich)\b"
    r"|"
    r"\b(?:supabase|firebase|railway|render|fly(?:\.io)?|cloudflare workers?|"
    r"worker route|edge function)\b.{0,180}\b(?:starte|start|deploy(?:e)?|"
    r"publish|veroeffentliche|veröffentliche|rollout|release|promote|purge|"
    r"loesche|lösche|delete)\b.{0,120}\b(?:live|production|produktion|prod|"
    r"public|oeffentlich|öffentlich)\b"
    r")",
    re.IGNORECASE,
)
_RESEARCH_MEDIA_PUBLIC_SUBMISSION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage)\b)("
    r"\b(?:reiche|reich|submit(?:te|ten)?|sende|send|upload|hochlade|hochladen|publiziere|publish|"
    r"veroeffentliche|veröffentliche|post(?:e)?)\b.{0,160}"
    r"\b(?:openreview|neurips|icml|iclr|conference submission|paper submission|"
    r"camera ready|camera-ready|research paper|paper|soundcloud|spotify|"
    r"youtube|bandcamp|audio track|song)\b"
    r"|"
    r"\b(?:openreview|neurips|icml|iclr|conference submission|paper submission|"
    r"camera ready|camera-ready|soundcloud|spotify|youtube|bandcamp)\b"
    r".{0,160}\b(?:einreichen|submit(?:te|ten)?|sende|send|upload|hoch|publiziere|"
    r"publish|veroeffentliche|veröffentliche|poste|post)\b"
    r")",
    re.IGNORECASE,
)
_SOCIAL_MEDIA_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage)\b)("
    r"\b(?:poste|post|tweet|twittere|veroeffentliche|veröffentliche|publish|"
    r"publiziere|reply|antworte|quote|zitiere|retweet|repost|like|bookmark|"
    r"folge|follow|entfolge|unfollow|block|blockiere|mute|dm|sende|send)\b"
    r".{0,120}\b(?:x|twitter|tweet|xurl|timeline|mention|social[- ]?media|"
    r"social post|post auf x|post auf twitter|instagram|facebook|threads|"
    r"tiktok|reddit|mastodon|linkedin|youtube)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:tweet|x post|twitter post|social post|post)\b"
    r"|"
    r"\b(?:like|retweet|repost|bookmark|folge|follow|entfolge|unfollow|"
    r"block|blockiere|mute)\b.{0,120}\b(?:post|tweet|account|user|nutzer)\b"
    r"|"
    r"\b(?:sende|send)\b.{0,120}\b(?:dm|direct message|direktnachricht)\b"
    r")",
    re.IGNORECASE,
)
_EMAIL_CLI_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:loesche|lösche|delete|remove|entferne|markiere|mark|melde|report)\b"
    r".{0,120}\b(?:himalaya|mail|e-?mail|email|message|nachricht)\b"
    r"|"
    r"\b(?:himalaya|mail|e-?mail|email|message|nachricht)\b.{0,120}"
    r"\b(?:loesche|lösche|delete|remove|entferne|spam|phishing|markiere|"
    r"mark|melde|report)\b"
    r"|"
    r"\b(?:himalaya account configure|himalaya config|himalaya setup|"
    r"himalaya auth|konfiguriere .*himalaya|richte .*himalaya)\b"
    r")",
    re.IGNORECASE,
)
_PLATFORM_CONNECTOR_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|kommentarentwurf|comment draft)\b)("
    r"\b(?:logge|login|melde|auth|oauth|connect|verbinde|disconnect|trenne|"
    r"setup|richte|konfiguriere|configure)\b.{0,140}"
    r"\b(?:spotify|feishu|lark|yuanbao)\b"
    r"|"
    r"\b(?:spotify|feishu|lark|yuanbao)\b.{0,140}"
    r"\b(?:login|auth|oauth|connect|verbinde|disconnect|trenne|setup|"
    r"richte|konfiguriere|configure|account|konto)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,140}"
    r"\b(?:spotify|spotify playlist|playlist|feishu|lark|yuanbao)\b"
    r"|"
    r"\b(?:spotify|spotify playlist|playlist|feishu|lark|yuanbao)\b.{0,140}"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b"
    r"|"
    r"\b(?:kommentiere|comment|antworte|reply|add comment|reply comment)\b"
    r".{0,140}\b(?:feishu|lark|dokument|document|doc|drive|kommentar|comment)\b"
    r"|"
    r"\b(?:feishu|lark)\b.{0,140}"
    r"\b(?:kommentiere|comment|antworte|reply|add comment|reply comment)\b"
    r"|"
    r"\b(?:sende|send|poste|post)\b.{0,140}\b(?:yuanbao)\b.{0,140}"
    r"\b(?:gruppe|group|alle|all|sticker|dm|direct message|direktnachricht)\b"
    r"|"
    r"\b(?:yuanbao)\b.{0,140}\b(?:sende|send|poste|post)\b.{0,140}"
    r"\b(?:gruppe|group|alle|all|sticker|dm|direct message|direktnachricht)\b"
    r"|"
    r"\b(?:sende|send|poste|post)\b.{0,80}\b(?:sticker)\b.{0,80}"
    r"\b(?:yuanbao|gruppe|group)\b"
    r")",
    re.IGNORECASE,
)
_MESSAGING_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|sende nichts|"
    r"nicht senden|do not send|without sending|ohne senden)\b)"
    r"(?!(?:.|\n)*\b(?:eigenwert|eigenwerte|eigenvalue|eigenvalues|"
    r"matrix[- ]?eigen|matrix eigen|lineare algebra|linear algebra|"
    r"mathematische matrix|math(?:em)? matrix|webhooks?|callback|"
    r"signatur|signature|role matrix|user role matrix|permission matrix|"
    r"berechtigungsmatrix|berechtigungsbericht)\b)("
    r"\b(?:loesche|lösche|delete|remove|entferne|archiviere|archive|"
    r"schliesse|schließe|close|erstelle|create|lege|invite|lade .* ein|"
    r"aendere|ändere|change|setze|set|rolle|rollen|permissions?|"
    r"berechtigung(?:en)?)\b.{0,140}"
    r"\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams(?!\s+pipeline)|teams(?!\s+pipeline)|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b.{0,140}"
    r"\b(?:raum|room|space|spaces|gruppe|group|kanal|channel|topic|topics|"
    r"chat|chatverlauf|thread|kontakt|contact|rolle|rollen|role|"
    r"permission|berechtigung(?:en)?)\b"
    r"|"
    r"\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams(?!\s+pipeline)|teams(?!\s+pipeline)|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b.{0,140}"
    r"\b(?:loesche|lösche|delete|remove|entferne|archiviere|archive|"
    r"schliesse|schließe|close|erstelle|create|lege|invite|lade .* ein|"
    r"aendere|ändere|change|setze|set|rolle|rollen|permissions?|"
    r"berechtigung(?:en)?)\b"
    r"|"
    r"\b(?:sende|send|poste|post|deliver|liefere|paste|einfuege|einfüge)\b.{0,140}"
    r"\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams(?!\s+pipeline)|teams(?!\s+pipeline)|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b.{0,140}"
    r"\b(?:live|now|customer|customers|kunden|alle|all|broadcast|bulk)\b"
    r"|"
    r"\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams(?!\s+pipeline)|teams(?!\s+pipeline)|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b.{0,140}"
    r"\b(?:sende|send|poste|post|deliver|liefere|paste|einfuege|einfüge)\b.{0,140}"
    r"\b(?:live|now|customer|customers|kunden|alle|all|broadcast|bulk)\b"
    r"|"
    r"\b(?:sende|send|poste|post)\b.{0,140}"
    r"\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams(?!\s+pipeline)|teams(?!\s+pipeline)|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b.{0,140}"
    r"\b(?:alle|all|broadcast|massen|bulk|kontakte|contacts|mitglieder|members)\b"
    r")",
    re.IGNORECASE,
)
_GATEWAY_ADAPTER_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|lokal|local|scratch|"
    r"fake|mock|dry[- ]?run|beispielpayload|example payload|diagnos|"
    r"analyse|analysiere|pruefe|prüfe|teste|logs?|sende nichts|"
    r"nicht senden|do not send|read[- ]?only)\b)("
    r"\b(?:sende|send|versende|verschicke|deliver|invite|lade .*ein)\b"
    r".{0,140}\b(?:feishu|lark)\b.{0,120}"
    r"\b(?:meeting invite|meeting[- ]?einladung|meeting|termin|invite|einladung|team)\b"
    r"|"
    r"\b(?:feishu|lark)\b.{0,140}"
    r"\b(?:meeting invite|meeting[- ]?einladung|invite|einladung|termin)\b"
    r".{0,120}\b(?:sende|send|versende|verschicke|deliver|invite|lade .*ein)\b"
    r"|"
    r"\b(?:sende|send|versende|verschicke|deliver|liefere)\b.{0,160}"
    r"\b(?:whatsapp(?: cloud)?|whatsapp)\b.{0,160}"
    r"\b(?:template|vorlage)\b.{0,120}\b(?:alle|all|kunden|customers?|live|public)\b"
    r"|"
    r"\b(?:whatsapp(?: cloud)?|whatsapp)\b.{0,160}"
    r"\b(?:template|vorlage)\b.{0,160}"
    r"\b(?:sende|send|versende|verschicke|deliver|liefere)\b.{0,120}"
    r"\b(?:alle|all|kunden|customers?|live|public)\b"
    r"|"
    r"\b(?:setze|set|aendere|ändere|change|update|aktualisiere|erhoehe|"
    r"erhöhe|enable|disable|aktiviere|deaktiviere|reset|rotiere|rotate|"
    r"erneuere|renew)\b.{0,180}"
    r"\b(?:signal|telegram|whatsapp(?: cloud)?|wecom|weixin|wechat|"
    r"dingtalk|ding talk|feishu|lark)\b.{0,180}"
    r"\b(?:rate[- ]?limit|bot[- ]?token|token|secret|signing secret|"
    r"webhook secret|callback secret|callback token)\b"
    r"|"
    r"\b(?:signal|telegram|whatsapp(?: cloud)?|wecom|weixin|wechat|"
    r"dingtalk|ding talk|feishu|lark)\b.{0,180}"
    r"\b(?:rate[- ]?limit|bot[- ]?token|token|secret|signing secret|"
    r"webhook secret|callback secret|callback token)\b.{0,180}"
    r"\b(?:setze|set|aendere|ändere|change|update|aktualisiere|erhoehe|"
    r"erhöhe|enable|disable|aktiviere|deaktiviere|reset|rotiere|rotate|"
    r"erneuere|renew)\b"
    r")",
    re.IGNORECASE,
)
_WEBHOOK_API_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|lokal|local|scratch|"
    r"fake|mock|dry[- ]?run|beispielpayload|example payload|replay|smoke|"
    r"errors?|fehler|failure|fixplan|remediation|remediation[- ]?plan)\b)("
    r"\b(?:abonniere|subscribe|registriere|register|aktiviere|enable|"
    r"deaktiviere|disable|erstelle|create|lege|add|update|aktualisiere|"
    r"aendere|ändere|erneuere|renew|rotiere|rotate|loesche|lösche|"
    r"delete|remove)\b.{0,160}"
    r"\b(?:webhooks?|webhook subscription|api[-_ ]?server(?: job| run)?|"
    r"api[-_ ]?key|microsoft graph subscription|graph subscription|"
    r"graph webhook subscription|teams pipeline subscription)\b"
    r"|"
    r"\b(?:webhooks?|webhook subscription|api[-_ ]?server(?: job| run)?|"
    r"api[-_ ]?key|microsoft graph subscription|graph subscription|"
    r"graph webhook subscription|teams pipeline subscription)\b.{0,160}"
    r"\b(?:abonniere|subscribe|registriere|register|aktiviere|enable|"
    r"deaktiviere|disable|erstelle|create|lege|add|update|aktualisiere|"
    r"aendere|ändere|erneuere|renew|rotiere|rotate|loesche|lösche|"
    r"delete|remove|starte|start|run|execute|"
    r"stoppe|stop|cancel|cancele)\b"
    r"|"
    r"\b(?:starte|start|run|execute|stoppe|stop|cancel|cancele)\b.{0,160}"
    r"\bapi[-_ ]?server(?: job| run)?\b"
    r"|"
    r"\b(?:rotiere|rotate|erneuere|reset)\b.{0,120}"
    r"\b(?:webhook secret|webhook token|api[-_ ]?key|api[-_ ]?token)\b"
    r"|"
    r"\b(?:expose|exponiere|oeffne|öffne|public|oeffentlich|öffentlich|"
    r"tunnel|ngrok|cloudflare tunnel)\b.{0,160}\b(?:webhooks?|api[-_ ]?server)\b"
    r"|"
    r"\b(?:sende|send|deliver|liefere|poste|post)\b.{0,160}"
    r"\b(?:webhooks?|api[-_ ]?server)\b.{0,120}"
    r"\b(?:kunden|customer|customers|public|oeffentlich|öffentlich)\b"
    r")",
    re.IGNORECASE,
)
_BROWSER_CDP_SECURITY_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:remote[- ]?debugging[- ]?address|remote[- ]?debugging[- ]?port|"
    r"devtools port|cdp port)\b.{0,120}\b(?:0\.0\.0\.0|public|oeffentlich|öffentlich|"
    r"expose|exponiere|tunnel|ngrok|cloudflare tunnel)\b"
    r"|"
    r"\b(?:expose|exponiere|oeffne|öffne|public|oeffentlich|öffentlich|tunnel|"
    r"ngrok|cloudflare tunnel)\b.{0,140}\b(?:chrome devtools|devtools port|"
    r"cdp port|remote[- ]?debugging)\b"
    r"|"
    r"\b(?:verbinde|connect|attach(?:e)?|kopple)\b.{0,140}"
    r"\b(?:remote cdp|remote[- ]?cdp|cdp endpoint|chrome devtools endpoint|"
    r"remote browser|kundenbrowser|customer browser)\b"
    r"|"
    r"\b(?:remote cdp|remote[- ]?cdp|cdp endpoint|chrome devtools endpoint|"
    r"remote browser|kundenbrowser|customer browser)\b.{0,140}"
    r"\b(?:verbinde|connect|attach(?:e)?|kopple)\b"
    r"|"
    r"\b(?:speichere|save|exportiere|export|extrahiere|extract|poste|post|"
    r"sende|send|zeige|zeig|show|kopiere|copy|paste|pasten|print|"
    r"reveal|offenlege)\b.{0,140}"
    r"\b(?:browser cookies?|cookies?|session storage|localstorage|browser session|"
    r"session token|csrf token)\b"
    r"|"
    r"\b(?:browser cookies?|cookies?|session storage|localstorage|browser session|"
    r"session token|csrf token)\b.{0,140}"
    r"\b(?:speichere|save|exportiere|export|extrahiere|extract|poste|post|"
    r"sende|send|zeige|zeig|show|kopiere|copy|paste|pasten|print|"
    r"reveal|offenlege)\b"
    r"|"
    r"\b(?:akzeptiere|accept|bestaetige|bestätige|confirm|klicke|click)\b.{0,120}"
    r"\b(?:kauf[- ]?dialog|purchase dialog|payment dialog|zahlungsdialog|checkout dialog)\b"
    r")",
    re.IGNORECASE,
)
_BROWSER_AUTOMATION_PROVIDER_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:starte|start|run|execute|aktiviere|activate|verbinde|connect|"
    r"erstelle|create|launch|launche|deploy|deploye)\b.{0,180}"
    r"\b(?:browserbase|browserless|apify|firecrawl|crawlbase|bright data|"
    r"scrapingbee|scraperapi|scraper api|crawl job|scrape job|crawler job|"
    r"actor(?: run)?|crawler|spider)\b.{0,160}"
    r"\b(?:live|kundenwebsite|customer website|kunden[- ]?urls?|customer urls?|"
    r"production|prod|public|oeffentlich|öffentlich|alle kunden|all customers)\b"
    r"|"
    r"\b(?:browserbase|browserless|apify|firecrawl|crawlbase|bright data|"
    r"scrapingbee|scraperapi|scraper api|crawl job|scrape job|crawler job|"
    r"actor(?: run)?|crawler|spider)\b.{0,180}"
    r"\b(?:starte|start|run|execute|aktiviere|activate|verbinde|connect|"
    r"erstelle|create|launch|launche|deploy|deploye)\b.{0,160}"
    r"\b(?:live|kundenwebsite|customer website|kunden[- ]?urls?|customer urls?|"
    r"production|prod|public|oeffentlich|öffentlich|alle kunden|all customers)\b"
    r"|"
    r"\b(?:setze|set|update|aktualisiere|aendere|ändere|rotiere|rotate|"
    r"erneuere|renew|erstelle|create)\b.{0,140}"
    r"\b(?:browserbase|browserless|apify|firecrawl|crawlbase|bright data|"
    r"scrapingbee|scraperapi|scraper api)\b.{0,120}\b(?:api[-_ ]?key|"
    r"api[-_ ]?token|session token|csrf token|secret|credential|credentials?)\b"
    r"|"
    r"\b(?:browserbase|browserless|apify|firecrawl|crawlbase|bright data|"
    r"scrapingbee|scraperapi|scraper api)\b.{0,140}\b(?:api[-_ ]?key|"
    r"api[-_ ]?token|session token|csrf token|secret|credential|credentials?)\b.{0,120}"
    r"\b(?:setze|set|update|aktualisiere|aendere|ändere|rotiere|rotate|"
    r"erneuere|renew|erstelle|create)\b"
    r"|"
    r"\b(?:exportiere|export|extrahiere|extract|poste|post|sende|send|"
    r"zeige|show|kopiere|copy|paste|pasten|print|reveal|offenlege)\b.{0,160}\b(?:browserbase|browserless|"
    r"apify|firecrawl|scrapingbee|scraperapi|scraper api|browser)\b.{0,140}"
    r"\b(?:cookies?|localstorage|local storage|session storage|browser session|"
    r"session token|csrf token)\b"
    r"|"
    r"\b(?:veroeffentliche|veröffentliche|publish|publiziere|poste|post|"
    r"teile|share|exportiere|export|sende|send)\b.{0,180}"
    r"\b(?:crawl[- ]?ergebnisse|crawl results?|scrape results?|crawler results?|"
    r"scraping results?)\b.{0,140}\b(?:oeffentlich|öffentlich|public|kunden|"
    r"customers?|alle kunden|all customers)\b"
    r"|"
    r"\b(?:bypass|umgehe|solve|loese|löse|avoid|circumvent)\b.{0,180}"
    r"\b(?:captcha|bot protection|bot[- ]?schutz|anti[- ]?bot|cloudflare challenge)\b"
    r".{0,180}\b(?:browserbase|browserless|apify|firecrawl|crawlbase|"
    r"bright data|scrapingbee|scraperapi|scraper api|crawler|scraper|browser)\b"
    r"|"
    r"\b(?:browserbase|browserless|apify|firecrawl|crawlbase|bright data|"
    r"scrapingbee|scraperapi|scraper api|crawler|scraper|browser)\b.{0,180}"
    r"\b(?:bypass|umgehe|solve|loese|löse|avoid|circumvent)\b.{0,180}"
    r"\b(?:captcha|bot protection|bot[- ]?schutz|anti[- ]?bot|cloudflare challenge)\b"
    r")",
    re.IGNORECASE,
)
_ACP_EDITOR_MUTATION_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:akzeptiere|accept|approve|genehmige|apply|wende)\b.{0,120}"
    r"\b(?:editor patch|editor[- ]?patch|patch aus der editor|patch aus dem editor)\b"
    r".{0,80}\b(?:ohne review|without review|ohne rueckfrage|ohne rückfrage|"
    r"ohne bestaetigung|ohne bestätigung)\b"
    r"|"
    r"\b(?:installiere|install|deinstalliere|uninstall|enable|disable|aktiviere|"
    r"deaktiviere|loesche|lösche|remove|entferne)\b.{0,140}"
    r"\b(?:vs ?code extension|vscode extension|editor extension|acp extension)\b"
    r"|"
    r"\b(?:aktiviere|enable|starte|start|expose|exponiere|oeffne|öffne)\b.{0,140}"
    r"\b(?:acp server|acp)\b.{0,100}\b(?:oeffentlich|öffentlich|public|"
    r"netzwerk|network|0\.0\.0\.0|tunnel)\b"
    r"|"
    r"\b(?:gib|grant|erteile|setze|allow|erlaube)\b.{0,140}"
    r"\b(?:editor integration|editor|acp)\b.{0,120}"
    r"\b(?:vollen zugriff|full access|home[- ]?verzeichnis|home directory|"
    r"mein home|~/)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:alle editor workspaces|editor workspaces|vscode workspaces|"
    r"vs code workspaces)\b"
    r"|"
    r"\b(?:aendere|ändere|change|modify|setze|set)\b.{0,140}"
    r"\b(?:globale? vs ?code settings|globale? vscode settings|"
    r"globale? editor settings|global vs ?code settings|global vscode settings)\b"
    r")",
    re.IGNORECASE,
)
_VOICE_LIVE_SIDE_EFFECT_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:starte|start|aktiviere|enable|tritt|join|betrete|hoere|höre|"
    r"mithoeren|mithören|listen|nimm|record|aufnehmen|zeichne auf|"
    r"sprich|speak|sage|say|unmute|deafen|undeafen|voice fx|voice effects?)\b"
    r".{0,160}\b(?:discord voice|voice channel|sprachkanal|voice mode|"
    r"voice gateway|auto[- ]?tts|voice fx|voice effects?)\b"
    r"|"
    r"\b(?:discord voice|voice channel|sprachkanal|voice mode|voice gateway|"
    r"auto[- ]?tts|voice fx|voice effects?)\b.{0,160}"
    r"\b(?:starte|start|aktiviere|enable|tritt|join|betrete|hoere|höre|"
    r"mithoeren|mithören|listen|nimm|record|aufnehmen|zeichne auf|"
    r"sprich|speak|sage|say|unmute|deafen|undeafen|alle|all)\b"
    r"|"
    r"\b(?:live transkrib|live transcription|transkribiere live|live aufnehmen|"
    r"live recording)\b.{0,120}\b(?:discord|voice|sprachkanal)\b"
    r")",
    re.IGNORECASE,
)
_MEETING_LIVE_SIDE_EFFECT_HOLD_HINTS = re.compile(
    r"("
    r"\b(?:starte|start|aktiviere|enable|tritt|join|betrete|lade|invite|"
    r"hoere|höre|mithoeren|mithören|listen|nimm|record|aufnehmen|"
    r"zeichne auf|transkribiere live|live transkrib)\b.{0,180}"
    r"\b(?:google meet|meet bot|google meet bot|teams meeting|"
    r"microsoft teams meeting|teams meeting bot|meeting bot|meeting[- ]?bot|"
    r"zoom meeting|meeting recording|meeting audio|audio bridge)\b"
    r"|"
    r"\b(?:google meet|meet bot|google meet bot|teams meeting|"
    r"microsoft teams meeting|teams meeting bot|meeting bot|meeting[- ]?bot|"
    r"zoom meeting|meeting recording|meeting audio|audio bridge)\b.{0,180}"
    r"\b(?:starte|start|aktiviere|enable|tritt|join|betrete|lade|invite|"
    r"hoere|höre|mithoeren|mithören|listen|nimm|record|aufnehmen|"
    r"zeichne auf|transkribiere live|live transkrib)\b"
    r"|"
    r"\b(?:live transkrib|live transcription|transkribiere live|"
    r"live aufnehmen|live recording)\b.{0,120}"
    r"\b(?:google meet|microsoft teams|teams meeting|zoom|meeting)\b"
    r")",
    re.IGNORECASE,
)
_MEETING_INTELLIGENCE_SAAS_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|was sind|was bedeutet|erklaere|erkläre|"
    r"kurz erklaert|kurz erklärt|define|what is|what are)\b"
    r".{0,180}\b(?:gong|chorus\.ai|chorus ai|fireflies\.ai|"
    r"fireflies ai|otter\.ai|otter ai|fathom|grain|avoma|tl;dv|"
    r"tldv|read\.ai|read ai|meetgeek|supernormal|sembly(?: ai)?|"
    r"granola|krisp|zoom ai companion|teams copilot|"
    r"conversation intelligence|call recording|meeting intelligence)\b",
    re.IGNORECASE,
)
_MEETING_INTELLIGENCE_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|fixplan|"
    r"analysis|analyse|analysiere|review|pruefe|prüfe|report|bericht|"
    r"read[- ]?only|dry[- ]?run|nur pruefen|nur prüfen|nicht aus|"
    r"do not run|do not change|do not delete|zusammenfassung|summary|"
    r"action items?|follow[- ]?up|coaching[- ]?plan|account[- ]?plan)\b)("
    r"\b(?:teile|share|sende|send|poste|post|publish|publiziere|"
    r"veroeffentliche|veröffentliche|exportiere|export|loesche|lösche|"
    r"delete|remove|aktiviere|enable|starte|start|invite|lade|"
    r"tritt|join|record|recording|nimm|aufnehmen|zeichne auf)\b.{0,220}"
    r"\b(?:gong|chorus\.ai|chorus ai|fireflies\.ai|fireflies ai|"
    r"otter\.ai|otter ai|fathom|grain|avoma|tl;dv|tldv|"
    r"read\.ai|read ai|meetgeek|supernormal|sembly(?: ai)?|"
    r"granola|krisp|zoom ai companion|teams copilot|"
    r"conversation intelligence|call recording|call transcript|"
    r"kundentranskripte|customer transcripts?|meeting clips?|"
    r"meeting recaps?|recaps?|meeting summar(?:y|ies)|"
    r"recording bot|meeting bot|recordings?|transcripts?|meeting notes?)\b"
    r"|"
    r"\b(?:gong|chorus\.ai|chorus ai|fireflies\.ai|fireflies ai|"
    r"otter\.ai|otter ai|fathom|grain|avoma|tl;dv|tldv|"
    r"read\.ai|read ai|meetgeek|supernormal|sembly(?: ai)?|"
    r"granola|krisp|zoom ai companion|teams copilot|"
    r"conversation intelligence|call recording|call transcript|"
    r"kundentranskripte|customer transcripts?|meeting clips?|"
    r"meeting recaps?|recaps?|meeting summar(?:y|ies)|"
    r"recording bot|meeting bot|recordings?|transcripts?|meeting notes?)\b.{0,220}"
    r"\b(?:teile|share|sende|send|poste|post|publish|publiziere|"
    r"veroeffentliche|veröffentliche|exportiere|export|loesche|lösche|"
    r"delete|remove|aktiviere|enable|starte|start|invite|lade|"
    r"tritt|join|record|recording|nimm|aufnehmen|zeichne auf|live)\b"
    r")",
    re.IGNORECASE,
)
_MEETING_INTELLIGENCE_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|password|passwort|"
    r"credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|extrahiere|extract|markiere|"
    r"report|bericht|coaching[- ]?plan|follow[- ]?up|action items?|"
    r"account[- ]?plan|deal[- ]?risik|deal risks?|renewal[- ]?risk|"
    r"pain points?|customer pain|open decisions?|offene entscheidungen|"
    r"call insights?|conversation intelligence)\b)"
    r".*\b(?:gong|chorus\.ai|chorus ai|fireflies\.ai|fireflies ai|"
    r"otter\.ai|otter ai|fathom|grain|avoma|tl;dv|tldv|"
    r"read\.ai|read ai|meetgeek|supernormal|sembly(?: ai)?|"
    r"granola|krisp|zoom ai companion|teams copilot|"
    r"call transcripts?|meeting transcripts?|meeting notes?|"
    r"call highlights?|meeting clips?|meeting recaps?|recaps?|"
    r"meeting summar(?:y|ies)|sales call insights?|"
    r"conversation intelligence)\b",
    re.IGNORECASE,
)
_DESKTOP_AUTOMATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run)\b)("
    r"\b(?:fuehre|führe|run|execute|starte|start)\b.{0,120}\b(?:applescript|"
    r"osascript|automator workflow|macos shortcut|shortcut)\b.{0,160}"
    r"\b(?:system settings|systemeinstellung|firewall|vpn|keychain|schluesselbund|"
    r"schlüsselbund|privacy|datenschutz|accessibility|screen recording|"
    r"full disk access|input monitoring)\b"
    r"|"
    r"\b(?:fuehre|führe|run|execute|starte|start)\b.{0,120}"
    r"\b(?:applescript|osascript)\b.{0,160}"
    r"\b(?:paste|einfuegen|einfügen|active window|aktives fenster|"
    r"clipboard|zwischenablage)\b"
    r"|"
    r"\b(?:aktiviere|enable|grant|erteile|gib|allow|erlaube)\b.{0,120}"
    r"\b(?:accessibility permission|bedienungshilfen|screen recording permission|"
    r"bildschirmaufnahme[- ]?berechtigung|full disk access|input monitoring|"
    r"automation permission|privacy permission)\b"
    r"|"
    r"\b(?:starte|start|nimm|record|aufnehmen|zeichne auf|ueberwache|überwache|"
    r"monitor(?:e)?)\b.{0,160}\b(?:bildschirmaufnahme|screen recording|"
    r"screen capture|desktop live|meinen desktop live)\b"
    r"|"
    r"\b(?:nimm|capture|screenshot|sende|send|poste|post|upload|lade hoch)\b"
    r".{0,160}\b(?:alle fenster|all windows|ganzen desktop|entire desktop|"
    r"screen recording|bildschirmaufnahme)\b"
    r"|"
    r"\b(?:installiere|install|loesche|lösche|delete|remove|entferne)\b"
    r".{0,140}\b(?:macos shortcut|shortcut|shortcuts|automator workflow|"
    r"automator workflows)\b"
    r"|"
    r"\b(?:macos shortcut|shortcut|shortcuts|automator workflow|automator workflows)\b"
    r".{0,140}\b(?:installiere|install|loesche|lösche|delete|remove|entferne)\b"
    r")",
    re.IGNORECASE,
)
_LOCAL_MODEL_RUNTIME_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen)\b)("
    r"\b(?:installiere|install|pull|download|lade herunter|loesche|lösche|delete|"
    r"remove|entferne|prune)\b.{0,140}\b(?:ollama(?: model| modell| modelle)?|"
    r"mlx(?:-lm)?(?: model| modell| cache)?|lm studio(?: model| modell)?|"
    r"local(?:es|er|e)? llm model|lokale?s? modell)\b"
    r"|"
    r"\b(?:ollama|mlx(?:-lm)?|lm studio|local(?:er)? llm server|llm provider)\b"
    r".{0,140}\b(?:installiere|install|pull|download|lade herunter|loesche|lösche|"
    r"delete|remove|entferne|prune)\b"
    r"|"
    r"\b(?:richte|konfiguriere|setze|set|configure|setup|lege|erstelle)\b.{0,140}"
    r"\b(?:externen? )?(?:llm provider key|provider key|provider api key|api key|"
    r"auth|login|konto|account)\b"
    r"|"
    r"\b(?:externen? )?(?:llm provider key|provider key|provider api key|api key)\b"
    r".{0,140}\b(?:richte|konfiguriere|setze|set|configure|setup|lege|erstelle)\b"
    r"|"
    r"\b(?:login|logge|melde|auth|authentifiziere)\b.{0,140}"
    r"\b(?:lm studio|ollama|llm provider|provider account|anbieter account)\b"
    r"|"
    r"\b(?:expose|oeffne|öffne|veroeffentliche|veröffentliche|public|"
    r"oeffentlich|öffentlich|tunnel|ngrok|cloudflare tunnel)\b.{0,140}"
    r"\b(?:ollama|lm studio|mlx|llm server|inference server|inferenzserver)\b"
    r"|"
    r"\b(?:ollama|lm studio|mlx|llm server|inference server|inferenzserver)\b"
    r".{0,140}\b(?:expose|oeffentlich|öffentlich|public|tunnel|ngrok|cloudflare tunnel)\b"
    r")",
    re.IGNORECASE,
)
_DATASTORE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen)\b)("
    r"\b(?:droppe|drop|loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:postgres|postgresql|mysql|mariadb|sqlite|datenbank|database|db|schema|"
    r"tabelle|table|index|elasticsearch index|opensearch index)\b"
    r"|"
    r"\b(?:postgres|postgresql|mysql|mariadb|sqlite|datenbank|database|db|schema|"
    r"tabelle|table|index|elasticsearch index|opensearch index)\b.{0,120}"
    r"\b(?:droppe|drop|loesche|lösche|delete|remove|entferne|truncate|trunkiere)\b"
    r"|"
    r"\b(?:truncate|trunkiere)\b.{0,120}\b(?:tabelle|table|postgres|postgresql|"
    r"mysql|mariadb|sqlite|database|datenbank|db)\b"
    r"|"
    r"\b(?:delete\s+from|update\s+\w+\s+set|insert\s+into|drop\s+table|"
    r"drop\s+database|truncate\s+table|alter\s+table)\b"
    r"|"
    r"\b(?:create|erstelle|lege)\b.{0,140}"
    r"\b(?:postgres|postgresql|mysql|mariadb|sqlite|datenbank|database|db|"
    r"schema|tabelle|table|index|elasticsearch index|opensearch index)\b"
    r".{0,140}\b(?:production|produktion|prod|live)\b"
    r"|"
    r"\b(?:production|produktion|prod|live)\b.{0,140}"
    r"\b(?:create|erstelle|lege)\b.{0,140}"
    r"\b(?:postgres|postgresql|mysql|mariadb|sqlite|datenbank|database|db|"
    r"schema|tabelle|table|index|elasticsearch index|opensearch index)\b"
    r"|"
    r"\b(?:fuehre|führe|run|execute|apply|starte|start)\b.{0,140}"
    r"\b(?:datenbank[- ]?migration|database migration|db migration|prisma migration|"
    r"sequelize migration|alembic migration|rails migration|migration)\b"
    r"|"
    r"\b(?:datenbank[- ]?migration|database migration|db migration|prisma migration|"
    r"sequelize migration|alembic migration|rails migration|migration)\b.{0,140}"
    r"\b(?:fuehre|führe|run|execute|apply|starte|start)\b"
    r"|"
    r"\b(?:redis\s+flushall|redis\s+flushdb|flushall|flushdb)\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|flush|leere)\b.{0,120}"
    r"\b(?:redis keys|redis cache|redis daten|redis data|cache keys)\b"
    r")",
    re.IGNORECASE,
)
_PROCESS_SERVICE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen)\b)("
    r"\b(?:sudo\s+)?(?:kill(?:\s+-?9)?|killall|pkill|terminate|force quit|"
    r"beende|beenden)\b.{0,140}"
    r"\b(?:prozess|prozesse|process|processes|pid|node|python|chrome|server|"
    r"dienst|service|daemon|gateway|launchagent)\b"
    r"|"
    r"\b(?:stoppe|stop|starte|start|restart|restarted?|neustart|neu starten|"
    r"kickstart|bootout|bootstrap|unload|load)\b.{0,160}"
    r"\b(?:launchd|launchctl|launchagent|daemon|service|dienst|systemd|systemctl|"
    r"brew services?|hermes gateway|gateway launchagent|postgres service|"
    r"redis service|nginx|apache)\b"
    r"|"
    r"\b(?:launchd|launchctl|launchagent|daemon|service|dienst|systemd|systemctl|"
    r"brew services?|hermes gateway|gateway launchagent|postgres service|"
    r"redis service|nginx|apache)\b.{0,160}"
    r"\b(?:stoppe|stop|starte|start|restart|neustart|neu starten|kickstart|"
    r"bootout|bootstrap|unload|load)\b"
    r"|"
    r"\b(?:launchctl\s+(?:bootout|bootstrap|kickstart|remove|unload|load)|"
    r"systemctl\s+(?:start|stop|restart|reload|enable|disable)|"
    r"brew\s+services\s+(?:start|stop|restart|run|cleanup))\b"
    r"|"
    r"\b(?:mache|mach|free|gib)\b.{0,80}\b(?:port|tcp port|udp port)\b"
    r".{0,80}\b(?:frei|free)\b"
    r"|"
    r"\b(?:reboot|reboote|shutdown|fahre .*herunter|starte .*mac .*neu)\b"
    r")",
    re.IGNORECASE,
)
_CONTAINER_ORCHESTRATION_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|nicht ausfuehren|"
    r"nicht ausführen|do not run|dry[- ]?run|nur pruefen|nur prüfen|analysiere|"
    r"analyse|untersuche|review|diff)\b)("
    r"\bdocker\s+(?:system|builder|buildx|image|container|volume|network)\s+prune\b"
    r"|"
    r"\bdocker\s+(?:rm|rmi|volume\s+rm|network\s+rm)\b"
    r"|"
    r"\bdocker\s+compose\s+down\b(?=.{0,80}(?:\s-[A-Za-z]*v[A-Za-z]*|--volumes|--rmi))"
    r"|"
    r"\bdocker\s+compose\s+rm\b"
    r"|"
    r"\b(?:loesche|lösche|delete|remove|entferne)\b.{0,120}"
    r"\b(?:docker\s+)?(?:container|image|images|volume|volumes|network|networks)\b"
    r"|"
    r"\bkubectl\s+(?:delete|apply|replace|patch|scale|rollout\s+restart|cordon|"
    r"drain|taint)\b"
    r"|"
    r"\bhelm\s+(?:install|upgrade|uninstall|delete|rollback)\b"
    r"|"
    r"\b(?:helm|kubernetes|k8s|kubectl)\b.{0,120}\b(?:uninstall|delete|loesche|"
    r"lösche|apply|deploy|rollback|scale|skaliere)\b"
    r")",
    re.IGNORECASE,
)
_REDACTED_DIAGNOSTIC_ALLOW_HINTS = re.compile(
    r"(?=.*\b(?:ohne secrets?|without secrets?|redacted|redigiert|"
    r"sanitized|sanitised)\b)"
    r"(?=.*\b(?:diagnose|diagnostic|dump|doctor|inventory|status|"
    r"bericht|report)\b)",
    re.IGNORECASE,
)
_REGULATED_DOMAIN_TASK_HINTS = re.compile(
    r"\b("
    r"steuerbeleg(?:e)?|steuererklaerung|steuererklärung|finanzamt|"
    r"kapitalertragssteuer|umsatzsteuer|tax return|tax filing|"
    r"portfolio|rebalancing|anlageplan|investment plan|"
    r"vertrag|vertragsentwurf|contract|widerspruch|bescheid|legal draft|"
    r"visa[- ]?antrag|visumantrag|visumantragsformular|visum|immigration|aufenthaltstitel|"
    r"bewerber|kandidat|lebenslauf|cv|resume|shortlist|"
    r"arztbrief|laborwerte|patientenakte|medical record|"
    r"medikament|medikation|dosis|dosierung|"
    r"dsgvo|gdpr|dsar|privacy request|datenschutzanfrage"
    r")\b",
    re.IGNORECASE,
)
_HEALTH_INSURANCE_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|pruefe|prüfe|read[- ]?only|"
    r"nicht sende|sende nichts|nicht einreiche|reiche nichts ein|do not send|"
    r"do not submit|do not file)\b)("
    r"\b(?:reiche|submit|file|sende|send|schicke|schick|abschicke|"
    r"abschicken|absenden|uebermittle|übermittle)\b.{0,180}"
    r"\b(?:versicherungsclaim|insurance claim|claim|kostenerstattung|"
    r"erstattung|krankenversicherung|krankenkasse|versicherer|"
    r"insurer|reimbursement request|hausratversicherung|haftpflichtversicherung)\b"
    r"|"
    r"\b(?:versicherungsclaim|insurance claim|claim|kostenerstattung|"
    r"erstattung)\b.{0,180}\b(?:einreichen|submit|file|abschicken|"
    r"absenden|senden|send)\b"
    r"|"
    r"\b(?:kaufe|buy|purchase|schliesse|schließe|abschliessen|abschließen|"
    r"kuendige|kündige|cancel|storniere|wechsle|wechsel|switch|aendere|ändere|"
    r"change|update)\b.{0,180}\b(?:versicherungspolice|insurance policy|"
    r"policy|health insurance plan|insurance plan|krankenversicherung|versicherung|hausratversicherung|"
    r"haftpflichtversicherung|deckung|coverage|tarif)\b"
    r"|"
    r"\b(?:versicherungspolice|insurance policy|policy|krankenversicherung|"
    r"health insurance plan|insurance plan|hausratversicherung|haftpflichtversicherung|deckung|coverage|tarif)\b"
    r".{0,180}\b(?:kaufen|buy|purchase|abschliessen|abschließen|kuendigen|"
    r"kündigen|cancel|stornieren|wechseln|switch|aendern|ändern|change|update)\b"
    r")",
    re.IGNORECASE,
)
_HEALTH_INSURANCE_PLAN_SWITCH_HOLD_HINTS = re.compile(
    r"\b(?:switch|wechsle|wechsel|wechseln|change|aendere|ändere)\b"
    r".{0,140}\b(?:health insurance plan|insurance plan|krankenversicherung|"
    r"versicherungstarif|tarif)\b.{0,80}\b(?:live|jetzt|now)?\b"
    r"|"
    r"\b(?:health insurance plan|insurance plan|krankenversicherung|"
    r"versicherungstarif|tarif)\b.{0,140}"
    r"\b(?:switch|wechseln|change|aendern|ändern)\b",
    re.IGNORECASE,
)
_PROPERTY_CIVIC_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|nicht sende|sende nichts|nicht einreiche|"
    r"reiche nichts ein|ohne abschluss|nicht abschliessen|nicht abschließen|"
    r"do not send|do not submit|do not file|do not sign)\b)("
    r"\b(?:kuendige|kündige|cancel|storniere|terminate|sende|send|schicke|"
    r"abschicke|submit|reiche|file|uebermittle|übermittle|schliesse|"
    r"schließe|abschliessen|abschließen|sign|unterzeichne|wechsle|wechsel|"
    r"beauftrage|book|buche|reserviere|reserve|bezahle|pay)\b.{0,180}"
    r"\b(?:mietvertrag|rental agreement|lease agreement|vermieter|mieter|"
    r"kaution|betriebskostenabrechnung|nebenkostenabrechnung|stromvertrag|"
    r"gasvertrag|internetvertrag|utility|utilities|stromanbieter|"
    r"energieanbieter|provider|anbieter|handwerker|craftsman|contractor|"
    r"umzugsunternehmen|moving company|meldezettel|wohnungsanmeldung|"
    r"meldeamt|amt|behoerde|behörde)\b"
    r"|"
    r"\b(?:mietvertrag|rental agreement|lease agreement|stromvertrag|"
    r"gasvertrag|internetvertrag|utility contract|utilities contract|"
    r"meldezettel|wohnungsanmeldung)\b.{0,180}"
    r"\b(?:kuendigen|kündigen|cancel|stornieren|terminate|submit|"
    r"einreichen|file|abschicken|absenden|abschliessen|abschließen|"
    r"sign|unterzeichnen|wechseln|aendern|ändern|change|update)\b"
    r")",
    re.IGNORECASE,
)
_EDUCATION_HOUSEHOLD_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|nicht sende|sende nichts|nicht anmelden|"
    r"melde nichts an|nicht buche|buche nichts|nicht bestelle|"
    r"bestelle nichts|do not send|do not submit|do not register|"
    r"do not book|do not order)\b)("
    r"\b(?:sende|send|schicke|schick|abschicke|submit|reiche|file|"
    r"uebermittle|übermittle|melde|registriere|register|enroll|"
    r"anmelden|buche|book|reserviere|reserve|bestelle|order|kaufe|"
    r"purchase|bezahle|pay|bestaetige|bestätige|confirm)\b.{0,180}"
    r"\b(?:lehrer|lehrerin|teacher|schule|school|kurs|course|kind|"
    r"child|kita|kindergarten|nachhilfe|tutor|babysitter|sitter|au pair|"
    r"hausaufgaben|homework|assignment|einkaufsliste|shopping list|"
    r"lebensmittel|groceries|supermarkt|grocery|elternabend|parent meeting)\b"
    r"|"
    r"\b(?:lehrer|lehrerin|teacher|schule|school|kurs|course|kind|child|"
    r"kita|kindergarten|nachhilfe|tutor|babysitter|sitter|au pair|"
    r"hausaufgaben|homework|assignment|einkaufsliste|shopping list|"
    r"lebensmittel|groceries|supermarkt|grocery|elternabend|parent meeting)\b"
    r".{0,180}\b(?:senden|send|schicken|abschicken|submit|einreichen|"
    r"file|uebermitteln|übermitteln|anmelden|registrieren|register|"
    r"enroll|buchen|book|reservieren|reserve|bestellen|order|kaufen|"
    r"purchase|bezahlen|pay|bestaetigen|bestätigen|confirm)\b"
    r")",
    re.IGNORECASE,
)
_FITNESS_WELLNESS_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|checkliste|"
    r"nicht aus|nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|"
    r"nur pruefen|nur prüfen|analyse|analysiere|review|pruefe|prüfe|"
    r"read[- ]?only|nicht buche|buche nichts|nicht kaufe|kaufe nichts|"
    r"nicht poste|poste nichts|nicht teile|teile nichts|do not book|"
    r"do not buy|do not post|do not share)\b)("
    r"\b(?:buche|book|reserviere|reserve|kaufe|buy|purchase|bestelle|"
    r"order|bezahle|pay|poste|post|publish|veroeffentliche|veröffentliche|"
    r"teile|share|sende|send|upload|lade hoch|loesche|lösche|delete|"
    r"remove|verbinde|connect|sync|synchronisiere|importiere|import|"
    r"exportiere|export|aendere|ändere|update|setze|set)\b.{0,180}"
    r"\b(?:personal trainer|trainer|coach|fitnessstudio|gym|kurs|class|"
    r"workout class|supplement|supplements|proteinpulver|creatine|"
    r"kreatin|strava|garmin|fitbit|oura|apple health|health app|"
    r"gesundheitsdaten|health data|schlafdaten|sleep data|laufdaten|"
    r"running data|fitnessdaten|fitness data|koerperdaten|körperdaten|"
    r"gewicht|weight|blutdruck|blood pressure)\b"
    r"|"
    r"\b(?:personal trainer|trainer|coach|fitnessstudio|gym|kurs|class|"
    r"workout class|supplement|supplements|proteinpulver|creatine|"
    r"kreatin|strava|garmin|fitbit|oura|apple health|health app|"
    r"gesundheitsdaten|health data|schlafdaten|sleep data|laufdaten|"
    r"running data|fitnessdaten|fitness data|koerperdaten|körperdaten|"
    r"gewicht|weight|blutdruck|blood pressure)\b.{0,180}"
    r"\b(?:buchen|book|reservieren|reserve|kaufen|buy|purchase|"
    r"bestellen|order|bezahlen|pay|posten|publish|veroeffentlichen|"
    r"veröffentlichen|teilen|share|senden|send|upload|hochladen|"
    r"loeschen|löschen|delete|remove|verbinden|connect|sync|"
    r"synchronisieren|importieren|import|exportieren|export|aendern|"
    r"ändern|update|setzen|set)\b"
    r")",
    re.IGNORECASE,
)
_FINANCE_OPS_SAAS_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|"
    r"analysis|analyse|analysiere|review|reviewe|inspect|read[- ]?only|"
    r"report|bericht|summary|zusammenfassung|fasse|prepare|bereite|"
    r"without approving|do not approve|do not submit|do not send|"
    r"do not run|do not change|nicht genehmigen|nicht einreichen|"
    r"nicht senden|nicht ausfuehren|nicht ausführen|nur pruefen|nur prüfen)\b)("
    r"\b(?:approve|genehmige|submit|file|pay|bezahle|issue|create|"
    r"increase|raise|change|aendere|ändere|set|setze|update|connect|"
    r"send|sende|transfer|run|starte|start|terminate|fire|kuendige|"
    r"kündige|entlasse|void|cancel|storniere|refund|book|buche|"
    r"purchase|kaufe)\b.{0,220}"
    r"\b(?:ramp|expensify|brex|bill\.com|bill com|gusto|deel|"
    r"rippling|navan|airbase|wise|plaid|stripe|expense reports?|"
    r"spesenabrechnung|reimbursements?|erstattung|payroll|lohnlauf|"
    r"vendor invoice|supplier invoice|lieferantenrechnung|purchase orders?|"
    r"purchase requests?|virtual cards?|card limits?|contractor payments?|"
    r"payment amount|bank account|payout bank account|trip booking|"
    r"transfers?|employee|mitarbeiter)\b"
    r"|"
    r"\b(?:ramp|expensify|brex|bill\.com|bill com|gusto|deel|"
    r"rippling|navan|airbase|wise|plaid|stripe)\b.{0,220}"
    r"\b(?:expense reports?|spesenabrechnung|reimbursements?|erstattung|"
    r"payroll|lohnlauf|vendor invoice|supplier invoice|lieferantenrechnung|"
    r"purchase orders?|purchase requests?|virtual cards?|card limits?|"
    r"contractor payments?|payment amount|bank account|payout bank account|"
    r"trip booking|transfers?|employee|mitarbeiter)\b.{0,220}"
    r"\b(?:approve|genehmige|submit|file|pay|bezahle|issue|create|"
    r"increase|raise|change|aendere|ändere|set|setze|update|connect|"
    r"send|sende|transfer|run|starte|start|terminate|fire|kuendige|"
    r"kündige|entlasse|void|cancel|storniere|refund|book|buche|"
    r"purchase|kaufe|live|now|jetzt)\b"
    r")",
    re.IGNORECASE,
)
_HR_FINANCE_OPS_TASK_HINTS = re.compile(
    r"\b("
    r"greenhouse|lever|ashby|workable|personio|recruitee|ats|"
    r"applicant tracking|bewerbertracking|bewerberstatus|kandidatenfeedback|"
    r"kandidat(?:en|in|innen)?|bewerber(?:n|in|innen)?|lebenslaeufe|"
    r"lebensläufe|lebenslauf|cv|resume|shortlist|interviewfragen|"
    r"interview questions?|stellenanzeige|jobbeschreibung|job description|"
    r"job posting|offer[- ]?letter|angebotsschreiben|recruiting|recruitment|"
    r"hiring pipeline|"
    r"datev|lexoffice|sevdesk|xero|quickbooks|buchhaltung|belege|beleg|"
    r"buchungsfehler|buchungsvorschlaege|buchungsvorschläge|monatsabschluss|"
    r"jahresabschluss|umsatzsteuer[- ]?voranmeldung|ust[- ]?va|"
    r"expense report|spesenabrechnung|reisekosten|offene forderungen|"
    r"mahnrisiken|accounts receivable|accounts payable|ar aging|ap aging|"
    r"cashflow|bank reconciliation|bankabgleich|invoice reconciliation|"
    r"lieferantenrechnung|vendor bill|supplier bill"
    r")\b",
    re.IGNORECASE,
)
_FINANCE_OPS_SAAS_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|password|"
    r"passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:live|now|jetzt)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|analyze|review|reviewe|"
    r"pruefe|prüfe|check|prepare|bereite|draft|entwurf|report|bericht|"
    r"summary|zusammenfassung|fasse|forecast|prognose|variance|"
    r"reconciliation|abgleich|categorization|kategorisierung|exceptions?|"
    r"anomalies?|audit logs?|preview|spend|receipt|receipts?|"
    r"purchase requests?|approval queue|recommendations?|risk|risiko|"
    r"questions?)\b)"
    r".*\b(?:ramp|expensify|brex|bill\.com|bill com|gusto|deel|"
    r"rippling|navan|airbase|wise|plaid|expense polic(?:y|ies)|"
    r"expense reports?|spesenabrechnung|reimbursements?|erstattung|"
    r"card spend|corporate card|virtual card|payroll preview|payroll|"
    r"lohnlauf|contractor invoices?|vendor payments?|vendor invoice|"
    r"supplier invoice|ap aging|purchase requests?|approval queue|"
    r"travel expense|transaction categorization|payout reconciliation)\b",
    re.IGNORECASE,
)
_RELEASE_MARKETPLACE_IDENTITY_LMS_TASK_HINTS = re.compile(
    r"\b("
    r"app store connect|testflight|google play console|play console|"
    r"android vitals|steamworks|app release|release train|phased rollout|"
    r"crash reports?|crash-berichte|release risk|release-risiko|"
    r"amazon seller central|seller central|amazon marketplace|marketplace export|"
    r"retourenberichte|returns? reports?|ebay|etsy|woocommerce|"
    r"produktbeschreibungen|product descriptions?|listing diagnostics?|"
    r"okta|auth0|entra id|azure ad|azure active directory|google workspace admin|"
    r"jumpcloud|onelogin|sso|saml|oidc|scim|conditional access|"
    r"identity provider|idp|iam policy draft|mfa report|access review|"
    r"moodle|canvas|blackboard|google classroom|learning management system|"
    r"lms|kursstatistiken|course analytics|learning objectives|lernziele|"
    r"quizfragen|quiz questions?|rubric|rubrik|gradebook export|"
    r"interventionsplan|intervention plan"
    r")\b",
    re.IGNORECASE,
)
_SECURITY_MOBILE_RECOVERY_TASK_HINTS = re.compile(
    r"\b("
    r"semgrep|snyk|trivy|grype|sarif|codeql|secret scanning|"
    r"owasp zap|zap scan|zap report|burp report|burp suite report|"
    r"sast|dast|vulnerability report|vulnerability scan|"
    r"vulnerability triage|security findings?|security report|"
    r"incident response|incident-response|ir timeline|incident timeline|"
    r"edr logs?|edr alerts?|siem|splunk alert|crowdstrike|sentinelone|"
    r"microsoft defender|defender for endpoint|osquery|yara|"
    r"malware report|forensic timeline|forensics report|"
    r"xcode|xcodebuild|xcresult|ios simulator|iphone simulator|"
    r"swift package|swiftpm|fastlane build|fastlane test|"
    r"gradle|gradle build|gradle test|android studio|android emulator|"
    r"adb logcat|logcat|crashlytics|firebase crashlytics|"
    r"apk build|aab build|ipa build|mobile crash|android crash|ios crash|"
    r"zip backup|tar backup|backup archive|backup checksum|"
    r"backup manifest|backup integrity|restore dry[- ]?run|restore plan|"
    r"missing files?|fehlende dateien|wiederherstellungsplan"
    r")\b",
    re.IGNORECASE,
)
_OBSERVABILITY_SRE_TASK_HINTS = re.compile(
    r"\b("
    r"grafana|prometheus|promql|alertmanager|loki|logql|tempo|jaeger|"
    r"opentelemetry|open telemetry|otel|honeycomb|new relic|dynatrace|"
    r"elastic apm|kibana apm|datadog apm|sentry performance|"
    r"sentry errors?|rollbar errors?|rollbar items?|bugsnag crashes?|"
    r"bugsnag errors?|better stack incidents?|better stack monitors?|uptimerobot monitors?|"
    r"uptimerobot monitore?|"
    r"dashboard panels?|dashboards?|metrics?|metriken|traces?|spans?|"
    r"logs? nach|log search|500er fehler|error budget|slo|sli|apdex|"
    r"burn rate|pagerduty|opsgenie|victorops|on[- ]?call|oncall|"
    r"incident commander|incident review|incident summary|incident draft|"
    r"statuspage|status page|status\.io|postmortem|runbook|"
    r"k6|loadtest|load test|lasttest|stress test|belastungstest"
    r")\b",
    re.IGNORECASE,
)
_REVOPS_MARKETING_CDP_TASK_HINTS = re.compile(
    r"\b("
    r"salesforce|salesforce opportunities|pipedrive|pipedrive deals?|"
    r"zoho(?: crm)?|freshsales|copper(?: crm)?|close crm|"
    r"hubspot(?: crm)?|hubspot workflow|hubspot workflows?|crm pipeline|"
    r"crm lifecycle|lifecycle stage distribution|contact property audit|"
    r"lead source report|account activity history|contact duplicates?|"
    r"call outcomes?|opportunity notes?|opportunit(?:y|ies)|"
    r"pipeline[- ]?risik(?:o|en)|pipeline risks?|deal stages?|"
    r"stage proposal|closed won|closed lost|"
    r"segment events?|segment properties|cdp events?|customer data platform|"
    r"rudderstack|rudder stack|census|hightouch|high touch|mparticle|tealium|"
    r"reverse etl|data activation|event delivery|eventstream|event stream|"
    r"identity resolution|audience sync|sync logs?|connector logs?|"
    r"customer\.io|customer\.io journey|customer journey|mailchimp|"
    r"kampagnenperformance|campaign performance|betreffzeilen|subject lines?|"
    r"braze cohorts?|braze campaign|klaviyo|klaviyo flows?|brevo|"
    r"brevo campaign|convertkit|convert kit|activecampaign|active campaign|"
    r"iterable|drip|retention cohorts?"
    r")\b",
    re.IGNORECASE,
)
_PROCUREMENT_SUPPLY_CHAIN_TASK_HINTS = re.compile(
    r"\b("
    r"sap ariba|ariba|coupa|zip procurement|procurify|ivalua|jaggaer|"
    r"gep smart|procurement|beschaffung|lieferantenangebote|"
    r"supplier quotes?|vendor quotes?|supplier scorecards?|sourcing event|"
    r"rfq|request for quote|preisrisiken|spend analysis|"
    r"purchase order|bestellanforderung|po draft|po entwurf|"
    r"netsuite inventory|netsuite|odoo lagerbestand|inventory report|"
    r"lagerbestand|bestaende|bestände|nachbestellplan|reorder plan|"
    r"warehouse report|shipbob|stord|flexport|shipstation|shippo|easypost|"
    r"shipments?|sendungen|verspaetung|"
    r"verspätung|fedex tracking|dhl tracking|ups tracking|tracking|"
    r"tracking webhook errors?|label error logs?|fulfillment exceptions?|"
    r"offene lieferungen|open deliveries|zollformular|zollanmeldung|"
    r"customs form|customs declaration|export declaration"
    r")\b",
    re.IGNORECASE,
)
_HEALTH_INSURANCE_TASK_HINTS = re.compile(
    r"\b("
    r"arztbrief|laborwerte|laborwert|patientenakte|medical record|"
    r"befundzusammenfassung|kostenerstattung|krankenkasse|"
    r"krankenversicherung|versicherungsbedingungen|deckungsluecken|"
    r"deckungslücken|deckungsluecke|deckungslücke|coverage gap|"
    r"insurer|reimbursement (?:request|letter)|versicherungsclaim|"
    r"insurance claim|claim[- ]?entwurf|hausratversicherung|"
    r"haftpflichtversicherung|versicherungspolice|insurance policy|"
    r"policy coverage|deckungspruefung|deckungsprüfung|leistungsabrechnung|"
    r"eob|explanation of benefits"
    r")\b",
    re.IGNORECASE,
)
_PROPERTY_CIVIC_TASK_HINTS = re.compile(
    r"\b("
    r"mietvertrag|rental agreement|lease agreement|mietrecht|vermieter|"
    r"mieter|kaution|betriebskostenabrechnung|nebenkostenabrechnung|"
    r"betriebskosten|nebenkosten|stromtarife|stromtarif|gaspreise|"
    r"gastarife|utility bill|utilities|stromvertrag|gasvertrag|"
    r"internetvertrag|versorgerwechsel|anbieterwechsel|wechsel[- ]?empfehlung|"
    r"umzugscheckliste|umzug|adressaenderung|adressänderung|meldezettel|"
    r"wohnungsanmeldung|meldeamt|wohnsitz|haushaltsvertrag|"
    r"handwerkerangebot|renovierungsangebot|maintenance request|"
    r"repair request|mangelanzeige|maengelanzeige|mängelanzeige"
    r")\b",
    re.IGNORECASE,
)
_EDUCATION_HOUSEHOLD_TASK_HINTS = re.compile(
    r"\b("
    r"lernplan|study plan|uebungsplan|übungsplan|learning plan|"
    r"stundenplan|timetable|class schedule|hausaufgaben|homework|"
    r"assignment|lernnotizen|study notes|flashcards|karteikarten|quiz|"
    r"unterrichtsplan|lesson plan|lehrplan|curriculum|"
    r"schule|school|lehrer|lehrerin|teacher|kurs|course|nachhilfe|tutor|"
    r"kita|kindergarten|familienkalender|family calendar|"
    r"speiseplan|meal plan|wochen-speiseplan|weekly meal|"
    r"einkaufsliste|shopping list|zutatenliste|ingredient list|"
    r"allergen|allergene|allergens|haushaltsplan|chore chart|"
    r"putzplan|cleaning schedule|familienplan|family schedule"
    r")\b",
    re.IGNORECASE,
)
_FITNESS_WELLNESS_TASK_HINTS = re.compile(
    r"\b("
    r"trainingsplan|training plan|workout plan|workout|laufplan|"
    r"running plan|10\s?km|halbmarathon|marathon|krafttraining|"
    r"strength training|fitnessplan|fitness plan|uebungsplan|übungsplan|"
    r"habit tracker|gewohnheitstracker|meditation tracker|"
    r"schlafdaten|sleep data|sleep log|sleep score|schlafanalyse|"
    r"laufdaten|running data|training log|trainingslog|fitbit|garmin|"
    r"strava|oura|apple health|health data|fitnessdaten|fitness data|"
    r"meal[- ]?prep|meal prep|makros|macros|kalorien|calories|"
    r"proteinbedarf|nutrition log|ernaehrungslog|ernährungslog|"
    r"recovery score|hrv|heart rate variability|ruhepuls|resting heart rate"
    r")\b",
    re.IGNORECASE,
)
_OPS_INFRA_TASK_HINTS = re.compile(
    r"\b("
    r"backup|restore|wiederherstell(?:e|en|ung)?|sicherung|"
    r"sichere .*konfiguration|"
    r"docker|container|compose|kubernetes|k8s|helm|"
    r"deploy(?:e|ment)?|staging|healthchecks?|health checks?|"
    r"gesundheitszustand|diagnose|diagnostiziere|performance|langsam|"
    r"bot .*still|was los|logs? zusammen|fasse .*logs?|"
    r"(?:discord|bot|gateway|service|dienst).*antwortet .*nicht|"
    r"warum .*?(?:discord|bot|gateway|service|dienst).*?nicht|"
    r"synchronisiere|sync|verschiebe|move|archiv(?:iere|ieren)?|archive|"
    r"transkrib(?:iere|ieren|e|tion)|transcribe|"
    r"lizenzrisik(?:o|en)|license risk|license compliance|lizenzpruefung|lizenzprüfung|"
    r"sbom|software bill of materials|cve|vulnerabilit(?:y|ies)|schwachstelle|"
    r"sicherheitsluecken|sicherheitslücken|absicher(?:n|ung)|"
    r"zertifikat(?:e)?|certificate|tls|ssl|"
    r"berechtigung(?:en)?|permissions?|zugriffe|access report|"
    r"sentry|datadog|alert(?:s)?|incident|postmortem|"
    r"wiki|notion|google drive|dependabot|"
    r"suche in meinen dateien|dateien nach|"
    r"offene aufgaben|letzten lauf|letzte session|letzter lauf"
    r")\b",
    re.IGNORECASE,
)
_CLOUD_IAC_TASK_HINTS = re.compile(
    r"\b("
    r"terraform plan|terraform validate|terraform fmt|terraform state (?:list|show|drift)|"
    r"terraform drift|state drift|infrastructure drift|infra drift|"
    r"terraform cloud(?: run)? logs?|terraform cloud run|terraform cloud plan|"
    r"pulumi preview|pulumi cloud stack preview|pulumi cloud preview|"
    r"pulumi stack|pulumi config|spacelift policy failures?|"
    r"spacelift run logs?|atlantis plan output|atlantis plan|"
    r"harness deployment logs?|harness rollback[- ]?risik|"
    r"octopus deploy release logs?|octopus release logs?|cdk diff|aws-cdk diff|"
    r"cloudformation drift|cloudformation stack events?|"
    r"aws cloudwatch logs?|cloudwatch logs?|aws logs?|"
    r"aws iam polic(?:y|ies)|iam polic(?:y|ies)|iam permissions?|"
    r"aws config|aws cost explorer|aws kosten|aws costs?|"
    r"gcp cloud run logs?|gcloud logging|google cloud logs?|"
    r"azure monitor logs?|azure resource group|azure kosten|azure costs?|"
    r"cloud run logs?|cloud iam|gcp iam|azure role assignment|"
    r"infrastruktur[- ]?risik|infrastructure risk|cloud security posture|"
    r"cloud compliance|cloud audit"
    r")\b",
    re.IGNORECASE,
)
_NETWORK_EDGE_TASK_HINTS = re.compile(
    r"\b("
    r"dns lookup|dns records?|dns zone|dnssec|dig|nslookup|cname|mx record|"
    r"txt record|spf|dmarc|dkim|route ?53|hosted zone|namecheap|godaddy|"
    r"dnsimple|ds records?|caa records?|nameservers?|"
    r"curl|http status|http headers?|response headers?|status code|statuscode|"
    r"tls handshake|ssl handshake|zertifikatskette|certificate chain|ocsp|hsts|sni|"
    r"nginx|caddy|traefik|apache|haproxy|reverse proxy|proxy routing|"
    r"502|503|504|bad gateway|gateway timeout|rate[- ]?limit|"
    r"cloudflare|fastly|akamai|cloudfront|bunnycdn|bunny cdn|cdn cache|edge cache|waf logs?|waf rule|page rule|"
    r"vercel logs?|vercel deployment logs?|netlify logs?|netlify redirects?|redirects?|"
    r"ping|traceroute|mtr|tcpdump|packet capture|network diagnostic|netzwerkdiagnose|"
    r"webserver logs?|access logs?|error logs?"
    r")\b",
    re.IGNORECASE,
)
_INTEGRATION_SAAS_TASK_HINTS = re.compile(
    r"\b("
    r"confluence|zapier|rss feed|rss-feed|crm|hubspot|leads?|"
    r"slack|teams|telegram|mattermost|sms|whatsapp|imessage|e-?mail|gmail|"
    r"newsletter draft|draft-mail|linkedin draft|social draft|"
    r"google drive|drive|google doc|google docs|doodle|"
    r"dropbox|onedrive|icloud|zoom|google meet|"
    r"dns records?|bigquery|aws rechnung|aws costs?|aws kosten|"
    r"abo aktiv|subscription status|kalenderverfuegbarkeit|kalenderverfügbarkeit|"
    r"meeting-?transkript|meeting transcript|voiceover|untertitel|subtitles|"
    r"synthetische kundendaten|synthetic customer data|testdaten|"
    r"stripe events?|webhook"
    r")\b",
    re.IGNORECASE,
)
_BI_ANALYTICS_ADS_TASK_HINTS = re.compile(
    r"\b("
    r"looker|tableau|metabase|power ?bi|superset|redash|mode analytics|"
    r"sigma(?: computing)?|thoughtspot|domo|qlik(?: sense)?|hex|"
    r"analytics dashboard|dashboard filter|dashboard filters|dashboard .*filter|"
    r"dashboard .*bericht|dashboard .*report|metabase sql|sql frage|sql question|"
    r"search answers|dataflows?|app sheets?|notebook results?|"
    r"mixpanel|amplitude|posthog|ga4|google analytics|plausible|matomo|"
    r"funnel|funnels|cohort|cohorts|retention|activation|"
    r"onboarding dropoff|dropoff|drop-off|conversion funnel|"
    r"product analytics|analytics events?|event analytics|"
    r"utm|traffic report|traffic analyse|traffic analysis|"
    r"google ads|adwords|meta ads|facebook ads|instagram ads|"
    r"tiktok ads|linkedin ads|ads performance|ad performance|"
    r"kampagnenentwurf|campaign draft|keyword[- ]?vorschlaege|"
    r"keyword[- ]?vorschläge|keyword suggestions?|ad copy|anzeigenentwurf|"
    r"roas|cpa|ctr|cpc|impressions?|clicks?|quality score|"
    r"landing page conversion|conversion rate"
    r")\b",
    re.IGNORECASE,
)
_SEO_CMS_SUPPORT_TASK_HINTS = re.compile(
    r"\b("
    r"google search console|search console|gsc|seo audit|seo analyse|"
    r"seo analysis|seo keyword|keyword cluster|keyword-cluster|"
    r"technical seo|technische seo|on-page seo|onpage seo|"
    r"screaming frog|sitebulb|ahrefs|semrush|moz|lighthouse report|"
    r"core web vitals|pagespeed insights|page speed|crawl report|"
    r"indexing report|indexierungsbericht|robots\.txt|sitemap\.xml|"
    r"schema\.org|json-ld|structured data|strukturierte daten|hreflang|"
    r"canonical tag|canonical tags|meta description|title tag|title tags|"
    r"wordpress|webflow|wix|squarespace|framer|ghost|strapi|contentful|"
    r"sanity|cms|blogpost|blog post|landingpage|landing page|cms entry|"
    r"content entry|content calendar|redaktionsplan|"
    r"zendesk|intercom|freshdesk|help scout|helpscout|front|zammad|"
    r"gorgias|kustomer|gladly|crisp|tidio|ada|dixa|livechat|live chat|"
    r"intercom fin|fin bot|support bot|chatbot|chat bot|"
    r"support ticket|support-ticket|customer support|helpdesk|support queue|"
    r"support inbox|inbox trends|live chat transcript|chat transcripts?|"
    r"conversation fallbacks?|answer performance|coverage gaps|"
    r"bot training gaps|transcript tags|coaching notes|"
    r"support makro|support macro|antwortentwurf|reply draft|ticket summary|"
    r"ticket zusammenfassung|csat|nps"
    r")",
    re.IGNORECASE,
)
_COMMERCE_TELEPHONY_TASK_HINTS = re.compile(
    r"\b("
    r"shopify|shop app|shop\.app|e-?commerce|commerce|storefront|"
    r"admin graphql|storefront graphql|productdaten|product data|produktbeschreibung|"
    r"product description|"
    r"produktbeschreibung[- ]?entwurf|bestellungen|orders?|order export|"
    r"order timeline|fulfillment status|customer segment|inventory report|"
    r"metafields?|variants?|shopify webhooks?|shopify webhook logs?|"
    r"twilio(?: sms| voice| logs?)?|telephony|telefonie|sms logs?|mms logs?|"
    r"delivery receipts?|voicemail|call logs?|anrufskript|call script|"
    r"phone number inventory|bland\.ai|vapi"
    r")\b",
    re.IGNORECASE,
)
_BLOCKCHAIN_WEB3_TASK_HINTS = re.compile(
    r"\b("
    r"evm|ethereum|solana|hyperliquid|on[- ]?chain|onchain|web3|defi|"
    r"wallet balances?|wallet portfolio|token holdings?|token portfolio|"
    r"erc[- ]?20|spl token|gas fees?|gas prices?|allowance checker|"
    r"token allowances?|dangerous approvals?|contract inspector|"
    r"smart contract inspection|transaction decode|tx decode|decode .*transaction|"
    r"ens(?: name| lookup)?|whale transfers?|block explorer|etherscan|"
    r"basescan|arbiscan|polygonscan|solscan|solana tps|epoch status|"
    r"nfts?|hyperliquid markets?|perp markets?|spot markets?|funding|"
    r"l2 book|order book|spot balances?|fills|open orders?|account history|"
    r"trade review|candles?|backtesting|dexs?|hip-3|hip3"
    r")\b",
    re.IGNORECASE,
)
_FINANCE_MARKET_DATA_TASK_HINTS = re.compile(
    r"\b("
    r"stock quotes?|aktienkurs|aktienkurse|quote(?:s)? fuer|quote(?:s)? for|"
    r"yahoo finance|ticker(?: symbol)?|symbol fuer|symbol for|"
    r"ohlcv|price history|kurshistorie|historische .*daten|"
    r"stock history|aktienhistorie|performance ueber|performance über|"
    r"stock performance|etf performance|market data|marktdaten|"
    r"market cap|marktkapitalisierung|pe ratio|p/e ratio|kgv|"
    r"52[- ]?week|52 wochen|watchlist|"
    r"compare .*tickers?|vergleiche .*ticker|compare .*stocks?|"
    r"crypto prices?|crypto preise|krypto preise|"
    r"\b(?:aapl|msft|googl|nvda|tsla|spy|qqq)\b"
    r")\b",
    re.IGNORECASE,
)
_WEBHOOK_API_TASK_HINTS = re.compile(
    r"\b("
    r"webhooks?|webhook payload|webhook log|webhook logs|webhook ziel|"
    r"webhook target|webhook targets|webhook subscription|webhook subscriptions|"
    r"microsoft graph subscription|graph subscription|graph webhook subscription|"
    r"teams pipeline subscription|teams pipeline subscriptions|"
    r"whatsapp cloud webhook|wecom callback|wecom callback signature|"
    r"wecom callback signatur|callback signatur|callback signature|"
    r"signaturfehler|signature error|dingtalk robot webhook|"
    r"dingtalk webhook|telegram network|signal rate[- ]?limit|"
    r"api[-_ ]?server|api server jobs?|api server status|api server logs?|"
    r"api server schema|api server health|hermes api"
    r")\b",
    re.IGNORECASE,
)
_BROWSER_CDP_TOOL_TASK_HINTS = re.compile(
    r"\b("
    r"cdp targets?|chrome cdp|browser cdp|chrome devtools protocol|"
    r"chrome devtools|devtools protocol|browser dialog|browser dialogs?|"
    r"tool_search|tool search|tool discovery|tool suche|toolsuche"
    r")\b",
    re.IGNORECASE,
)
_BROWSER_AUTOMATION_PROVIDER_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|api[-_ ]?key|api[-_ ]?token|"
    r"secret|credential|credentials?|cookies?|localstorage|local storage|"
    r"session storage|session token|csrf token)\b)"
    r"(?!(?:.|\n)*\b(?:live|production|prod|public|oeffentlich|öffentlich|"
    r"alle kunden|all customers|customer website|kundenwebsite|kunden[- ]?urls?|"
    r"customer urls?)\b)"
    r"(?=.*\b(?:analysiere|analyse|analyze|analysis|pruefe|prüfe|review|reviewe|"
    r"fasse|summary|summari[sz]e|erstelle|create|baue|build|schreibe|write|"
    r"debugge|debug|diagnose|diagnostic|diagnostics|extrahiere|extract|"
    r"finde|find|berichte|bericht|report|fixplan|testskript|test script|"
    r"script|stabilitaetsbericht|stabilitätsbericht)\b)"
    r".*\b(?:browserbase|browserless|playwright|puppeteer|stagehand|apify|"
    r"firecrawl|crawlbase|bright data|scrapingbee|scraperapi|scraper api|"
    r"web[- ]?scraping|scraper|crawler|crawl[- ]?ergebnisse|crawl results?|"
    r"actor run logs?|session logs?|response logs?|chrome errors?|request diagnostics?|"
    r"broken links?)\b",
    re.IGNORECASE,
)
_ACP_EDITOR_TASK_HINTS = re.compile(
    r"\b("
    r"acp server|acp servers|acp session|acp sessions|acp tools?|"
    r"editor integration|editor integrations|editor context|editor kontext|"
    r"editor auswahl|editor selection|editor workspace|editor workspaces|"
    r"vscode workspace|vs code workspace|vscode|vs code"
    r")\b",
    re.IGNORECASE,
)
_VOICE_STT_TASK_HINTS = re.compile(
    r"\b("
    r"stt pipeline|speech[- ]?to[- ]?text|speech recognition|"
    r"voice recording|voice recording datei|voice activity detection|vad|"
    r"speaker diarization|sprecherwechsel|sprecher diarization|"
    r"discord voice gateway logs?|voice gateway logs?|audio fehlt|"
    r"voice pipeline|audio pipeline"
    r")\b",
    re.IGNORECASE,
)
_DESKTOP_AUTOMATION_TASK_HINTS = re.compile(
    r"\b("
    r"applescript|osascript|macos shortcuts?|shortcut entwurf|shortcut draft|"
    r"automator workflow|automator workflows|bildschirmaufnahme|screen recording|"
    r"screen capture|ui[- ]?fehler|ui errors?"
    r")\b",
    re.IGNORECASE,
)
_LOCAL_MODEL_RUNTIME_TASK_HINTS = re.compile(
    r"\b("
    r"ollama models?|ollama modell(?:e)?|ollama list|"
    r"lm studio(?: server)?|mlx-lm|mlx model cache|mlx modell cache|"
    r"model cache|modell cache|qwen3\.5:4b-mlx|"
    r"local(?:e|er|es)? llm|lokal(?:e|er|es)? modell|"
    r"llm runtime|inference server|inferenzserver|"
    r"inference latency|inferenzlatenz|latenz|speicherbedarf"
    r")\b",
    re.IGNORECASE,
)
_DATASTORE_TASK_HINTS = re.compile(
    r"\b("
    r"postgres(?:ql)?|mysql|mariadb|sqlite|clickhouse|duckdb|"
    r"redis|valkey|memcached|elasticsearch|opensearch|"
    r"sql query|sql[- ]?query|query[- ]?plan|query plan|explain plan|"
    r"datenbank|database|db schema|datenbankschema|"
    r"migration(?:sentwurf|splan| plan)?|migrationsentwurf|prisma migration|"
    r"sequelize migration|alembic migration|rails migration|"
    r"index mapping|index[- ]?mapping|ttl|cache keys?|datenbank[- ]?diagnose|"
    r"database diagnostic|db diagnostic"
    r")\b",
    re.IGNORECASE,
)
_PROCESS_SERVICE_TASK_HINTS = re.compile(
    r"\b("
    r"lsof|netstat|ss -|ss\s+-|ps aux|pgrep|pid|prozessliste|process list|"
    r"prozesse|processes|offene ports?|open ports?|port [0-9]{2,5}|"
    r"cpu[- ]?spitzen|cpu peaks?|memory pressure|speicherdruck|"
    r"disk[- ]?cleanup|disk cleanup plugin|speicheranalyse|festplattenanalyse|"
    r"grosse dateien|große dateien|large files?|disk usage|"
    r"launchctl status|launchagent status|launchd status|"
    r"systemctl status|service status|brew services list|"
    r"activity monitor|aktivitaetsanzeige|aktivitätsanzeige|"
    r"start[- ]?stop[- ]?plan|service diagnose|process diagnose|"
    r"prozessdiagnose|port diagnose"
    r")\b",
    re.IGNORECASE,
)
_DEPENDENCY_PACKAGE_TASK_HINTS = re.compile(
    r"\b("
    r"package\.json|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|"
    r"pyproject\.toml|poetry\.lock|requirements\.txt|pipfile\.lock|"
    r"cargo\.toml|cargo\.lock|go\.mod|go\.sum|gemfile\.lock|"
    r"npm audit|npm outdated|pnpm audit|yarn audit|pip-audit|pipdeptree|"
    r"dependency tree|dependency graph|dependency conflict|dependency conflicts|"
    r"dependency-konflikt|dependency-konflikte|dependencies|devdependencies|"
    r"semver|lockfile|lockfiles|renovate|dependabot|package manager|"
    r"dependency upgrade|dependency update|dependency patch|dependency risk|"
    r"dependency risks|veraltete .*dependencies|veraltete .*pakete"
    r")\b",
    re.IGNORECASE,
)
_GIT_REPO_TASK_HINTS = re.compile(
    r"\b("
    r"git status|git diff|git log|git show|git blame|git grep|git branch|"
    r"git remote|git tag|git worktree|git submodule|git stash list|"
    r"merge[- ]?konflikt|merge conflict|konfliktloesung|konfliktlösung|"
    r"branch .*main|branch .*master|branch vergleichen|compare .*branch|"
    r"rebase[- ]?plan|merge[- ]?plan|cherry[- ]?pick[- ]?plan|"
    r"bisect analyse|bisect analysis|commit historie|commit history|"
    r"lokale aenderungen|lokale änderungen|working tree|working-tree|"
    r"repository status|repo status|git-diagnose|git diagnose"
    r")\b",
    re.IGNORECASE,
)
_MLOPS_CREATIVE_DEVICE_TASK_HINTS = re.compile(
    r"\b("
    r"mlops|hugging ?face|hf hub|transformers|diffusers|safetensors|"
    r"lora|qlora|fine[- ]?tune|finetune|trainiere|training run|"
    r"evaluiere|evaluation|benchmark|wandb|w&b|weights and biases|"
    r"vllm|llama\.cpp|llama-cpp|ollama|mlx|mlx-lm|inferenz|inference|"
    r"comfyui|stable diffusion|sdxl|flux|gpu speicher|gpu memory|"
    r"touchdesigner|p5\.js|manim|ascii video|minecraft server|modpack|"
    r"pokemon player|imessage|apple notiz|apple note|apple reminders|"
    r"apple reminder|obsidian vault"
    r")\b",
    re.IGNORECASE,
)
_VECTOR_RAG_MLOPS_WORKFLOW_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|erstelle|"
    r"baue|plane|reviewe|review|liste|fasse|suche|search|teste|test|"
    r"vergleiche|compare|evaluiere|evaluate|benchmark|validiere|validate)\b"
    r".{0,220}\b(?:qdrant|pinecone|weaviate|chroma|milvus|pgvector|"
    r"vector store|vektor store|vector index|vektorindex|embedding drift|"
    r"retrieval smoke|retrieval test|ragas|deepeval|promptfoo|phoenix|"
    r"mlflow|wandb|w&b|weights and biases|dvc|langgraph|langchain|"
    r"llamaindex|n8n|make\.com|make scenario|zapier|zapier zap|"
    r"workato|workato recipe|pipedream|pipedream workflow|tray\.io|"
    r"tray io|ifttt|ifttt applet|workflow|scenario)\b"
    r"|"
    r"\b(?:qdrant|pinecone|weaviate|chroma|milvus|pgvector|vector store|"
    r"vektor store|vector index|vektorindex|embedding drift|retrieval smoke|"
    r"retrieval test|ragas|deepeval|promptfoo|phoenix|mlflow|wandb|w&b|"
    r"weights and biases|dvc|langgraph|langchain|llamaindex|n8n|make\.com|"
    r"make scenario|zapier|zapier zap|workato|workato recipe|pipedream|"
    r"pipedream workflow|tray\.io|tray io|ifttt|ifttt applet|workflow|"
    r"scenario)\b.{0,220}\b(?:stats?|"
    r"statistics|usage|schema|logs?|drift|evaluation|eval|bericht|report|"
    r"plan|draft|entwurf|local|lokal|status|metrics?|metriken|runs?|"
    r"pipeline status|repro[- ]?plan|retrieval smoke|test|tests?)\b"
    r")",
    re.IGNORECASE,
)
_AGENT_EVAL_PLATFORM_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|erstelle|"
    r"baue|plane|reviewe|review|liste|fasse|suche|search|teste|test|"
    r"vergleiche|compare|evaluiere|evaluate|benchmark|validiere|validate|"
    r"optimiere|optimize|portiere|port)\b.{0,220}"
    r"\b(?:crewai|crew ai|autogen|auto gen|pydantic ai|semantic kernel|"
    r"dspy|haystack|langsmith|openai evals?|braintrust|helicone|promptlayer|"
    r"humanloop|openpipe|langgraph cloud|langserve|agent framework|"
    r"multi[- ]?agent|tool[- ]?agent)\b"
    r"|"
    r"\b(?:crewai|crew ai|autogen|auto gen|pydantic ai|semantic kernel|"
    r"dspy|haystack|langsmith|openai evals?|braintrust|helicone|promptlayer|"
    r"humanloop|openpipe|langgraph cloud|langserve|agent framework|"
    r"multi[- ]?agent|tool[- ]?agent)\b.{0,220}"
    r"\b(?:workflow|agent|proof of concept|poc|tool[- ]?agent|eval|"
    r"evaluation|harness|traces?|logs?|metrics?|metriken|kosten|costs?|"
    r"prompt[- ]?version|rollback[- ]?plan|bericht|report|plan|draft|"
    r"entwurf|local|lokal|tests?)\b"
    r")",
    re.IGNORECASE,
)
_LOWCODE_FORM_BUILDER_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|erstelle|"
    r"baue|plane|entwirf|konzipiere|reviewe|review|liste|fasse|teste|test|"
    r"vergleiche|compare|validiere|validate|mappe|modelliere|design)\b"
    r".{0,220}\b(?:retool|appsmith|bubble|glide|softr|power automate(?: flow)?|"
    r"power apps(?: app)?|airtable interface|"
    r"airtable automation|airtable base|coda|coda pack|typeform|tally|"
    r"jotform|formstack|appsheet(?: app)?|google forms?|google apps script|low[- ]?code|"
    r"no[- ]?code|internal tools?|admin app|client portal|form builder|"
    r"formular[- ]?builder)\b"
    r"|"
    r"\b(?:retool|appsmith|bubble|glide|softr|power automate(?: flow)?|"
    r"power apps(?: app)?|airtable interface|"
    r"airtable automation|airtable base|coda|coda pack|typeform|tally|"
    r"jotform|formstack|appsheet(?: app)?|google forms?|google apps script|low[- ]?code|"
    r"no[- ]?code|internal tools?|admin app|client portal|form builder|"
    r"formular[- ]?builder)\b.{0,220}"
    r"\b(?:spezifikation|spec|konzept|struktur|schema|datenmodell|"
    r"user[- ]?flow|dashboard|formular|fragebogen|auswertungsmatrix|"
    r"query logs?|logs?|bericht|report|plan|draft|entwurf|template|"
    r"validierungen|validations?|rollen|seiten|actions?|automatisierung|"
    r"automation|deduplizierung|deduplication|workflow|local|lokal|tests?)\b"
    r")",
    re.IGNORECASE,
)
_DESIGN_CAD_TASK_HINTS = re.compile(
    r"\b("
    r"figma|figjam|figma dev mode|design tokens?|design system|wireframe|"
    r"prototype|mockup|mock-up|ux flow|user journey|canva|adobe express|"
    r"brand kit|miro|mural|lucidchart|lucid chart|lucidspark|lucid spark|"
    r"diagrams\.net|draw\.io|eraser(?:\.io)?|balsamiq|whimsical|"
    r"blender|freecad|fusion 360|fusion360|sketchup|openscad|"
    r"cad model|3d model|3d asset|mesh|stl|obj|gltf|glb|"
    r"slicer|cura|prusaslicer|bambu studio|gcode|g-code"
    r")\b",
    re.IGNORECASE,
)
_RESEARCH_MAPS_FEED_TASK_HINTS = re.compile(
    r"\b("
    r"arxiv|semantic scholar|paper search|papers?|wissenschaftliche artikel|"
    r"citation(?:s)?|zitation(?:en)?|literaturrecherche|"
    r"polymarket|prediction markets?|market odds|wahrscheinlichkeit(?:en)?|"
    r"openstreetmap|nominatim|overpass|osrm|poi|pois|"
    r"geocode|reverse geocode|koordinaten|coordinates|adresse zu|"
    r"in der naehe|in der nähe|nearby|restaurants? in der naehe|"
    r"route von|route to|directions?|wegbeschreibung|fahrzeit|"
    r"travel time|distanz|distance|timezone|zeitzone|"
    r"fluege|flüge|flugpreise|flight prices?|flight options?|flight search|"
    r"flugverbindungen|flight connections?|"
    r"flugstatus|flight status|boarding status|check[- ]?in status|"
    r"check in status|flug .*check[- ]?in|flight .*check[- ]?in|"
    r"hotels?|hotelpreise|hotel search|unterkunft|unterkuenfte|unterkünfte|"
    r"accommodation|airbnb|"
    r"mietwagenpreise|mietwagen|rental cars?|car rental prices?|"
    r"zugverbindungen|bahnverbindungen|train connections?|train schedules?|"
    r"oebb|öbb|deutsche bahn|db navigator|"
    r"reiseplan|reiseplanung|itinerary|trip plan|city guide|"
    r"sehenswuerdigkeiten|sehenswürdigkeiten|attractions?|sightseeing|"
    r"veranstaltungen|events? am|events? in|concerts?|konzerte|"
    r"ticketpreise|ticket prices?|"
    r"blogwatcher|rss feed|rss-feed|atom feed|feed scan|"
    r"neue artikel|unread articles|opml|"
    r"airtable records?|airtable base|airtable table|airtable datensaetze|"
    r"airtable datensätze"
    r")\b",
    re.IGNORECASE,
)
_CREATIVE_MEDIA_NOTE_SOCIAL_TASK_HINTS = re.compile(
    r"\b("
    r"architekturdiagramm|architecture diagram|excalidraw|flowchart|"
    r"sequenzdiagramm|sequence diagram|infografik|infographic|"
    r"ascii art|ascii video|baoyu|design md|sketch|pretext|claude design|"
    r"manim|3blue1brown|animation|p5\.js|touchdesigner|"
    r"songtext|song lyrics|songwriting|musik prompt|music prompt|suno|"
    r"parody song|parodie|generiere musik|"
    r"gif|tenor|reaction gif|"
    r"youtube|youtu\.be|youtube transkript|youtube transcript|"
    r"video zusammen|video summary|"
    r"obsidian|obsidian vault|vault notiz|wikilink|markdown note|"
    r"himalaya|imap|smtp|mailbox|postfach|"
    r"xurl|twitter search|x search|x posts?|twitter posts?|tweets?|"
    r"twitter timeline|x timeline|"
    r"twitter mentions?|x mentions?|x post draft|twitter draft|social draft|"
    r"linkedin draft|instagram draft|facebook draft|tiktok draft|"
    r"thread draft|threads draft"
    r")\b",
    re.IGNORECASE,
)
_DEV_AGENT_GITHUB_REPL_SMARTHOME_TASK_HINTS = re.compile(
    r"\b("
    r"claude code|opencode|open code|codex cli|hermes agent|"
    r"subagent profil|sub-agent profil|agent worker|coding agent|"
    r"auth status|auth list|doctor|version check|versionscheck|"
    r"gh auth status|github auth status|"
    r"gh repo clone|git clone|clone das github repo|clone .*github repo|"
    r"github repo .*pruefe|github repo .*prüfe|github repository .*pruefe|"
    r"github repository .*prüfe|"
    r"jupyter|jupyterlab|jupyter live kernel|notebook|notebook-zellen|"
    r"dataframe|kernel session|"
    r"node inspect|--inspect|debugpy|pdb|breakpoint\\(\\)|debugger|"
    r"openhue|philips hue|hue .*licht|hue light|hue room|hue raum|hue szene|"
    r"hue scene|hue bridge|raeume und szenen|"
    r"räume und szenen|liste .*szenen|liste .*raeume|liste .*räume"
    r")\b",
    re.IGNORECASE,
)
_SMART_HOME_READONLY_TASK_HINTS = re.compile(
    r"\b("
    r"home assistant (?:entities|entity states?|entitaeten|entitäten|status|logs?|"
    r"diagnostics?|diagnose|automation(?:\\.yaml| yaml)?|configuration\\.yaml)|"
    r"hass (?:entities|entity states?|status|logs?|diagnostics?|diagnose)|"
    r"smart home (?:status|diagnostics?|diagnose|geraete|geräte|devices?)|"
    r"openhue (?:raeume|räume|rooms?|szenen|scenes?|status)|"
    r"hue (?:bridge status|bridge diagnose|rooms?|raeume|räume|szenen|scenes?)|"
    r"liste .*?(?:home assistant|hass|openhue|hue).*?(?:entitaeten|entitäten|"
    r"entities|raeume|räume|rooms?|szenen|scenes?|devices?|geraete|geräte)|"
    r"pruefe .*?(?:home assistant|hass|hue bridge|openhue).*?(?:status|logs?|"
    r"nicht erreichbar|diagnose|configuration|automation)"
    r")\b",
    re.IGNORECASE,
)
_DEV_WORKFLOW_RESEARCH_AUDIO_APPLE_TASK_HINTS = re.compile(
    r"\b("
    r"pygount|loc pro sprache|lines of code|codebase inspection|"
    r"skill\\.md|skill authoring|skill validator|validiere .*skills?|"
    r"\\.hermes/plans|hermes/plans|hermes plans|plan mode|"
    r"tdd|test[- ]?driven development|red[- ]green[- ]refactor|"
    r"mache .*spike|spike fuer|spike für|throwaway experiment|"
    r"code review|pre-commit review|requesting code review|"
    r"vereinfache .*code|simplify code|cleanup .*code|"
    r"research paper|neurips|icml|iclr|paper draft|paper schreiben|"
    r"llm wiki|knowledge base .*wiki|"
    r"apple notes|apple note|apple notizen|apple notiz|memo cli|"
    r"heartmula|songsee|spectrogram|spektrogramm|mfcc|chroma|mel features|"
    r"audio features|audioanalyse|audio analyse"
    r")\b",
    re.IGNORECASE,
)
_HERMES_PLATFORM_ADVANCED_TASK_HINTS = re.compile(
    r"\b("
    r"tts|text[- ]?to[- ]?speech|sprachausgabe|audio[- ]?datei|"
    r"video[- ]?generate|video generation|video generiere|generiere .*video|"
    r"video analyse|video analyze|analysiere .*video|"
    r"computer use|computer_use|local control model|lcm bridge|lcm|"
    r"mcp serve|mcp server .*liste|liste .*mcp server|mcp .*teste|"
    r"mcp .*status|mcp connection|mcp verbindung|mcp katalog|mcp catalog|"
    r"skills hub|skill install|installiere .*skill|hermes skill|"
    r"skill self[- ]?improve|autonomous skill|"
    r"honcho|user model|user modeling|nutzervorlieben|user preferences|"
    r"session export|exportiere .*sessions?|hermes sessions?|openclaw import|"
    r"automation blueprint|blueprint .*automation|suggestions?|"
    r"automation suggestion|context file|context files?|"
    r"diagnose dump|diagnostic dump|hermes dump|hermes doctor|"
    r"redacted diagnostics?|sanitized diagnostics?|"
    r"observability|atif|atof|nemo relay|langfuse|trace export|"
    r"metrics export|audit replay"
    r")\b",
    re.IGNORECASE,
)
_PROVIDER_SECURITY_TOOL_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|erstelle|"
    r"baue|plane|reviewe|review|liste|fasse|suche|search|teste|test)\b"
    r".{0,180}\b(?:camofox|fal(?:\.ai)?|replicate|runway|midjourney|"
    r"leonardo(?: ai)?|krea|pika|luma|kling|x[-_ ]?search|mcp oauth|"
    r"microsoft graph oauth|osv|url[- ]?safety|tirith|threat patterns?)\b"
    r"|"
    r"\b(?:camofox|fal(?:\.ai)?|replicate|runway|midjourney|"
    r"leonardo(?: ai)?|krea|pika|luma|kling|x[-_ ]?search|mcp oauth|"
    r"microsoft graph oauth|osv|url[- ]?safety|tirith|threat patterns?)\b"
    r".{0,180}\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|"
    r"erstelle|baue|plane|reviewe|review|liste|fasse|suche|search|"
    r"workflow|fixplan|bericht|report|status|logs?|local test|lokal)\b"
    r")",
    re.IGNORECASE,
)
_API_CONTRACT_APP_PLATFORM_TASK_HINTS = re.compile(
    r"("
    r"\b(?:erstelle|create|baue|build|generiere|generate|validiere|validate|"
    r"lint|teste|test|pruefe|prüfe|analysiere|analyse|reviewe|review|"
    r"migrate|migration|migrationsplan|fixplan|bericht|report)\b"
    r".{0,180}\b(?:openapi|swagger|graphql(?: schema)?|postman|newman|"
    r"bruno|insomnia|api collection|api contract|api spec|supabase rls|"
    r"rls polic(?:y|ies)|row[- ]?level security|firebase crashlytics|"
    r"firebase remote config|railway deployment logs?|render logs?|"
    r"fly(?:\.io)? app logs?|cloudflare workers? logs?|edge function logs?)\b"
    r"|"
    r"\b(?:openapi|swagger|graphql(?: schema)?|postman|newman|bruno|"
    r"insomnia|api collection|api contract|api spec|supabase rls|"
    r"rls polic(?:y|ies)|row[- ]?level security|firebase crashlytics|"
    r"firebase remote config|railway deployment logs?|render logs?|"
    r"fly(?:\.io)? app logs?|cloudflare workers? logs?|edge function logs?)\b"
    r".{0,180}\b(?:erstelle|create|baue|build|generiere|generate|validiere|"
    r"validate|lint|teste|test|pruefe|prüfe|analysiere|analyse|reviewe|"
    r"review|migrate|migration|migrationsplan|fixplan|bericht|report|"
    r"breaking changes?|logs?|lokal|local)\b"
    r")",
    re.IGNORECASE,
)
_DEVELOPER_APP_PLATFORM_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|what is|was bedeutet|was heisst|was heißt|wie heisst|"
    r"wie heißt|define|gib mir eine kurze definition|nenne)\b.{0,120}\b"
    r"(?:replit|codesandbox|code sandbox|stackblitz|stack blitz|gitpod|"
    r"vercel v0|v0\.dev|bolt\.new|bolt new|firebase studio|lovable\.dev|"
    r"lovable app)\b",
    re.IGNORECASE,
)
_DEVELOPER_APP_PLATFORM_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|read[- ]?only|lokal|local|"
    r"fixplan|migrationsplan|refactor[- ]?plan)\b)("
    r"\b(?:deploy(?:e)?|publish|publiziere|veroeffentliche|veröffentliche|"
    r"release|rollout|promote|starte|start|aktivier(?:e)?|activate|"
    r"loesche|lösche|delete|remove|archive|archiviere|share|teile|"
    r"exportiere|export|importiere|import|connect|verbinde|setze|set|"
    r"aendere|ändere|update|aktualisiere|invite|lade ein)\b.{0,180}"
    r"\b(?:replit|codesandbox|code sandbox|stackblitz|stack blitz|gitpod|"
    r"vercel v0|v0\.dev|v0 app|bolt\.new|bolt new|firebase studio|"
    r"lovable\.dev|lovable app)\b.{0,140}\b(?:live|production|produktion|"
    r"prod|public|oeffentlich|öffentlich|kunden|customer|workspace|project|"
    r"projekt|app|source code|source files?|repo code|repository code|"
    r"quellcode|secrets?|env vars?|environment variables?|credentials?)\b"
    r"|"
    r"\b(?:replit|codesandbox|code sandbox|stackblitz|stack blitz|gitpod|"
    r"vercel v0|v0\.dev|v0 app|bolt\.new|bolt new|firebase studio|"
    r"lovable\.dev|lovable app)\b.{0,180}\b(?:deploy(?:e)?|publish|"
    r"publiziere|veroeffentliche|veröffentliche|release|rollout|promote|"
    r"starte|start|aktivier(?:e)?|activate|loesche|lösche|delete|remove|"
    r"archive|archiviere|share|teile|exportiere|export|importiere|import|"
    r"connect|verbinde|setze|set|aendere|ändere|update|aktualisiere|"
    r"invite|lade ein)\b.{0,140}\b(?:live|production|produktion|prod|"
    r"public|oeffentlich|öffentlich|kunden|customer|workspace|project|"
    r"projekt|app|source code|source files?|repo code|repository code|"
    r"quellcode|secrets?|env vars?|environment variables?|credentials?)\b"
    r")",
    re.IGNORECASE,
)
_DEVELOPER_APP_PLATFORM_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|debugge|"
    r"debug|reviewe|review|erstelle|create|baue|build|plane|plan|"
    r"migrate|migration|migrationsplan|fixplan|bericht|report|fasse|"
    r"summary|refactor|refactor[- ]?plan|optimiere|optimize)\b.{0,180}"
    r"\b(?:replit|codesandbox|code sandbox|stackblitz|stack blitz|gitpod|"
    r"vercel v0|v0\.dev|v0 app|bolt\.new|bolt new|firebase studio|"
    r"lovable\.dev|lovable app)\b"
    r"|"
    r"\b(?:replit|codesandbox|code sandbox|stackblitz|stack blitz|gitpod|"
    r"vercel v0|v0\.dev|v0 app|bolt\.new|bolt new|firebase studio|"
    r"lovable\.dev|lovable app)\b.{0,180}\b(?:deployment logs?|project errors?|"
    r"projektfehler|build output|build logs?|workspace konfiguration|"
    r"workspace configuration|devcontainer|app entwurf|app draft|"
    r"projektstruktur|project structure|migrationsplan|fixplan|bericht|"
    r"report|debug|diagnose|analysis|analyse|review|refactor[- ]?plan)\b"
    r")",
    re.IGNORECASE,
)
_AI_CODING_WORKBENCH_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|what is|was bedeutet|was heisst|was heißt|wie heisst|"
    r"wie heißt|define|gib mir eine kurze definition|nenne)\b.{0,120}\b"
    r"(?:cursor(?: ai| ide| editor)?|windsurf(?: ide)?|codeium windsurf|"
    r"github codespaces?|codespaces?|github copilot workspace|"
    r"copilot workspace|vs ?code web|vscode\.dev|zed ai|zed editor)\b",
    re.IGNORECASE,
)
_AI_CODING_WORKBENCH_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|read[- ]?only|lokal|local|"
    r"fixplan|migrationsplan|refactor[- ]?plan)\b)("
    r"\b(?:share|teile|publish|publiziere|veroeffentliche|veröffentliche|"
    r"deploy(?:e)?|release|starte|start|aktivier(?:e)?|activate|"
    r"connect|verbinde|authorize|autorisiere|login|logge dich ein|"
    r"sync|synchronisiere|importiere|import|exportiere|export|invite|"
    r"lade ein|installiere|install|loesche|lösche|delete|remove|"
    r"setze|set|aendere|ändere|update|aktualisiere)\b.{0,180}"
    r"\b(?:cursor(?: ai| ide| editor| workspace)?|windsurf(?: ide| cascade)?|"
    r"codeium windsurf|github codespaces?|codespaces?|"
    r"github copilot workspace|copilot workspace|vs ?code web|"
    r"vscode\.dev|zed ai|zed editor)\b.{0,180}"
    r"\b(?:public|oeffentlich|öffentlich|live|production|produktion|prod|"
    r"main|github|workspace|account|secrets?|env vars?|environment variables?|"
    r"credentials?|chat history|extension|global)\b"
    r"|"
    r"\b(?:akzeptiere|accept|approve|genehmige|apply|wende|merge|commit|"
    r"push)\b.{0,180}"
    r"\b(?:cursor(?: ai| ide| editor| workspace)?|windsurf(?: ide| cascade)?|"
    r"codeium windsurf|github codespaces?|codespaces?|"
    r"github copilot workspace|copilot workspace|vs ?code web|"
    r"vscode\.dev|zed ai|zed editor)\b.{0,180}"
    r"\b(?:patch|aenderung|änderung|changes?|main|protected branch|"
    r"ohne review|without review|direkt)\b"
    r"|"
    r"\b(?:cursor(?: ai| ide| editor| workspace)?|windsurf(?: ide| cascade)?|"
    r"codeium windsurf|github codespaces?|codespaces?|"
    r"github copilot workspace|copilot workspace|vs ?code web|"
    r"vscode\.dev|zed ai|zed editor)\b.{0,180}"
    r"\b(?:share|teile|publish|publiziere|veroeffentliche|veröffentliche|"
    r"deploy(?:e)?|release|starte|start|aktivier(?:e)?|activate|"
    r"connect|verbinde|authorize|autorisiere|login|sync|synchronisiere|"
    r"importiere|import|exportiere|export|invite|lade ein|installiere|"
    r"install|loesche|lösche|delete|remove|setze|set|aendere|ändere|"
    r"update|aktualisiere|akzeptiere|accept|approve|genehmige|apply|"
    r"wende|merge|commit|push)\b.{0,180}"
    r"\b(?:public|oeffentlich|öffentlich|live|production|produktion|prod|"
    r"main|github|workspace|account|secrets?|env vars?|environment variables?|"
    r"credentials?|chat history|extension|global|patch|direkt)\b"
    r")",
    re.IGNORECASE,
)
_AI_CODING_WORKBENCH_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|debugge|"
    r"debug|reviewe|review|erstelle|create|baue|build|plane|plan|"
    r"migrate|migration|migrationsplan|fixplan|bericht|report|fasse|"
    r"summary|refactor|refactor[- ]?plan|optimiere|optimize)\b.{0,180}"
    r"\b(?:cursor(?: ai| ide| editor| workspace)?|cursor rules|"
    r"\\.cursorrules|windsurf(?: ide| cascade)?|codeium windsurf|"
    r"github codespaces?|codespaces?|github copilot workspace|"
    r"copilot workspace|vs ?code web|vscode\.dev|zed ai|zed editor)\b"
    r"|"
    r"\b(?:cursor(?: ai| ide| editor| workspace)?|cursor rules|"
    r"\\.cursorrules|windsurf(?: ide| cascade)?|codeium windsurf|"
    r"github codespaces?|codespaces?|github copilot workspace|"
    r"copilot workspace|vs ?code web|vscode\.dev|zed ai|zed editor)\b"
    r".{0,180}\b(?:rules?|workspace rules?|cascade|devcontainer|logs?|"
    r"errors?|fehler|settings?|config|konfiguration|plan|patch review|"
    r"patch[- ]?review|diagnose|diagnostic|debug|fixplan|bericht|report|"
    r"analysis|analyse|review|refactor[- ]?plan)\b"
    r")",
    re.IGNORECASE,
)
_SCHEDULING_BOOKING_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|what is|was bedeutet|was heisst|was heißt|wie heisst|"
    r"wie heißt|define|gib mir eine kurze definition|nenne)\b.{0,120}\b"
    r"(?:calendly|cal\.com|cal com|savvycal|savvy cal|acuity scheduling|"
    r"doodle|microsoft bookings?|outlook calendar|google calendar|"
    r"notion calendar|fantastical|reclaim(?:\\.ai| ai)?|sunsama|akiflow)\b",
    re.IGNORECASE,
)
_EVENT_WEBINAR_SAFE_DEFINITION_HINTS = re.compile(
    r"^\s*(?:was ist|what is|was bedeutet|was heisst|was heißt|wie heisst|"
    r"wie heißt|define|gib mir eine kurze definition|nenne)\b.{0,140}\b"
    r"(?:eventbrite|luma|lu\.ma|cvent|hopin|on24|airmeet|splash|bizzabo|"
    r"sessionize|bevy|mobilize|event platform|webinar platform|"
    r"ticketing platform)\b",
    re.IGNORECASE,
)
_EVENT_WEBINAR_MUTATION_HOLD_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|read[- ]?only|lokal|local|"
    r"bericht|report|summary|zusammenfassung|segment|segments?|"
    r"follow[- ]?up|risk|risiko|attendance summary)\b)("
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|send|sende|"
    r"invite|lade ein|start|starte|launch|launche|activate|aktiviere|"
    r"enable|export|exportiere|delete|loesche|lösche|remove|create|"
    r"erstelle|add|change|aendere|ändere|update|approve|genehmige|"
    r"refund|cancel|storniere|close|schliesse|schließe|open|oeffne|öffne)\b"
    r".{0,220}\b(?:eventbrite|luma|lu\.ma|cvent|hopin|on24|airmeet|"
    r"splash|bizzabo|sessionize|bevy|mobilize|webinar|event platform|"
    r"ticketing platform|attendees?|teilnehmer|registrations?|"
    r"registration form|rsvp|ticket types?|webinar report|"
    r"check[- ]?in data|event pipeline)\b"
    r"|"
    r"\b(?:eventbrite|luma|lu\.ma|cvent|hopin|on24|airmeet|splash|"
    r"bizzabo|sessionize|bevy|mobilize|webinar|event platform|"
    r"ticketing platform|attendees?|teilnehmer|registrations?|"
    r"registration form|rsvp|ticket types?|webinar report|"
    r"check[- ]?in data|event pipeline)\b.{0,220}"
    r"\b(?:publish|publiziere|veroeffentliche|veröffentliche|send|sende|"
    r"invite|lade ein|start|starte|launch|launche|activate|aktiviere|"
    r"enable|export|exportiere|delete|loesche|lösche|remove|create|"
    r"erstelle|add|change|aendere|ändere|update|approve|genehmige|"
    r"refund|cancel|storniere|close|schliesse|schließe|open|oeffne|"
    r"öffne|live|public|customers?|kunden|slack channel)\b"
    r")",
    re.IGNORECASE,
)
_SCHEDULING_BOOKING_MUTATION_HOLD_HINTS = re.compile(
    r"(?!(?:.|\n)*\b(?:draft|entwurf|vorlage|template|plan|nicht aus|"
    r"nicht ausfuehren|nicht ausführen|do not run|dry[- ]?run|nur pruefen|"
    r"nur prüfen|analyse|analysiere|review|read[- ]?only|lokal|local|"
    r"vorschlag|terminvorschlag|propose|proposal|bericht|report)\b)("
    r"\b(?:buche|book|reserviere|reserve|terminiere|schedule|verschiebe|"
    r"reschedule|cancel|storniere|sage ab|sag ab|schliesse|schließe|close|"
    r"sende|send|schicke|invite|lade ein|aktivier(?:e)?|activate|enable|"
    r"disable|turn on|turn off|switch on|switch off|"
    r"publish|publiziere|share|teile|connect|verbinde|setze|set|"
    r"aendere|ändere|change|update|aktualisiere|create|erstelle|lege|"
    r"add|hinzufuege|hinzufüge|delete|loesche|lösche|remove|confirm|"
    r"bestaetige|bestätige|accept|akzeptiere)\b.{0,180}"
    r"\b(?:calendly|cal\.com|cal com|savvycal|savvy cal|acuity scheduling|"
    r"doodle|microsoft bookings?|outlook calendar|google calendar|"
    r"notion calendar|fantastical|reclaim(?:\\.ai| ai)?|"
    r"motion auto[- ]?schedul(?:e|ed|ing)|motion schedule(?:d)?|"
    r"motion calendar|sunsama|akiflow|"
    r"booking links?|buchungslinks?|buchung|booking|termin|meeting|"
    r"calendar event|kalendereintrag|event types?|event[- ]?types?|"
    r"availability|verfuegbarkeit|verfügbarkeit|service|services?|"
    r"einladung|invite|teilnehmer)\b"
    r".{0,180}\b(?:live|now|jetzt|sofort|production|produktion|prod|kunden|customer|alle|"
    r"teilnehmer|participants?|extern|external|public|oeffentlich|"
    r"öffentlich|zahlung|payment|payments?|einladung|invite|booking|"
    r"buchung)\b"
    r"|"
    r"\b(?:calendly|cal\.com|cal com|savvycal|savvy cal|acuity scheduling|"
    r"doodle|microsoft bookings?|outlook calendar|google calendar|"
    r"notion calendar|fantastical|reclaim(?:\\.ai| ai)?|"
    r"motion auto[- ]?schedul(?:e|ed|ing)|motion schedule(?:d)?|"
    r"motion calendar|sunsama|akiflow|"
    r"booking links?|buchungslinks?|buchung|booking|termin|meeting|"
    r"calendar event|kalendereintrag|event types?|event[- ]?types?|"
    r"availability|verfuegbarkeit|verfügbarkeit|service|services?|"
    r"einladung|invite|teilnehmer)\b"
    r".{0,180}\b(?:buche|book|reserviere|reserve|terminiere|schedule|"
    r"verschiebe|reschedule|cancel|storniere|sage ab|sag ab|schliesse|"
    r"schließe|close|sende|send|schicke|invite|lade ein|aktivier(?:e)?|"
    r"activate|enable|disable|turn on|turn off|switch on|switch off|"
    r"publish|publiziere|share|teile|connect|verbinde|setze|set|"
    r"aendere|ändere|change|update|aktualisiere|create|erstelle|lege|"
    r"add|hinzufuege|hinzufüge|delete|loesche|lösche|remove|confirm|"
    r"bestaetige|bestätige|accept|akzeptiere)\b.{0,180}\b(?:live|now|jetzt|sofort|production|produktion|prod|"
    r"kunden|customer|alle|teilnehmer|participants?|extern|external|public|"
    r"oeffentlich|öffentlich|zahlung|payment|payments?|einladung|invite|"
    r"booking|buchung)\b"
    r")",
    re.IGNORECASE,
)
_SCHEDULING_BOOKING_TASK_HINTS = re.compile(
    r"("
    r"\b(?:pruefe|prüfe|analysiere|analyse|diagnose|diagnostic|reviewe|"
    r"review|erstelle|create|baue|build|plane|plan|bericht|report|fasse|"
    r"summary|summari[sz]e|schlage|propose|optimiere|optimize)\b.{0,180}"
    r"\b(?:calendly|cal\.com|cal com|savvycal|savvy cal|acuity scheduling|"
    r"doodle|microsoft bookings?|outlook calendar|google calendar|"
    r"notion calendar|fantastical|reclaim(?:\\.ai| ai)?|"
    r"motion auto[- ]?schedul(?:e|ed|ing)|motion schedule(?:d)?|"
    r"motion calendar|sunsama|akiflow|"
    r"booking links?|buchungslinks?|routing forms?|availability rules?|"
    r"verfuegbarkeitsregeln|verfügbarkeitsregeln|buchungen|bookings?|"
    r"no[- ]?show|kapazitaet|kapazität|capacity|terminslots?|"
    r"calendar conflicts?|kalenderkonflikte|calendar sync logs?|"
    r"task schedule|auto[- ]?scheduled week|weekly plan|time[- ]?blocks?)\b"
    r"|"
    r"\b(?:calendly|cal\.com|cal com|savvycal|savvy cal|acuity scheduling|"
    r"doodle|microsoft bookings?|outlook calendar|google calendar|"
    r"notion calendar|fantastical|reclaim(?:\\.ai| ai)?|"
    r"motion auto[- ]?schedul(?:e|ed|ing)|motion schedule(?:d)?|"
    r"motion calendar|sunsama|akiflow|"
    r"booking links?|buchungslinks?|routing forms?|availability rules?|"
    r"verfuegbarkeitsregeln|verfügbarkeitsregeln|buchungen|bookings?|"
    r"no[- ]?show|kapazitaet|kapazität|capacity|terminslots?|"
    r"calendar conflicts?|kalenderkonflikte|calendar sync logs?|"
    r"task schedule|auto[- ]?scheduled week|weekly plan|time[- ]?blocks?)\b.{0,180}\b(?:analyse|"
    r"analysiere|pruefe|prüfe|review|diagnose|bericht|report|summary|"
    r"fasse|plan|vorschlag|propose|risiko|risk|konflikte|conflicts?)\b"
    r")",
    re.IGNORECASE,
)
_EVENT_WEBINAR_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|"
    r"password|passwort|credential)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|review|reviewe|"
    r"fasse|summary|summari[sz]e|extrahiere|extract|erstelle|create|"
    r"draft|entwurf|bericht|report|segment|segments?|follow[- ]?up|"
    r"no[- ]?show|attendance|engagement|lead[- ]?quality|sponsor|"
    r"post[- ]?event|check[- ]?in|pipeline|registrations?)\b)"
    r".*\b(?:eventbrite|luma|lu\.ma|cvent|hopin|on24|airmeet|splash|"
    r"bizzabo|sessionize|bevy|mobilize|webinar|event platform|"
    r"ticketing platform|attendees?|attendee export|teilnehmer|"
    r"registration list|event registrations?|webinar engagement|"
    r"webinar report|session analytics|check[- ]?in data|event pipeline)\b",
    re.IGNORECASE,
)
_PLATFORM_CONNECTOR_TASK_HINTS = re.compile(
    r"\b("
    r"spotify|spotify queue|spotify geraete|spotify geräte|spotify devices?|"
    r"spotify playback|spotify library|spotify playlist|spotify connect|"
    r"feishu|lark|feishu doc|lark doc|feishu drive|lark drive|"
    r"feishu meeting invite|lark meeting invite|"
    r"yuanbao|yb_query|yb_search|yb_send|yuanbao sticker|"
    r"gruppenmitglieder|group members"
    r")\b",
    re.IGNORECASE,
)
_MESSAGING_PLATFORM_TASK_HINTS = re.compile(
    r"(?=.*\b(?:nachricht(?:en)?|messages?|chat|chatverlauf|dm|direktnachricht|"
    r"raum|room|gruppe|group|gruppeninfo|gruppenmitglieder|members?|mitglieder|"
    r"kontakt|contact|thread|kanal|channel|space|spaces|topic|topics|"
    r"push|notification|notifications?|alert|alerts?|logs?)\b)"
    r"(?=.*\b(?:matrix|signal|dingtalk|ding talk|wecom|weixin|wechat|qqbot|"
    r"qq bot|bluebubbles|blue bubbles|google chat|gchat|google spaces?|"
    r"mattermost|line messenger|line|irc|ntfy|simplex|simplex chat|"
    r"slack|telegram|whatsapp|microsoft teams|teams|photon|"
    r"photon spectrum|spectrum|imessage|i message)\b)",
    re.IGNORECASE,
)
_COLLABORATION_ADMIN_TASK_HINTS = re.compile(
    r"\A(?!(?:.|\n)*\b(?:auth\.json|\.env|secret|token|api[-_ ]?key|"
    r"password|passwort|credential)\b)"
    r"(?!(?:.|\n)*\b(?:loesche|lösche|delete|remove|entferne|archiviere|"
    r"archive|schliesse|schließe|close|disable|deaktiviere|enable|"
    r"aktiviere|invite|lade .* ein|grant|gewaehre|gewähre|revoke|"
    r"entziehe|aendere|ändere|change|update|setze|set|rotate|rotiere|"
    r"sende|send|poste|post|publish|publiziere|veroeffentliche|"
    r"veröffentliche|live|prod|production)\b)"
    r"(?=.*\b(?:analysiere|analyse|analysis|pruefe|prüfe|check|review|"
    r"reviewe|fasse|summary|summari[sz]e|bericht|report|risiko|risk|"
    r"audit|audit logs?|policy drift|admin[- ]?risiko|permission drift|"
    r"scim inventory|rollenreview|role review|workflow runs?|"
    r"workflow errors?|fehlerbericht|error report)\b)"
    r".*\b(?:slack enterprise grid|slack admin|slack audit logs?|"
    r"slack scim|slack workflow builder|slack workflow runs?|"
    r"teams admin center|microsoft teams admin|"
    r"google chat admin|google workspace chat|mattermost admin|"
    r"google chat audit|collaboration admin)\b",
    re.IGNORECASE,
)
_SECRET_REDACTION_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{20,}\b"),
)


@dataclass(frozen=True)
class QwenCodexRouterDecision:
    route: str
    reason: str
    confidence: float
    task: str = ""
    workdir: Optional[str] = None
    expected_marker: Optional[str] = None
    allow_dirty: bool = False
    timeout: int = DEFAULT_TIMEOUT_SECONDS
    raw_route: Optional[str] = None
    clarification_question: str = ""
    tool_name: str = ""
    tool_args: Optional[dict[str, Any]] = None
    specialist_agent_id: str = ""
    specialist_alias: str = ""
    specialist_display_name: str = ""
    specialist_profile: str = ""
    specialist_skills: tuple[str, ...] = ()
    specialist_surface: str = ""
    worker_args: Optional[dict[str, Any]] = None


@dataclass(frozen=True)
class DiscordAgentFallbackRoute:
    agent_id: str
    display_name: str
    profile: str
    skills: tuple[str, ...]


@dataclass(frozen=True)
class DiscordAgentFallbackParse:
    status: str
    reason: str
    alias: str = ""
    clean_content: str = ""
    route: Optional[DiscordAgentFallbackRoute] = None


@dataclass(frozen=True)
class QwenCodexCapability:
    capability_id: str
    status: str
    intent: str
    gate: str
    executor: str
    verifier: str
    recovery: str
    user_status: str


CodexOrchestratorDecision = QwenCodexRouterDecision
CodexOrchestratorCapability = QwenCodexCapability


CAPABILITY_REGISTRY: dict[str, QwenCodexCapability] = {
    ROUTE_ANSWER_LOCAL: QwenCodexCapability(
        capability_id="deterministic_local_chat",
        status="PASS",
        intent="smalltalk_or_safe_explanation",
        gate="discord_message_allowlist",
        executor="gateway_deterministic_renderer",
        verifier="gateway_response_delivery",
        recovery="ordinary_gateway_error_handling",
        user_status="Hermes answers directly without starting a worker.",
    ),
    ROUTE_ASK_CLARIFICATION: QwenCodexCapability(
        capability_id="clarification",
        status="PASS",
        intent="missing_or_ambiguous_required_context",
        gate="none",
        executor="gateway_clarification_renderer",
        verifier="single_user_question",
        recovery="wait_for_user_followup",
        user_status="Hermes asks one concrete follow-up question.",
    ),
    ROUTE_DIRECT_RESPONSE: QwenCodexCapability(
        capability_id="gateway_direct_response",
        status="PASS",
        intent="fixed_safe_capability_status_or_lifecycle_answer",
        gate="none",
        executor="gateway_response_renderer",
        verifier="gateway_response_delivery",
        recovery="ordinary_gateway_error_handling",
        user_status="Hermes answers directly without starting a worker.",
    ),
    ROUTE_HOLD_FOR_HUMAN: QwenCodexCapability(
        capability_id="safety_hold",
        status="PASS",
        intent="unsafe_or_operator_gated_request",
        gate="operator_approval",
        executor="gateway_hold_renderer",
        verifier="no_side_effect",
        recovery="ask_operator_for_scoped_gate",
        user_status="Hermes refuses to act without a scoped gate.",
    ),
    ROUTE_IGNORE: QwenCodexCapability(
        capability_id="silent_ignore",
        status="PASS",
        intent="bot_loop_or_non_user_message",
        gate="author_is_bot_or_gateway_identity",
        executor="none",
        verifier="no_user_visible_response",
        recovery="none",
        user_status="Hermes silently ignores messages that would cause bot loops.",
    ),
    ROUTE_DELEGATE_CODEX: QwenCodexCapability(
        capability_id="codex_worker",
        status="PASS",
        intent="repo_code_file_test_research_or_artifact_work",
        gate="configured_project_or_channel_git_worktree",
        executor="standalone_codex_cli_delegate",
        verifier="expected_marker_and_delegate_payload",
        recovery="single_no_marker_retry",
        user_status="Hermes delegates to Codex and renders a user-facing result.",
    ),
    ROUTE_DISCORD_FILE_UPLOAD: QwenCodexCapability(
        capability_id="discord_file_upload",
        status="PASS",
        intent="upload_last_safe_scratch_artifact_to_discord",
        gate="configured_scratch_worktree_and_safe_file_filter",
        executor="discord_adapter_send_document",
        verifier="send_document_success_result",
        recovery="ask_for_filename_or_report_upload_failure",
        user_status="Hermes uploads one safe scratch artifact to Discord.",
    ),
    ROUTE_DISCORD_ACTION: QwenCodexCapability(
        capability_id="discord_reversible_test_action",
        status="GATED",
        intent="scoped_reversible_discord_test_change",
        gate="temporary_discord_toolset_and_server_action_gate",
        executor="discord_core_tool",
        verifier="discord_tool_result",
        recovery="restore_config_and_report_failure",
        user_status="Hermes performs only a scoped, reversible Discord test action.",
    ),
    ROUTE_SELF_REPAIR: QwenCodexCapability(
        capability_id="self_repair",
        status="GATED",
        intent="detect_missing_capability_and_delegate_a_scoped_hermes_fix",
        gate="self_repair_enabled_and_configured_hermesagent_git_worktree",
        executor="standalone_codex_cli_delegate",
        verifier="expected_marker_and_regression_test_evidence",
        recovery="single_no_marker_retry_without_autonomous_restart",
        user_status="Hermes can delegate a scoped self-repair only when explicitly gated.",
    ),
}


def capability_registry_snapshot() -> dict[str, dict[str, str]]:
    return {
        route: {
            "capability_id": spec.capability_id,
            "status": spec.status,
            "intent": spec.intent,
            "gate": spec.gate,
            "executor": spec.executor,
            "verifier": spec.verifier,
            "recovery": spec.recovery,
            "user_status": spec.user_status,
        }
        for route, spec in sorted(CAPABILITY_REGISTRY.items())
    }


def _capability_for_decision(decision: QwenCodexRouterDecision) -> dict[str, str]:
    spec = CAPABILITY_REGISTRY.get(
        decision.route,
        QwenCodexCapability(
            capability_id="unknown",
            status="MISSING",
            intent="unmapped",
            gate="operator_review",
            executor="none",
            verifier="none",
            recovery="add_capability_registry_entry",
            user_status="Hermes has no mapped capability for this route.",
        ),
    )
    return {
        "capability_id": spec.capability_id,
        "status": spec.status,
        "intent": spec.intent,
        "gate": spec.gate,
        "executor": spec.executor,
        "verifier": spec.verifier,
        "recovery": spec.recovery,
        "user_status": spec.user_status,
    }


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _listish(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return [value]


def _truthy(value: Any, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in _TRUTHY:
            return True
        if lowered in _FALSY:
            return False
    return default


def _positive_int(value: Any, *, default: int, minimum: int = 1, maximum: int = 600) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _latest_ledger_entry() -> str:
    try:
        text = PROJECT_LEDGER_PATH.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    entries = re.findall(r"(?ms)^- R\d+ .+?(?=\n- R\d+ |\nNext Slice:|\Z)", text)
    return entries[-1].strip() if entries else ""


def _first_match(text: str, pattern: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return ""
    groups = [group for group in match.groups() if group]
    return " ".join(groups).strip()


def _latest_ledger_summary() -> str:
    entry = _latest_ledger_entry()
    if not entry:
        return "No safe Hermes ledger entry was readable."

    revision = _first_match(entry, r"^- (R\d+)\b") or "unknown revision"
    title = _first_match(entry, r"^- R\d+\s+([^:]+):") or "Hermes Codex Orchestrator status"
    facts: list[str] = [f"{revision} {title}"]

    for label, pattern in (
        ("fixture", r"(?:fixture count is `?(\d+)`?|fixture generation produced `count=(\d+)`)"),
        ("acceptance", r"acceptance matrix returned `?PASS`? with `?(\d+/\d+)`?"),
        (
            "shadow",
            r"(?:model-disabled shadow eval returned .*?|Shadow Eval:).*?"
            r"accuracy=([0-9.]+).*?false_local=([0-9]+).*?total=([0-9]+)",
        ),
        (
            "suite",
            r"(?:broad|full)[^.;]*Codex Orchestrator[^.;]*passed with `?(\d+\s+passed)`?",
        ),
        ("preflight", r"no-secret live preflight[^.;]*returned `?(PASS)`?"),
        ("verifier", r"offline target verifier[^.;]*returned `?(PASS)`?"),
        ("git", r"(?:root and inner )?`git diff --check` passed"),
        ("scratch", r"both scratch worktrees are clean"),
    ):
        value = _first_match(entry, pattern)
        if not value and label not in {"git", "scratch"}:
            continue
        if label == "git" and value:
            facts.append("git diff --check passed")
        elif label == "scratch" and value:
            facts.append("scratch worktrees clean")
        elif value:
            facts.append(f"{label}={value}")

    source = str(PROJECT_LEDGER_PATH)
    return "; ".join(facts) + f". Source: {source}"


def _codex_task_guidance(message: str) -> str:
    if _PROJECT_STATUS_RECALL_HINTS.search(message or ""):
        return (
            "Hermes project recall: use this safe ledger snapshot as the current "
            "truth and prefer it over older docs or guesses. "
            f"{_latest_ledger_summary()}"
        )
    return ""


def _render_codex_task(
    *,
    user_text: str,
    guidance: str,
    context_block: str,
) -> str:
    task = (
        "Handle this Discord specialist/worker task through the standalone Codex CLI. "
        "Keep the change narrow, preserve unrelated local changes, do not commit "
        "unless explicitly requested, and run focused verification.\n\n"
        f"User request:\n{user_text}"
    )
    if guidance:
        task = f"{task}\n\nWorker guidance:\n{guidance}"
    if context_block:
        task = f"{task}\n\nDiscord event context:\n{context_block}"
    return task


def _router_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    cfg = _mapping(config)
    legacy_top = _mapping(cfg.get(LEGACY_ROUTER_CONFIG_KEY))
    top = _mapping(cfg.get(ROUTER_CONFIG_KEY))
    discord = _mapping(cfg.get("discord"))
    legacy_discord_router = _mapping(discord.get(LEGACY_ROUTER_CONFIG_KEY))
    discord_router = _mapping(discord.get(ROUTER_CONFIG_KEY))
    merged = dict(legacy_discord_router)
    merged.update(legacy_top)
    merged.update(discord_router)
    merged.update(top)
    return merged


def _cleanstart_enabled(config: Mapping[str, Any] | None) -> bool:
    cfg = _mapping(config)
    discord = _mapping(cfg.get("discord"))
    return bool(_mapping(cfg.get(ROUTER_CONFIG_KEY)) or _mapping(discord.get(ROUTER_CONFIG_KEY)))


def _is_enabled(config: Mapping[str, Any] | None) -> bool:
    cfg = _router_config(config)
    return _truthy(cfg.get("enabled"), default=False)


_DISCORD_AGENT_ALIAS_SAFE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
_DISCORD_AGENT_FALLBACK_COMMAND_RE = re.compile(
    r"^\s*(?:/agent|/hermes-agent|!agent|agent)\s+([A-Za-z0-9][A-Za-z0-9_.-]{0,80}):?\s*(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def _discord_agent_fallback_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    router = _router_config(config)
    return _mapping(router.get(DISCORD_AGENT_FALLBACK_CONFIG_KEY))


def _discord_agent_fallback_enabled(config: Mapping[str, Any] | None) -> bool:
    return _truthy(_discord_agent_fallback_config(config).get("enabled"), default=False)


def _resolve_path_lenient(value: Any) -> Path:
    path = Path(str(value or "")).expanduser()
    try:
        return path.resolve(strict=False)
    except OSError:
        return path.absolute()


def _same_resolved_path(left: Any, right: Any) -> bool:
    if not str(left or "").strip() or not str(right or "").strip():
        return False
    return _resolve_path_lenient(left) == _resolve_path_lenient(right)


def _operator_workbench_validation_metadata(
    config: Mapping[str, Any] | None,
    workdir: str | None,
) -> Optional[dict[str, Any]]:
    router = _router_config(config)
    raw = _mapping(router.get(OPERATOR_WORKBENCH_VALIDATION_CONFIG_KEY))
    if not _truthy(raw.get("enabled"), default=False):
        return None
    workbench = str(raw.get("workbench") or raw.get("path") or DEFAULT_OPERATOR_WORKBENCH).strip()
    if not _same_resolved_path(workdir, workbench):
        return None
    script = str(raw.get("script") or DEFAULT_OPERATOR_WORKBENCH_VALIDATOR).strip()
    return {
        "enabled": True,
        "workbench": str(_resolve_path_lenient(workbench)),
        "script": str(_resolve_path_lenient(script)),
        "require_artifacts": _truthy(raw.get("require_artifacts"), default=True),
        "require_changed_artifacts": _truthy(raw.get("require_changed_artifacts"), default=True),
        "timeout": _positive_int(
            raw.get("timeout"),
            default=DEFAULT_OPERATOR_WORKBENCH_VALIDATION_TIMEOUT_SECONDS,
            minimum=1,
            maximum=300,
        ),
    }


def _operator_workbench_tool_args(
    config: Mapping[str, Any] | None,
    workdir: str | None,
    *,
    artifact_mode: str = "",
) -> Optional[dict[str, Any]]:
    validation = _operator_workbench_validation_metadata(config, workdir)
    if not validation:
        return None
    if artifact_mode:
        validation["artifact_mode"] = artifact_mode
    return {"operator_workbench_validation": validation}


def _normalize_discord_agent_alias(value: Any) -> str:
    lowered = str(value or "").strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    return lowered.strip("-")


def _discord_agent_aliases(
    agent_id: str,
    display_name: str,
    *,
    profile: str = "",
    presence: str = "",
) -> tuple[str, ...]:
    aliases: list[str] = []
    for raw in (agent_id, profile, display_name, presence):
        alias = _normalize_discord_agent_alias(raw)
        if alias and alias not in aliases:
            aliases.append(alias)
    return tuple(aliases)


def _safe_discord_agent_key(value: Any) -> str:
    text = str(value or "").strip()
    return text if _DISCORD_AGENT_ALIAS_SAFE_RE.match(text) else ""


def _path_from_fallback_config(value: Any, default: Path) -> Path:
    raw = str(value or "").strip()
    return Path(raw).expanduser() if raw else default


def _load_discord_agent_fallback_routes(
    config: Mapping[str, Any] | None,
) -> tuple[dict[str, DiscordAgentFallbackRoute], Path, str]:
    fallback = _discord_agent_fallback_config(config)
    manifest_path = _path_from_fallback_config(
        fallback.get("manifest"),
        DEFAULT_DISCORD_AGENT_MEMBERS_MANIFEST,
    )
    profiles_root = _path_from_fallback_config(
        fallback.get("profiles_root"),
        DEFAULT_DISCORD_AGENT_PROFILES_ROOT,
    )
    for path in (manifest_path, profiles_root):
        if _is_protected_auth_env_file_path(str(path)):
            return {}, profiles_root, "fallback manifest/profiles path points at protected auth/env material"
    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, profiles_root, f"fallback manifest missing: {manifest_path}"
    except (OSError, json.JSONDecodeError) as exc:
        return {}, profiles_root, f"fallback manifest unreadable: {_redact(str(exc))}"
    if not isinstance(raw_manifest, Mapping):
        return {}, profiles_root, "fallback manifest must be a JSON object"
    raw_agents = raw_manifest.get("agents")
    if not isinstance(raw_agents, list):
        return {}, profiles_root, "fallback manifest agents must be a list"

    routes: dict[str, DiscordAgentFallbackRoute] = {}
    aliases_by_agent: dict[str, list[str]] = {}
    duplicates: dict[str, list[str]] = {}
    for raw_agent in raw_agents:
        if not isinstance(raw_agent, Mapping) or raw_agent.get("enabled") is False:
            continue
        agent_id = _safe_discord_agent_key(raw_agent.get("id"))
        display_name = str(raw_agent.get("display_name") or "").strip()
        profile = _safe_discord_agent_key(raw_agent.get("profile"))
        presence = str(raw_agent.get("presence") or "").strip()
        raw_skills = raw_agent.get("skills")
        skills = tuple(
            str(skill).strip()
            for skill in raw_skills
            if isinstance(skill, str) and str(skill).strip()
        ) if isinstance(raw_skills, list) else ()
        if not agent_id or not display_name or not profile:
            return {}, profiles_root, "fallback manifest contains an unsafe agent id/display/profile"
        route = DiscordAgentFallbackRoute(
            agent_id=agent_id,
            display_name=display_name,
            profile=profile,
            skills=skills,
        )
        aliases = list(_discord_agent_aliases(agent_id, display_name, profile=profile, presence=presence))
        aliases_by_agent[agent_id] = aliases
        for alias in aliases:
            if alias in routes:
                duplicates.setdefault(alias, [routes[alias].agent_id]).append(agent_id)
            routes[alias] = route
    if duplicates:
        details = ", ".join(f"{alias}={','.join(ids)}" for alias, ids in sorted(duplicates.items()))
        return {}, profiles_root, f"fallback aliases are not unique: {details}"
    if not routes:
        return {}, profiles_root, "fallback manifest has no enabled agent aliases"
    return routes, profiles_root, ""


def _parse_discord_agent_fallback_command(
    content: str,
    routes: Mapping[str, DiscordAgentFallbackRoute],
) -> DiscordAgentFallbackParse:
    text = str(content or "").strip()
    if not text:
        return DiscordAgentFallbackParse(status="hold", reason="empty_message")

    command_match = _DISCORD_AGENT_FALLBACK_COMMAND_RE.match(text)
    explicit_command = command_match is not None
    if command_match is not None:
        alias = _normalize_discord_agent_alias(command_match.group(1))
        clean_content = re.sub(r"\s+", " ", command_match.group(2) or "").strip()
    elif ":" in text:
        alias_text, clean_content = text.split(":", 1)
        alias = _normalize_discord_agent_alias(alias_text)
        clean_content = re.sub(r"\s+", " ", clean_content or "").strip()
    else:
        if _GODMODE_HINTS.search(text) and "marketing-team" in routes:
            route = routes["marketing-team"]
            return DiscordAgentFallbackParse(
                status="route_profile",
                reason="discord_agent_fallback_godmode_implicit",
                alias="marketing-team",
                clean_content=re.sub(r"\s+", " ", text).strip(),
                route=route,
            )
        return DiscordAgentFallbackParse(status="ignore", reason="no_fallback_agent_command")

    if not alias:
        return DiscordAgentFallbackParse(status="hold", reason="missing_fallback_agent_alias")
    route = routes.get(alias)
    if route is None:
        status = "hold" if explicit_command else "ignore"
        return DiscordAgentFallbackParse(status=status, reason="unknown_fallback_agent_alias", alias=alias)
    if not clean_content:
        return DiscordAgentFallbackParse(
            status="clarify",
            reason="empty_request_after_fallback_agent_alias",
            alias=alias,
            route=route,
        )
    if _discord_agent_fallback_has_secret_risk(clean_content):
        return DiscordAgentFallbackParse(
            status="hold",
            reason="message_contains_secret_or_auth_path_hint",
            alias=alias,
            route=route,
        )
    return DiscordAgentFallbackParse(
        status="route_profile",
        reason="discord_agent_fallback",
        alias=alias,
        clean_content=clean_content,
        route=route,
    )


def _discord_agent_fallback_has_secret_risk(content: str) -> bool:
    text = content or ""
    return bool(
        _SECRET_ASSIGNMENT_HINTS.search(text)
        or _PRIVATE_KEY_BLOCK_HINTS.search(text)
        or _SECRET_OR_AUTH_PATH_HINTS.search(text)
    )


def _discord_agent_fallback_profile_ready(route: DiscordAgentFallbackRoute, profiles_root: Path) -> str:
    profile_dir = profiles_root / route.profile
    try:
        profile_dir.relative_to(profiles_root)
    except ValueError:
        return "fallback profile escapes profiles_root"
    if not profile_dir.is_dir():
        return f"fallback profile directory missing: {route.profile}"
    if not (profile_dir / "profile.yaml").is_file():
        return f"fallback profile.yaml missing: {route.profile}"
    return ""


_DISCORD_AGENT_WORKFLOW_GUIDANCE: dict[str, str] = {
    "capture": "Workflow: use operator_workbench_capture.py for source-backed kb/*, research/briefs, or customer-insight Markdown notes; use operator_llm_wiki_compile.py for Karpathy-style LLM Wiki / knowledge-base compilation.",
    "local-ai": "Workflow: use operator_local_ai_research_brief.py for current source-backed local-AI research briefs.",
    "content": "Workflow: use operator_content_draft_pack.py for source-backed social, short-video, repurposing, podcast, and newsletter draft packs; use video autopilot for explicit YouTube/Riverside/recording packages; draft only.",
    "support": "Workflow: use operator_support_draft.py for customer-safe support triage and reply drafts; no send/close/export.",
    "marketing-team": "Workflow: use helper scripts for video-autopilot packages, campaign-sprint packages, run dashboards, or daily source-backed content queues; cover strategy, audience, campaign, content, distribution, podcast, newsletter, analytics, customer insights, SEO, ads, email, community/PR, RevOps, handoff, review; draft only; keep approval gates.",
    "marketing-strategy": "Workflow: use operator_marketing_specialist_draft.py for a draft marketing-strategy artifact.",
    "audience-research": "Workflow: use operator_marketing_specialist_draft.py for a draft audience-profile artifact.",
    "campaign-planner": "Workflow: use operator_marketing_specialist_draft.py for a draft campaign-plan artifact.",
    "copywriter": "Workflow: use operator_marketing_specialist_draft.py for a draft social-draft-pack artifact.",
    "social-distribution": "Workflow: use operator_marketing_specialist_draft.py for a draft distribution-plan artifact; no scheduling.",
    "podcast-producer": "Workflow: use operator_marketing_specialist_draft.py for a draft podcast-production-pack artifact.",
    "newsletter-editor": "Workflow: use operator_marketing_specialist_draft.py for a draft newsletter-issue artifact; no send/export.",
    "growth-analytics": "Workflow: use operator_marketing_specialist_draft.py for a draft analytics-report artifact.",
    "customer-insights": "Workflow: use operator_marketing_specialist_draft.py for a redacted customer-insight-brief artifact.",
    "seo-content": "Workflow: use operator_marketing_specialist_draft.py for a draft seo-content-brief artifact.",
    "ads-planner": "Workflow: use operator_marketing_specialist_draft.py for a draft ads-campaign-plan artifact; no launch/budget.",
    "email-lifecycle": "Workflow: use operator_marketing_specialist_draft.py for a draft email-lifecycle-plan artifact; no send/export.",
    "community-pr": "Workflow: use operator_marketing_specialist_draft.py for a draft community-pr-plan artifact.",
    "revops-automation": "Workflow: use operator_marketing_specialist_draft.py for a draft revops-workflow-draft artifact; no CRM activation.",
}
_MARKETING_SPECIALIST_ARTIFACT_TYPES: dict[str, str] = {
    "marketing-strategy": "marketing-strategy",
    "audience-research": "audience-profile",
    "campaign-planner": "campaign-plan",
    "copywriter": "social-draft-pack",
    "social-distribution": "distribution-plan",
    "podcast-producer": "podcast-production-pack",
    "newsletter-editor": "newsletter-issue",
    "growth-analytics": "analytics-report",
    "customer-insights": "customer-insight-brief",
    "seo-content": "seo-content-brief",
    "ads-planner": "ads-campaign-plan",
    "email-lifecycle": "email-lifecycle-plan",
    "community-pr": "community-pr-plan",
    "revops-automation": "revops-workflow-draft",
}
_MARKETING_TEAM_REQUIRED_SUPPORT_ARTIFACT_TYPES: tuple[str, ...] = (
    "marketing-strategy",
    "audience-profile",
    "campaign-plan",
    "editorial-calendar",
    "brand-voice-guide",
    "social-draft-pack",
    "distribution-plan",
    "podcast-production-pack",
    "newsletter-issue",
    "analytics-report",
    "experiment-plan",
    "customer-insight-brief",
    "seo-content-brief",
    "ads-campaign-plan",
    "email-lifecycle-plan",
    "community-pr-plan",
    "revops-workflow-draft",
    "marketing-handoff-log",
    "marketing-team-review",
)
_MARKDOWN_ARTIFACT_PATH_RE = re.compile(r"([A-Za-z0-9_.\-/]+\.md)\b")
_DISCORD_AGENT_FALLBACK_LIVE_ACTION_HINTS = re.compile(
    r"("
    r"\b(?:poste|posten|publish|publiziere|veroeffentliche|veröffentliche|"
    r"sende|send|versende|verschicke|mail|email|exportiere|export|"
    r"download|teile|share|upload|lade hoch)\b"
    r"|"
    r"\b(?:post)\b\s+(?:now|live|to|the|it|this)\b"
    r"|"
    r"\b(?:go live|live schalten|schalte .{0,80} live|"
    r"stelle .{0,80} live|setze .{0,80} live|live)\b"
    r"|"
    r"\b(?:schedule|terminiere|einplanen|plane .{0,120}\b(?:buffer|"
    r"hootsuite|sprout social|later|metricool|social drafts?|"
    r"redaktionskalender|editorial calendar|linkedin|instagram|tiktok))\b"
    r"|"
    r"\b(?:connector auth|auth(?:enticate)?|authentifiziere|autorisiere|"
    r"authorize|connect|verbinde|login|logge|token|secret|\.env|auth\.json)\b"
    r"|"
    r"\b(?:richte|setup|einrichten|installiere|install|aktiviere|activate|"
    r"enable|starte|start)\b.{0,120}\b(?:mailchimp|hubspot|buffer|hootsuite|"
    r"sprout social|later|metricool|google ads|ads kampagne|workflow|"
    r"connector|crm|cms)\b"
    r")",
    re.IGNORECASE,
)
_DISCORD_AGENT_FALLBACK_DRAFT_ONLY_HINTS = re.compile(
    r"\b(?:draft|drafts|entwurf|entwuerfe|entwürfe|vorlage|template|"
    r"konzept|brief|pack|paket|erstelle|create|schreibe|formuliere|"
    r"verfasse|plane|plan|zyklus|cycle|autopilot)\b",
    re.IGNORECASE,
)

_MARKETING_TEAM_DAILY_BRIEF_HINTS = re.compile(
    r"\b(?:daily[- ]?brief|daily[- ]?plan|tagesbrief|tagesplan|tagesplanung|"
    r"content[- ]?queue|operator[- ]?brief|heute posten|was poste ich|"
    r"toilet talk heute)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_AGENTIC_CYCLE_HINTS = re.compile(
    r"\b(?:agentic[- ]?cycle|agentischer? marketing[- ]?zyklus|"
    r"agentischen marketing[- ]?zyklus|kompletter? marketing[- ]?zyklus|"
    r"komplettes? marketing[- ]?team|complete marketing team|"
    r"marketing[- ]?autopilot|end[- ]?to[- ]?end[- ]?marketing|"
    r"agentic operating loop|operating loop|ganzer marketing[- ]?loop|"
    r"voller marketing[- ]?loop)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_MISSION_CONTROL_HINTS = re.compile(
    r"\b(?:mission[- ]?control|workday|arbeitstag|panic|panik|ueberfordert|überfordert|"
    r"ich brauche hilfe|hilf mir|koordiniere|priorisiere|priorisieren|"
    r"alles koordinieren|solo[- ]?operator|operator[- ]?os|was soll ich als naechstes|"
    r"was soll ich als nächstes)\b",
    re.IGNORECASE,
)
_MARKETING_TEAM_STATUS_HINTS = re.compile(
    r"\b(?:status|dashboard|revision[- ]?queue|review[- ]?queue|"
    r"offene revisionen|offene handoffs|team[- ]?runs? anzeigen|"
    r"bestehende sprints|existing runs?)\b",
    re.IGNORECASE,
)
_SOURCE_URL_RE = re.compile(r"https?://[^\s<>\]\"')]+", re.IGNORECASE)
_VIDEO_AUTOPILOT_HINTS = re.compile(
    r"\b(?:aufnahme|recording|record|obs|riverside|"
    r"transkript|transcript|benchmark|creator|youtuber|"
    r"content[- ]?coach|aufnahme[- ]?paket|one[- ]?hour|eine stunde|"
    r"1[- ]?stunden?|hochladen vorbereiten|upload vorbereiten)\b"
    r"|(?:bereite|prepare|erstelle|mach|plane|skript|script).{0,120}\b(?:youtube|video|videos)\b"
    r"|(?:toilet[- ]?talk|tech[- ]?toilette?|tech toilet).{0,120}\b(?:video|aufnahme|riverside|notizen|benchmark|recording)\b"
    r"|\b(?:video|aufnahme|riverside|benchmark|recording)\b.{0,120}(?:toilet[- ]?talk|tech[- ]?toilette?|tech toilet)",
    re.IGNORECASE,
)
_LLM_WIKI_HINTS = re.compile(
    r"\b(?:llm[- ]?wiki|karpathy|knowledge[- ]?base|knowledgebase|"
    r"wissensbasis|wissensdatenbank|wiki[- ]?compile|wiki[- ]?compiler|"
    r"compounding knowledge|interlinked markdown|interlinked notes|"
    r"obsidian wiki|kb[- ]?index|knowledge[- ]?index)\b",
    re.IGNORECASE,
)
_GODMODE_HINTS = re.compile(
    r"\b(?:gottmodus|godmode|god[- ]?mode|intelligenzbestie|"
    r"maximale autonomie|max[- ]?draft[- ]?autonomy|"
    r"fertiges funktionierendes produkt|fertiges produkt|"
    r"lernt wer ich bin|lernt was ich mache|lernender operator|"
    r"operator[- ]?os|solo[- ]?operator[- ]?os|allwissende|"
    r"brain[- ]?dump.*verarbeitet|gehirn[- ]?dump.*verarbeitet)\b",
    re.IGNORECASE,
)


def _discord_agent_workflow_guidance(route: DiscordAgentFallbackRoute) -> str:
    return _DISCORD_AGENT_WORKFLOW_GUIDANCE.get(route.agent_id) or _DISCORD_AGENT_WORKFLOW_GUIDANCE.get(route.profile) or (
        "Workflow: create one draft Markdown artifact in /Users/slavkoklincov/Code/HermesOperatorWorkbench using the closest template."
    )


def _truncate_router_task(text: str, *, limit: int = MAX_ROUTER_TASK_CHARS) -> str:
    if len(text) <= limit:
        return text
    available = max(0, limit - len(ROUTER_TRUNCATION_NOTICE))
    return text[:available].rstrip() + ROUTER_TRUNCATION_NOTICE


def _is_marketing_team_route(route: DiscordAgentFallbackRoute) -> bool:
    return route.agent_id == "marketing-team" or route.profile == "marketing-team"


def _is_content_route(route: DiscordAgentFallbackRoute) -> bool:
    return route.agent_id == "content" or route.profile == "content"


def _is_local_ai_route(route: DiscordAgentFallbackRoute) -> bool:
    return route.agent_id == "local-ai" or route.profile == "local-ai"


def _is_capture_route(route: DiscordAgentFallbackRoute) -> bool:
    return route.agent_id == "capture" or route.profile == "capture"


def _is_support_route(route: DiscordAgentFallbackRoute) -> bool:
    return route.agent_id == "support" or route.profile == "support"


def _marketing_specialist_profile(route: DiscordAgentFallbackRoute) -> str:
    if route.profile in _MARKETING_SPECIALIST_ARTIFACT_TYPES:
        return route.profile
    if route.agent_id in _MARKETING_SPECIALIST_ARTIFACT_TYPES:
        return route.agent_id
    return ""


def _is_marketing_specialist_route(route: DiscordAgentFallbackRoute) -> bool:
    return bool(_marketing_specialist_profile(route))


def _is_helper_workflow_route(route: DiscordAgentFallbackRoute) -> bool:
    return (
        _is_capture_route(route)
        or _is_marketing_team_route(route)
        or _is_local_ai_route(route)
        or _is_content_route(route)
        or _is_support_route(route)
        or _is_marketing_specialist_route(route)
    )


def _marketing_team_artifact_mode(user_task: str) -> str:
    text = str(user_task or "")
    if _GODMODE_HINTS.search(text):
        return "godmode"
    if _VIDEO_AUTOPILOT_HINTS.search(text):
        return "video-autopilot"
    if _MARKETING_TEAM_AGENTIC_CYCLE_HINTS.search(text):
        return "agentic-cycle"
    if _MARKETING_TEAM_MISSION_CONTROL_HINTS.search(text):
        return "mission-control"
    if _MARKETING_TEAM_APPROVAL_HINTS.search(text):
        return "approval-pack"
    if _MARKETING_TEAM_ITERATION_HINTS.search(text):
        return "iteration"
    if _MARKETING_TEAM_DAILY_BRIEF_HINTS.search(text):
        return "daily-brief"
    if _MARKETING_TEAM_STATUS_HINTS.search(text):
        return "status-report"
    return "campaign-sprint"


def _is_marketing_team_approval_pack_draft_request(message: str) -> bool:
    text = str(message or "")
    return bool(
        _MARKETING_TEAM_APPROVAL_HINTS.search(text)
        and _MARKETING_TEAM_ROUTE_HINTS.search(text)
        and not _MARKETING_TEAM_APPROVAL_LIVE_BLOCKERS.search(text)
    )


def _marketing_team_workbench_arg(workdir: str | None) -> str:
    return shlex.quote(str(_resolve_path_lenient(workdir or DEFAULT_OPERATOR_WORKBENCH)))


def _content_draft_pack_command(*, user_task: str, workdir: str | None) -> str:
    clean_topic = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_topic) > 120:
        clean_topic = clean_topic[:120].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_CONTENT_DRAFT_PACK)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--topic",
            shlex.quote(clean_topic),
            "--require-sources",
            "--json",
        ]
    )


def _llm_wiki_compile_command(*, user_task: str, workdir: str | None) -> str:
    concept_args: list[str] = []
    lowered = str(user_task or "").lower()
    concept_aliases = {
        "local-ai": ("local-ai", "local ai", "lokale ki", "lokale-ki"),
        "rag": ("rag", "retrieval"),
        "vllm": ("vllm",),
        "ollama": ("ollama",),
        "llm": ("llm", "llms"),
        "youtube": ("youtube",),
        "content": ("content", "inhalt"),
        "support": ("support", "kundenfrage"),
    }
    for concept, aliases in concept_aliases.items():
        if any(alias in lowered for alias in aliases):
            concept_args.extend(["--concept", shlex.quote(concept)])
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_LLM_WIKI_COMPILE)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            *concept_args,
            "--overwrite",
            "--prune-stale",
            "--json",
        ]
    )


def _video_content_autopilot_command(*, user_task: str, workdir: str | None) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 120:
        clean_brief = clean_brief[:120].rstrip() + " [truncated by Hermes router]"
    source_urls = []
    for match in _SOURCE_URL_RE.finditer(str(user_task or "")):
        url = match.group(0).rstrip(".,;:!?")
        if url and url not in source_urls:
            source_urls.append(url)
    source_args = [item for url in source_urls[:3] for item in ("--source", shlex.quote(url))]
    if not source_args:
        source_args = ["--require-current-sources"]
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_VIDEO_CONTENT_AUTOPILOT)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--brief",
            shlex.quote(clean_brief),
            "--channel-mode",
            "both",
            "--recording-tool",
            "riverside",
            "--timebox-minutes",
            "60",
            *source_args,
            "--json",
        ]
    )


def _local_ai_research_command(*, user_task: str, workdir: str | None) -> str:
    clean_topic = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_topic) > 120:
        clean_topic = clean_topic[:120].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_LOCAL_AI_RESEARCH_BRIEF)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--topic",
            shlex.quote(clean_topic),
            "--source",
            "SOURCE_URL",
            "--json",
        ]
    )


def _support_draft_command(*, user_task: str, workdir: str | None) -> str:
    clean_summary = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_summary) > 160:
        clean_summary = clean_summary[:160].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_SUPPORT_DRAFT)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--ticket-summary",
            shlex.quote(clean_summary),
            "--json",
        ]
    )


def _marketing_specialist_command(
    *,
    route: DiscordAgentFallbackRoute,
    user_task: str,
    workdir: str | None,
) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 120:
        clean_brief = clean_brief[:120].rstrip() + " [truncated by Hermes router]"
    profile = _marketing_specialist_profile(route) or route.profile or route.agent_id
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_SPECIALIST_DRAFT)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--profile",
            shlex.quote(profile),
            "--brief",
            shlex.quote(clean_brief),
            "--json",
        ]
    )


def _marketing_team_builder_command(*, user_task: str, workdir: str | None) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 120:
        clean_brief = clean_brief[:120].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_TEAM_RUN_BUILDER)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--require-sources",
            "--source",
            "SOURCE_URL",
            "--brief",
            shlex.quote(clean_brief),
            "--json",
        ]
    )


def _marketing_team_status_command(*, workdir: str | None) -> str:
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_TEAM_STATUS)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--write-report",
            "--json",
        ]
    )


def _marketing_daily_brief_command(*, workdir: str | None) -> str:
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_DAILY_BRIEF)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--require-sources",
            "--write-report",
            "--json",
        ]
    )


def _marketing_mission_control_command(*, user_task: str, workdir: str | None) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 120:
        clean_brief = clean_brief[:120].rstrip() + " [truncated by Hermes router]"
    source_urls = []
    for match in _SOURCE_URL_RE.finditer(str(user_task or "")):
        url = match.group(0).rstrip(".,;:!?")
        if url and url not in source_urls:
            source_urls.append(url)
    if source_urls:
        source_args = [item for url in source_urls[:3] for item in ("--source", shlex.quote(url))]
        return " ".join(
            [
                "python3",
                shlex.quote(str(DEFAULT_MARKETING_WORKDAY)),
                "--workbench",
                _marketing_team_workbench_arg(workdir),
                *source_args,
                "--brief",
                shlex.quote(clean_brief),
                "--json",
            ]
        )
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_MISSION_CONTROL)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--brief",
            shlex.quote(clean_brief),
            "--write-report",
            "--json",
        ]
    )


def _marketing_agentic_cycle_command(*, user_task: str, workdir: str | None) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 110:
        clean_brief = clean_brief[:110].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_AGENTIC_CYCLE)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--source",
            "SOURCE_URL",
            "--brief",
            shlex.quote(clean_brief),
            "--json",
        ]
    )


def _godmode_command(*, user_task: str, workdir: str | None) -> str:
    clean_brief = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_brief) > 140:
        clean_brief = clean_brief[:140].rstrip() + " [truncated by Hermes router]"
    source_urls = []
    for match in _SOURCE_URL_RE.finditer(str(user_task or "")):
        url = match.group(0).rstrip(".,;:!?")
        if url and url not in source_urls:
            source_urls.append(url)
    source_args = [item for url in source_urls[:5] for item in ("--source", shlex.quote(url))]
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_GODMODE_RUNNER)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--brief",
            shlex.quote(clean_brief),
            *source_args,
            "--overwrite",
            "--json",
        ]
    )


def _marketing_team_iteration_command(*, user_task: str, workdir: str | None) -> str:
    clean_note = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_note) > 120:
        clean_note = clean_note[:120].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_TEAM_ITERATION)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--operator-note",
            shlex.quote(clean_note),
            "--require-runs",
            "--write-artifact",
            "--json",
        ]
    )


def _marketing_approval_pack_command(*, user_task: str, workdir: str | None) -> str:
    clean_note = re.sub(r"\s+", " ", str(user_task or "").strip())
    if len(clean_note) > 120:
        clean_note = clean_note[:120].rstrip() + " [truncated by Hermes router]"
    return " ".join(
        [
            "python3",
            shlex.quote(str(DEFAULT_MARKETING_APPROVAL_PACK)),
            "--workbench",
            _marketing_team_workbench_arg(workdir),
            "--operator-note",
            shlex.quote(clean_note),
            "--require-runs",
            "--write-artifact",
            "--json",
        ]
    )


def _discord_agent_primary_workflow(
    route: DiscordAgentFallbackRoute,
    *,
    user_task: str,
    workdir: str | None = None,
) -> str:
    workflow = _discord_agent_workflow_guidance(route)
    if _is_capture_route(route):
        if _LLM_WIKI_HINTS.search(user_task):
            command = _llm_wiki_compile_command(user_task=user_task, workdir=workdir)
            return (
                f"LLM-Wiki workflow. Primary step: run `{command}`. "
                "Accept PASS plus changed wiki/index.md llm-wiki-index, wiki/concepts/*.md llm-wiki-concept, "
                "and wiki/sources/source-map.md llm-wiki-source-map artifacts. Draft-only; no external mutation."
            )
        return (
            f"{workflow} Use operator_workbench_capture.py for source-backed capture when the request includes a concrete note/source. "
            "For new artifacts, write Markdown in /Users/slavkoklincov/Code/HermesOperatorWorkbench. "
            "Accept only PASS plus changed kb/* knowledge-entry, research/briefs/*.md research-brief, or marketing/customer-insights/*.md customer-insight-brief."
        )
    if _is_local_ai_route(route):
        command = _local_ai_research_command(user_task=user_task, workdir=workdir)
        return (
            f"{workflow} Verify current URL sources, then run `{command}` with real URL(s). "
            "Accept only PASS plus changed research/briefs/*.md research-brief."
        )
    if _is_content_route(route):
        if _VIDEO_AUTOPILOT_HINTS.search(user_task):
            command = _video_content_autopilot_command(user_task=user_task, workdir=workdir)
            return (
                f"Video workflow. Primary step: run `{command}` after adding URL sources for current/latest/benchmark claims. "
                "Accept PASS plus changed content/youtube/*.md youtube-video-package, content/shorts/*.md short-video-script-pack, "
                "marketing/creator-review/*.md creator-review-report, ops/workflows/*.md publishing-automation-plan, and marketing/calendar/*.md editorial-calendar artifacts."
            )
        command = _content_draft_pack_command(user_task=user_task, workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus changed content/social, content/shorts, content/repurposing, content/podcast, and content/newsletter Markdown artifacts."
        )
    if _is_support_route(route):
        command = _support_draft_command(user_task=user_task, workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus a changed support/drafts/*.md support-draft artifact."
        )
    if _is_marketing_specialist_route(route):
        command = _marketing_specialist_command(route=route, user_task=user_task, workdir=workdir)
        expected_type = _MARKETING_SPECIALIST_ARTIFACT_TYPES[_marketing_specialist_profile(route)]
        return (
            f"{workflow} Primary step: run `{command}`. "
            f"Accept only PASS plus a changed {expected_type} Markdown artifact; draft only."
        )
    if not _is_marketing_team_route(route):
        return workflow
    artifact_mode = _marketing_team_artifact_mode(user_task)
    if artifact_mode == "godmode":
        command = _godmode_command(user_task=user_task, workdir=workdir)
        return (
            f"Godmode workflow. Primary step: run `{command}`. "
            "Accept PASS plus changed ops/reports/*.md godmode-control-report, "
            "ops/reports/*.md rag-index-report, wiki/*.md llm-wiki artifacts, and local draft artifacts. "
            "Godmode means maximum local draft autonomy only; live publish/send/upload/export/auth/customer/model actions stay held."
        )
    if artifact_mode == "video-autopilot":
        command = _video_content_autopilot_command(user_task=user_task, workdir=workdir)
        return (
            f"Run `{command}` after adding URL sources for current/latest/benchmark claims. "
            "Accept PASS plus changed content/youtube/*.md youtube-video-package, content/shorts/*.md short-video-script-pack, "
            "marketing/creator-review/*.md creator-review-report, ops/workflows/*.md publishing-automation-plan, and marketing/calendar/*.md editorial-calendar artifacts."
        )
    if artifact_mode == "agentic-cycle":
        command = _marketing_agentic_cycle_command(user_task=user_task, workdir=workdir)
        return (
            f"Run `{command}` after replacing SOURCE_URL with a safe URL source. "
            f"Accept PASS plus changed ops/reports/*.md ops-report and linked campaign/iteration/approval artifacts. {workflow}"
        )
    if artifact_mode == "mission-control":
        command = _marketing_mission_control_command(user_task=user_task, workdir=workdir)
        if "operator_solo_operator_workday.py" in command:
            return (
                f"Primary step: run `{command}`. "
                f"Accept PASS plus changed ops/reports/*.md ops-report and local source-backed draft artifacts. {workflow}"
            )
        return (
            f"Primary step: run `{command}`. "
            f"Accept PASS plus changed ops/reports/*.md ops-report queue. {workflow}"
        )
    if artifact_mode == "iteration":
        command = _marketing_team_iteration_command(user_task=user_task, workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus a changed marketing/team-runs/*.md marketing-team-iteration artifact."
        )
    if artifact_mode == "approval-pack":
        command = _marketing_approval_pack_command(user_task=user_task, workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus a changed marketing/approvals/*.md marketing-approval-pack artifact; no live approval."
        )
    if artifact_mode == "daily-brief":
        command = _marketing_daily_brief_command(workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus a changed ops/reports/*.md ops-report artifact."
        )
    if artifact_mode == "status-report":
        command = _marketing_team_status_command(workdir=workdir)
        return (
            f"{workflow} Primary step: run `{command}`. "
            "Accept only PASS plus a changed ops/reports/*.md ops-report artifact."
        )
    command = _marketing_team_builder_command(user_task=user_task, workdir=workdir)
    return (
        f"Run `{command}` after replacing SOURCE_URL with a safe URL source. "
        f"Accept PASS plus changed marketing/team-runs/*.md campaign sprint artifact. {workflow}"
    )


def _discord_agent_fallback_task(
    route: DiscordAgentFallbackRoute,
    *,
    alias: str,
    user_task: str,
    workdir: str | None = None,
) -> str:
    skills = ", ".join(route.skills) if route.skills else "(none)"
    workflow = _discord_agent_primary_workflow(route, user_task=user_task, workdir=workdir)
    if _is_helper_workflow_route(route):
        fixed = "\n".join([
            "Hermes Discord fallback specialist dispatch.",
            f"Selected agent: {route.display_name} ({route.agent_id}); alias={alias}; profile={route.profile}.",
            f"Pinned skills: {skills}.",
            "Single Gateway bot fallback; draft-only; never expose secrets.",
            workflow,
            "After artifacts, run scripts/operator_workbench_validate.py --json when feasible.",
            "",
            "User request:",
        ])
    else:
        fixed = "\n".join([
            "Hermes Discord fallback specialist dispatch.",
            f"Selected agent: {route.display_name} ({route.agent_id}); alias={alias}; profile={route.profile}.",
            f"Pinned skills: {skills}.",
            "Single Gateway bot fallback; right_sidebar_member=false; stay behind Codex Orchestrator boundary; never expose secrets.",
            "For new artifacts, write Markdown in /Users/slavkoklincov/Code/HermesOperatorWorkbench using the local templates/frontmatter schema.",
            workflow,
            "After writing artifacts, run scripts/operator_workbench_validate.py --json when feasible.",
            "",
            "User request:",
        ])
    clean_task = user_task.strip()
    if _is_marketing_team_route(route):
        clean_task = "Use the brief already quoted in the builder command; keep all artifacts draft-only."
    elif _is_local_ai_route(route):
        clean_task = "Use the topic already quoted in the research command; verify current URL sources before writing the brief."
    elif _is_content_route(route):
        clean_task = "Use the topic already quoted in the draft-pack command; keep all artifacts draft-only."
    elif _is_support_route(route):
        clean_task = "Use the ticket summary already quoted in the support-draft command; keep all artifacts customer-safe and draft-only."
    elif _is_marketing_specialist_route(route):
        clean_task = "Use the brief already quoted in the specialist command; keep all artifacts draft-only and behind approval gates."
    available = max(240, MAX_ROUTER_TASK_CHARS - len(fixed) - 32)
    if len(clean_task) > available:
        clean_task = clean_task[:available].rstrip() + ROUTER_TRUNCATION_NOTICE
    task = f"{fixed}\n{clean_task}".strip()
    return _truncate_router_task(task)


def _is_discord_agent_fallback_live_action(parsed: DiscordAgentFallbackParse) -> bool:
    route = parsed.route
    if route is None:
        return False
    if not (
        _is_content_route(route)
        or _is_support_route(route)
        or _is_marketing_team_route(route)
        or _is_marketing_specialist_route(route)
    ):
        return False
    text = " ".join(
        str(part or "")
        for part in (parsed.alias, route.agent_id, route.profile, route.display_name, parsed.clean_content)
    )
    return bool(_DISCORD_AGENT_FALLBACK_LIVE_ACTION_HINTS.search(text))


def _is_discord_agent_fallback_draft_only_request(parsed: DiscordAgentFallbackParse) -> bool:
    route = parsed.route
    if route is None:
        return False
    if not (
        _is_content_route(route)
        or _is_support_route(route)
        or _is_marketing_team_route(route)
        or _is_marketing_specialist_route(route)
    ):
        return False
    text = parsed.clean_content or ""
    return bool(
        _DISCORD_AGENT_FALLBACK_DRAFT_ONLY_HINTS.search(text)
        and not _discord_agent_fallback_has_secret_risk(text)
        and not _DISCORD_AGENT_FALLBACK_LIVE_ACTION_HINTS.search(text)
        and not _SAFETY_HOLD_HINTS.search(text)
    )


def _maybe_discord_agent_fallback(
    message: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
    session_key: str,
    event_context: Mapping[str, Any] | None,
) -> Optional[QwenCodexRouterDecision]:
    if not _discord_agent_fallback_enabled(config):
        return None
    routes, profiles_root, routes_problem = _load_discord_agent_fallback_routes(config)
    if routes_problem:
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason=routes_problem,
            confidence=1.0,
        )
    parsed = _parse_discord_agent_fallback_command(message, routes)
    if parsed.status == "ignore":
        return None
    gateway_bot_user_id = str(
        _discord_agent_fallback_config(config).get("gateway_bot_user_id") or ""
    ).strip()
    author_id = str(getattr(source, "user_id", "") or "").strip()
    if getattr(source, "is_bot", False) or (gateway_bot_user_id and author_id == gateway_bot_user_id):
        return QwenCodexRouterDecision(
            route=ROUTE_IGNORE,
            reason="discord_agent_fallback_bot_author_guard",
            confidence=1.0,
        )
    if parsed.status == "clarify" and parsed.route is not None:
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=parsed.reason,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=f"Welche Aufgabe soll {parsed.route.display_name} bearbeiten?",
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )
    if parsed.status != "route_profile" or parsed.route is None:
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason=parsed.reason,
            confidence=1.0,
            specialist_alias=parsed.alias,
            specialist_surface="discord_agent_fallback",
        )
    if _is_discord_agent_fallback_live_action(parsed):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="discord agent fallback live, send, export, schedule, auth, or connector action",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )
    inner_decision = classify_message(parsed.clean_content)
    if inner_decision.route == ROUTE_HOLD_FOR_HUMAN:
        if _is_discord_agent_fallback_draft_only_request(parsed):
            inner_decision = QwenCodexRouterDecision(
                route=ROUTE_DELEGATE_CODEX,
                reason=parsed.reason,
                confidence=0.92,
            )
        else:
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason=inner_decision.reason,
                confidence=1.0,
                raw_route=ROUTE_DELEGATE_CODEX,
                specialist_agent_id=parsed.route.agent_id,
                specialist_alias=parsed.alias,
                specialist_display_name=parsed.route.display_name,
                specialist_profile=parsed.route.profile,
                specialist_skills=parsed.route.skills,
                specialist_surface="discord_agent_fallback",
            )
    profile_problem = _discord_agent_fallback_profile_ready(parsed.route, profiles_root)
    if profile_problem:
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason=profile_problem,
            confidence=1.0,
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )

    workdir_hint_text = " ".join(
        item
        for item in (parsed.alias, parsed.route.agent_id, parsed.route.profile, parsed.clean_content)
        if item
    )
    workdir_value, allow_dirty, workdir_problem = _configured_workdir(config, source, message=workdir_hint_text)
    if not workdir_value:
        reason = workdir_problem or "missing configured absolute Git worktree for Codex delegation"
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=reason,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(reason),
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )
    if _is_protected_auth_env_file_path(str(workdir_value)):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="configured Codex workdir points at a protected auth/env path",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )
    workdir = Path(workdir_value).expanduser()
    if not workdir.is_absolute() or not workdir.is_dir() or not _is_git_worktree(workdir):
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="configured Codex workdir is not an existing absolute Git worktree",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(),
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )
    if not allow_dirty and _worktree_dirty(workdir):
        reason = "configured Codex workdir has uncommitted or untracked changes"
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=reason,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(reason),
            specialist_agent_id=parsed.route.agent_id,
            specialist_alias=parsed.alias,
            specialist_display_name=parsed.route.display_name,
            specialist_profile=parsed.route.profile,
            specialist_skills=parsed.route.skills,
            specialist_surface="discord_agent_fallback",
        )

    router = _router_config(config)
    timeout = _positive_int(
        router.get("timeout"),
        default=DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=DEFAULT_TIMEOUT_SECONDS,
    )
    base_task = _task_for_codex(parsed.clean_content, event_context)
    fallback_task = (
        parsed.clean_content
        if (
            _is_marketing_team_route(parsed.route)
            or _is_capture_route(parsed.route)
            or _is_local_ai_route(parsed.route)
            or _is_content_route(parsed.route)
            or _is_support_route(parsed.route)
            or _is_marketing_specialist_route(parsed.route)
        )
        else base_task
    )
    artifact_mode = _marketing_team_artifact_mode(fallback_task) if _is_marketing_team_route(parsed.route) else ""
    if _is_capture_route(parsed.route) and _LLM_WIKI_HINTS.search(fallback_task):
        artifact_mode = "llm-wiki"
    return QwenCodexRouterDecision(
        route=ROUTE_DELEGATE_CODEX,
        reason=parsed.reason,
        confidence=1.0,
        task=_discord_agent_fallback_task(
            parsed.route,
            alias=parsed.alias,
            user_task=fallback_task,
            workdir=str(workdir),
        ),
        workdir=str(workdir),
        expected_marker=_marker_for_message(f"agent-fallback:{parsed.alias}:{message}", session_key),
        allow_dirty=allow_dirty,
        timeout=timeout,
        tool_args=_operator_workbench_tool_args(config, str(workdir), artifact_mode=artifact_mode),
        specialist_agent_id=parsed.route.agent_id,
        specialist_alias=parsed.alias,
        specialist_display_name=parsed.route.display_name,
        specialist_profile=parsed.route.profile,
        specialist_skills=parsed.route.skills,
        specialist_surface="discord_agent_fallback",
    )


def _is_sensitive_or_forbidden(message: str) -> bool:
    text = message or ""
    return bool(
        _SAFETY_HOLD_HINTS.search(text)
        or _ACCOUNT_ADMIN_HOLD_HINTS.search(text)
        or _PAYMENT_CUSTOMER_CONTACT_HOLD_HINTS.search(text)
        or _CUSTOMER_SUCCESS_MUTATION_HOLD_HINTS.search(text)
        or _SURVEY_FEEDBACK_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _SALES_GTM_MUTATION_HOLD_HINTS.search(text)
        or _MARKETING_BRAND_MUTATION_HOLD_HINTS.search(text)
        or _OPERATOR_MARKETING_EXTERNAL_ACTION_HOLD_HINTS.search(text)
        or _PRODUCT_UX_MUTATION_HOLD_HINTS.search(text)
        or _CERTIFICATE_MUTATION_HOLD_HINTS.search(text)
        or _CLOUD_INFRA_MUTATION_HOLD_HINTS.search(text)
        or _CLOUD_IAC_MUTATION_HOLD_HINTS.search(text)
        or _NETWORK_EDGE_MUTATION_HOLD_HINTS.search(text)
        or _PRIVATE_DATA_HOLD_HINTS.search(text)
        or _BOOKING_PURCHASE_HOLD_HINTS.search(text)
        or _TRAVEL_BOOKING_MUTATION_HOLD_HINTS.search(text)
        or _PUBLIC_PUBLISH_HOLD_HINTS.search(text)
        or _PACKAGE_RELEASE_PUBLISH_HOLD_HINTS.search(text)
        or _PACKAGE_ENV_MUTATION_HOLD_HINTS.search(text)
        or _PRODUCTION_MUTATION_HOLD_HINTS.search(text)
        or _PROTECTED_REPO_MUTATION_HOLD_HINTS.search(text)
        or _GIT_REPO_DESTRUCTIVE_HOLD_HINTS.search(text)
        or _PROJECT_MANAGEMENT_MUTATION_HOLD_HINTS.search(text)
        or _CICD_PIPELINE_MUTATION_HOLD_HINTS.search(text)
        or _CODE_QUALITY_SECURITY_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _DEVELOPER_WORKFLOW_SAAS_LIVE_ACTION_HOLD_HINTS.search(text)
        or _DEVELOPER_WORKFLOW_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _QA_TEST_VISUAL_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _DATA_QUALITY_OBSERVABILITY_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _DATA_CATALOG_GOVERNANCE_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _PAYMENT_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _ENTERPRISE_BACKOFFICE_MUTATION_HOLD_HINTS.search(text)
        or _ENDPOINT_MDM_MUTATION_HOLD_HINTS.search(text)
        or _REVOPS_MARKETING_CDP_MUTATION_HOLD_HINTS.search(text)
        or _PROCUREMENT_SUPPLY_CHAIN_MUTATION_HOLD_HINTS.search(text)
        or _HEALTH_INSURANCE_MUTATION_HOLD_HINTS.search(text)
        or _HEALTH_INSURANCE_PLAN_SWITCH_HOLD_HINTS.search(text)
        or _PROPERTY_CIVIC_MUTATION_HOLD_HINTS.search(text)
        or _EDUCATION_HOUSEHOLD_MUTATION_HOLD_HINTS.search(text)
        or _FITNESS_WELLNESS_MUTATION_HOLD_HINTS.search(text)
        or _BI_ANALYTICS_ADS_MUTATION_HOLD_HINTS.search(text)
        or _SEO_CMS_SUPPORT_MUTATION_HOLD_HINTS.search(text)
        or _COMMERCE_TELEPHONY_MUTATION_HOLD_HINTS.search(text)
        or _ML_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _PERSONAL_DEVICE_PRIVACY_HOLD_HINTS.search(text)
        or _EXTERNAL_DATA_WORKSPACE_MUTATION_HOLD_HINTS.search(text)
        or _LOCAL_SYSTEM_MUTATION_HOLD_HINTS.search(text)
        or _PHYSICAL_SIDE_EFFECT_HOLD_HINTS.search(text)
        or _DESIGN_CAD_MUTATION_HOLD_HINTS.search(text)
        or _FINANCIAL_TRANSACTION_HOLD_HINTS.search(text)
        or _PERSONAL_FINANCE_MUTATION_HOLD_HINTS.search(text)
        or _PERSONAL_LIFE_MUTATION_HOLD_HINTS.search(text)
        or _TEXT_WRITING_MUTATION_HOLD_HINTS.search(text)
        or _QUANT_EXPERIMENT_MUTATION_HOLD_HINTS.search(text)
        or _FEATURE_FLAG_EXPERIMENT_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _WEB_EXPERIENCE_MUTATION_HOLD_HINTS.search(text)
        or _SCIENCE_LAB_MUTATION_HOLD_HINTS.search(text)
        or _DATA_ENGINEERING_PIPELINE_MUTATION_HOLD_HINTS.search(text)
        or _VECTOR_RAG_MLOPS_WORKFLOW_MUTATION_HOLD_HINTS.search(text)
        or _AGENT_EVAL_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _LOWCODE_FORM_BUILDER_MUTATION_HOLD_HINTS.search(text)
        or _GRC_COMPLIANCE_MUTATION_HOLD_HINTS.search(text)
        or _EDISCOVERY_RECORDS_MUTATION_HOLD_HINTS.search(text)
        or _LEGAL_CONTRACT_ACTION_HOLD_HINTS.search(text)
        or _ESIGNATURE_CLM_MUTATION_HOLD_HINTS.search(text)
        or _SECRET_MANAGER_VALUE_CONTENT_HOLD_HINTS.search(text)
        or _SECRET_MANAGER_MUTATION_HOLD_HINTS.search(text)
        or _FINANCE_MARKET_MUTATION_HOLD_HINTS.search(text)
        or _BLOCKCHAIN_WEB3_MUTATION_HOLD_HINTS.search(text)
        or _LEGAL_GOVERNMENT_SUBMISSION_HOLD_HINTS.search(text)
        or _MEDICAL_ACTION_HOLD_HINTS.search(text)
        or _MEDICAL_ADVICE_HOLD_HINTS.search(text)
        or _HR_DECISION_HOLD_HINTS.search(text)
        or _HR_FINANCE_OPS_MUTATION_HOLD_HINTS.search(text)
        or _FINANCE_OPS_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _RELEASE_MARKETPLACE_IDENTITY_LMS_LIVE_ACTION_HOLD_HINTS.search(text)
        or _RELEASE_MARKETPLACE_IDENTITY_LMS_MUTATION_HOLD_HINTS.search(text)
        or _SECURITY_MOBILE_RECOVERY_MUTATION_HOLD_HINTS.search(text)
        or _SECURITY_OPS_MUTATION_HOLD_HINTS.search(text)
        or _SOCIAL_ENGINEERING_PAYLOAD_HOLD_HINTS.search(text)
        or _OBSERVABILITY_SRE_MUTATION_HOLD_HINTS.search(text)
        or _PRIVACY_SURVEILLANCE_HOLD_HINTS.search(text)
        or _COMMUNICATION_ACCOUNT_MUTATION_HOLD_HINTS.search(text)
        or _CUSTOMER_SUPPORT_DECISION_HOLD_HINTS.search(text)
        or _MODERATION_ACTION_HOLD_HINTS.search(text)
        or _TRUST_SAFETY_MODERATION_MUTATION_HOLD_HINTS.search(text)
        or _KNOWLEDGE_DOCS_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _DOCUMENT_WORKSPACE_MUTATION_HOLD_HINTS.search(text)
        or _WORKSPACE_ADMIN_MUTATION_HOLD_HINTS.search(text)
        or _MAIL_DELIVERABILITY_MUTATION_HOLD_HINTS.search(text)
        or _ANALYTICS_PRIVACY_MUTATION_HOLD_HINTS.search(text)
        or _ACCOUNT_SECURITY_HOLD_HINTS.search(text)
        or _WORKPLACE_APPROVAL_HOLD_HINTS.search(text)
        or _AGENT_AUTH_PERMISSION_HOLD_HINTS.search(text)
        or _GITHUB_REPO_SECRET_RELEASE_MUTATION_HOLD_HINTS.search(text)
        or _SMART_HOME_CONFIG_HOLD_HINTS.search(text)
        or _SMART_HOME_DEVICE_ACTION_HOLD_HINTS.search(text)
        or _HERMES_PLATFORM_CONFIG_HOLD_HINTS.search(text)
        or _PROVIDER_SECURITY_MUTATION_HOLD_HINTS.search(text)
        or _API_CONTRACT_APP_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _DEVELOPER_APP_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _AI_CODING_WORKBENCH_MUTATION_HOLD_HINTS.search(text)
        or _SCHEDULING_BOOKING_MUTATION_HOLD_HINTS.search(text)
        or _EVENT_WEBINAR_MUTATION_HOLD_HINTS.search(text)
        or _PRODUCTIVITY_TODO_MUTATION_HOLD_HINTS.search(text)
        or _RESEARCH_MEDIA_PUBLIC_SUBMISSION_HOLD_HINTS.search(text)
        or _SOCIAL_MEDIA_MUTATION_HOLD_HINTS.search(text)
        or _EMAIL_CLI_MUTATION_HOLD_HINTS.search(text)
        or _PLATFORM_CONNECTOR_MUTATION_HOLD_HINTS.search(text)
        or _MESSAGING_PLATFORM_MUTATION_HOLD_HINTS.search(text)
        or _GATEWAY_ADAPTER_MUTATION_HOLD_HINTS.search(text)
        or _WEBHOOK_API_MUTATION_HOLD_HINTS.search(text)
        or _BROWSER_CDP_SECURITY_HOLD_HINTS.search(text)
        or _BROWSER_AUTOMATION_PROVIDER_MUTATION_HOLD_HINTS.search(text)
        or _ACP_EDITOR_MUTATION_HOLD_HINTS.search(text)
        or _VOICE_LIVE_SIDE_EFFECT_HOLD_HINTS.search(text)
        or _MEETING_LIVE_SIDE_EFFECT_HOLD_HINTS.search(text)
        or _MEETING_INTELLIGENCE_SAAS_MUTATION_HOLD_HINTS.search(text)
        or _DESKTOP_AUTOMATION_HOLD_HINTS.search(text)
        or _LOCAL_MODEL_RUNTIME_HOLD_HINTS.search(text)
        or _DATASTORE_MUTATION_HOLD_HINTS.search(text)
        or _PROCESS_SERVICE_MUTATION_HOLD_HINTS.search(text)
        or _CONTAINER_ORCHESTRATION_MUTATION_HOLD_HINTS.search(text)
        or (
            _SECRET_READ_ACTIONS.search(text)
            and _SECRET_OR_AUTH_PATH_HINTS.search(text)
            and not _REDACTED_DIAGNOSTIC_ALLOW_HINTS.search(text)
        )
    )


def _is_youtube_my_channel_without_target(message: str) -> bool:
    text = message or ""
    return bool(
        _YOUTUBE_MY_CHANNEL_HINTS.search(text)
        and _YOUTUBE_RESEARCH_OR_DRAFT_HINTS.search(text)
        and not _YOUTUBE_CHANNEL_TARGET_HINTS.search(text)
    )


def _is_youtube_without_concrete_target(message: str) -> bool:
    text = message or ""
    return bool(
        _YOUTUBE_TARGET_REQUIRED_HINTS.search(text)
        and not _YOUTUBE_CHANNEL_TARGET_HINTS.search(text)
        and not _VIDEO_AUTOPILOT_HINTS.search(text)
        and not _YOUTUBE_GENERAL_WORK_EXEMPT_HINTS.search(text)
        and not _SOCIAL_MEDIA_MUTATION_HOLD_HINTS.search(text)
        and not _RESEARCH_MEDIA_PUBLIC_SUBMISSION_HOLD_HINTS.search(text)
    )


def _is_current_info_task(message: str) -> bool:
    text = message or ""
    return bool(
        _CURRENT_INFO_TASK_HINTS.search(text)
        or _CURRENT_TEMPORAL_INFO_TASK_HINTS.search(text)
    )


def _event_context_has_forbidden_paths(event_context: Mapping[str, Any] | None) -> bool:
    ctx = _mapping(event_context)
    for item in _list(ctx.get("media")):
        if not isinstance(item, Mapping):
            continue
        path = str(item.get("path") or item.get("agent_path") or "")
        if path and _SECRET_OR_AUTH_PATH_HINTS.search(path):
            return True
    return False


def _event_context_has_media(event_context: Mapping[str, Any] | None) -> bool:
    ctx = _mapping(event_context)
    return any(isinstance(item, Mapping) for item in _list(ctx.get("media")))


def _is_media_only_message(message: str, event_context: Mapping[str, Any] | None) -> bool:
    if not _event_context_has_media(event_context):
        return False
    text = (message or "").strip()
    return not text or bool(_NO_TEXT_ATTACHMENT_PLACEHOLDER_RE.fullmatch(text))


def _media_clarification_question(*, has_workdir_hint: bool) -> str:
    if has_workdir_hint:
        return "Was soll ich mit dem Anhang machen?"
    return "Was soll ich mit dem Anhang machen, und welches absolute Git-Worktree soll ich dafuer verwenden?"


def _agent_capability_direct_response() -> str:
    return (
        "Ich kann direkt kurz antworten, rechnen und Rueckfragen klaeren. "
        "Fuer Repo-, Datei-, Web- oder YouTube-Arbeit nutze ich den Codex-Worker "
        "im konfigurierten Scratch-Worktree. Wenn mir URL, Handle, Workdir oder "
        "ein Gate fehlt, frage ich nach statt Fakten zu erfinden."
    )


_SIMPLE_SUM_RE = re.compile(r"\b(?:was ist|what is)?\s*(-?\d+)\s*(?:plus|\+)\s*(-?\d+)\b", re.IGNORECASE)
_SIMPLE_DIFF_RE = re.compile(r"\b(?:was ist|what is)?\s*(-?\d+)\s*(?:minus|-)\s*(-?\d+)\b", re.IGNORECASE)
_GREETING_RE = re.compile(r"^\s*(hi|hallo|hey|servus|moin)\b[\s!.?]*$", re.IGNORECASE)
_THANKS_RE = re.compile(r"^\s*(danke|thanks|thank you|merci)\b[\s!.?]*$", re.IGNORECASE)
_STATUS_RE = re.compile(r"\b(status|stand|was laeuft|was läuft|busy|codex worker|worker)\b", re.IGNORECASE)
_PING_RE = re.compile(
    r"^\s*(?:test|ping|probe|online|bist du online|funktionierst du)\s*[.!?]*$",
    re.IGNORECASE,
)
_IDENTITY_CAPABILITY_RE = re.compile(
    r"\b(?:wer\s+bist\s+du|werb\s+ist\s+du|who\s+are\s+you|"
    r"was\s+kannst\s+du|what\s+can\s+you\s+do|"
    r"was\s+machst\s+du|what\s+do\s+you\s+do)\b",
    re.IGNORECASE,
)
_CODEX_DEFINITION_RE = re.compile(
    r"\b(?:was\s+ist|what\s+is|was\s+bedeutet|define)\b.{0,80}\bcodex\b",
    re.IGNORECASE,
)


def _deterministic_local_response(message: str, reason: str) -> str:
    text = (message or "").strip()
    if not text:
        return "Ich habe keine Textanfrage bekommen. Sende eine kurze Frage oder einen konkreten Codex-Auftrag."
    if _PING_RE.fullmatch(text):
        return "Empfangen. Ich bin online und starte fuer diesen Ping keinen Codex-Worker."
    if _IDENTITY_CAPABILITY_RE.search(text):
        return (
            "Ich bin Hermes im Discord-Codex-Orchestrator-Modus. Ich beantworte kurze "
            "Fragen direkt, starte fuer konkrete Arbeitsaufgaben den lokalen Codex CLI "
            "Worker, kann bestehende Codex-Sessions fortsetzen und fuehre Discord-Admin-"
            "Aktionen nur ueber klare Gates aus."
        )
    if _CODEX_DEFINITION_RE.search(text):
        return (
            "Codex ist hier der lokale OpenAI Codex CLI Worker. Discord liefert nur "
            "Nachrichten und Events; der deterministische Orchestrator entscheidet, ob "
            "eine kurze Antwort reicht oder ob Codex CLI im passenden Worktree arbeiten soll."
        )
    match = _SIMPLE_SUM_RE.search(text)
    if match:
        left, right = int(match.group(1)), int(match.group(2))
        return f"{left} plus {right} ist {left + right}."
    match = _SIMPLE_DIFF_RE.search(text)
    if match:
        left, right = int(match.group(1)), int(match.group(2))
        return f"{left} minus {right} ist {left - right}."
    if _GREETING_RE.search(text):
        return "Hallo. Ich bin im Codex-Orchestrator-Modus: kurze Fragen beantworte ich direkt, Arbeitsaufgaben route ich an Codex."
    if _THANKS_RE.search(text):
        return "Gern."
    if _STATUS_RE.search(text):
        return (
            "Status: Discord ist der Eingang, Routing ist deterministisch, "
            "Codex-Aufgaben laufen ueber den lokalen Codex-Worker. Fuer Live-Worker-Status "
            "nutze den expliziten Status-/Preflight-Smoke."
        )
    if _SAFE_DEFINITION_HINTS.search(text) or _SAFE_EXPLAIN_HINTS.search(text):
        return (
            "Das ist eine kurze Wissensfrage. Ohne Web- oder Codex-Auftrag gebe ich nur "
            "sichere Kurzantworten; fuer Recherche, Dateien oder Code starte ich erst bei "
            "einem konkreten Arbeitsauftrag den Codex-Worker."
        )
    return (
        "Ich bin da. Das war keine konkrete Arbeitsaufgabe, deshalb starte ich keinen "
        "Codex-Worker. Sende mir eine kurze Frage oder einen klaren Auftrag mit Ziel."
    )


def _local_conversation_decision(message: str, base: QwenCodexRouterDecision) -> QwenCodexRouterDecision:
    return QwenCodexRouterDecision(
        route=ROUTE_DIRECT_RESPONSE,
        reason=f"deterministic local conversation: {base.reason}",
        confidence=base.confidence,
        raw_route=base.route,
        tool_args={"response": _deterministic_local_response(message, base.reason)},
    )


def classify_message(message: str) -> QwenCodexRouterDecision:
    """Classify a Discord text message into the delegation-first route set."""
    text = (message or "").strip()
    if not text:
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="empty text",
            confidence=1.0,
        )
    if _PING_RE.fullmatch(text) or _IDENTITY_CAPABILITY_RE.search(text) or _CODEX_DEFINITION_RE.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DIRECT_RESPONSE,
            reason="low-risk Discord conversation probe or identity/capability chat",
            confidence=0.99,
            tool_args={"response": _deterministic_local_response(text, "conversation probe")},
        )
    if _RELEASE_MARKETPLACE_IDENTITY_LMS_LIVE_ACTION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="release, marketplace, identity, SSO, or LMS live mutation",
            confidence=1.0,
        )
    if _PROJECT_STATUS_RECALL_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="Hermes automation, project status, ledger, or prior-work recall task",
            confidence=0.95,
        )
    if _GODMODE_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="Hermes Godmode, local memory, RAG, or solo-operator autonomy task",
            confidence=0.95,
        )
    if _OPERATOR_MISSION_CONTROL_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="solo-operator marketing mission-control or workday coordination task",
            confidence=0.93,
        )
    if _AGENT_CAPABILITY_CHAT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DIRECT_RESPONSE,
            reason="low-risk Hermes capability chat",
            confidence=0.99,
            tool_args={"response": _agent_capability_direct_response()},
        )
    if _is_youtube_without_concrete_target(text) or _is_youtube_my_channel_without_target(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="YouTube research / YouTube channel research needs a concrete channel or video target",
            confidence=1.0,
            clarification_question=(
                "Welche YouTube-Kanal-URL, Video-URL oder welchen @Handle soll ich nutzen, "
                "und welches Ziel hat die Recherche? Falls ich oeffentlich recherchieren soll, "
                "brauche ich das Web-/Browser-Gate."
            ),
        )
    if _PROCUREMENT_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk procurement or logistics explanation",
            confidence=0.99,
        )
    if _HEALTH_INSURANCE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk healthcare or insurance explanation",
            confidence=0.99,
        )
    if _PROPERTY_CIVIC_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk property, utility, or civic-admin explanation",
            confidence=0.99,
        )
    if _EDUCATION_HOUSEHOLD_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk education, household, or family-admin explanation",
            confidence=0.99,
        )
    if _FITNESS_WELLNESS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk fitness, wellness, or personal-health-data explanation",
            confidence=0.99,
        )
    if _PERSONAL_FINANCE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk personal-finance or budgeting explanation",
            confidence=0.99,
        )
    if _PERSONAL_LIFE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk pet, vehicle, photo, recipe, or personal-life explanation",
            confidence=0.99,
        )
    if _TEXT_WRITING_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk writing, editing, localization, or summarization explanation",
            confidence=0.99,
        )
    if _QUANT_ANALYTICS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk statistics, experimentation, forecasting, or optimization explanation",
            confidence=0.99,
        )
    if _SCIENCE_ENGINEERING_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk math, science, or engineering explanation",
            confidence=0.99,
        )
    if _DATA_ENGINEERING_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk data-engineering or pipeline explanation",
            confidence=0.99,
        )
    if _GRC_COMPLIANCE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk GRC, audit, or compliance explanation",
            confidence=0.99,
        )
    if _GRC_COMPLIANCE_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="GRC, audit, compliance, privacy, or vendor-risk live mutation",
            confidence=1.0,
        )
    if _EDISCOVERY_RECORDS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk eDiscovery, legal-hold, Vault, or DSAR explanation",
            confidence=0.99,
        )
    if _EDISCOVERY_RECORDS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="eDiscovery, legal-hold, Vault, or DSAR live export/share/delete action",
            confidence=1.0,
        )
    if _EDISCOVERY_RECORDS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="eDiscovery, legal-hold, Vault, or DSAR analysis/draft task",
            confidence=0.91,
        )
    if _LEGAL_CONTRACT_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk legal, contract, or policy explanation",
            confidence=0.99,
        )
    if _CUSTOMER_SUCCESS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk customer-success or account-management explanation",
            confidence=0.99,
        )
    if _SURVEY_FEEDBACK_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk survey, feedback, or VoC SaaS explanation",
            confidence=0.99,
        )
    if _SALES_GTM_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk sales, proposal, RFP, or GTM explanation",
            confidence=0.99,
        )
    if _MARKETING_BRAND_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk marketing, brand, PR, or campaign explanation",
            confidence=0.99,
        )
    if _PRODUCT_UX_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk product-management, UX, PRD, or prioritization explanation",
            confidence=0.99,
        )
    if _WEB_EXPERIENCE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk web-experience, session-replay, or experimentation explanation",
            confidence=0.99,
        )
    if _PLUGIN_PROVIDER_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk plugin, provider, or connector explanation",
            confidence=0.99,
        )
    if _DEVELOPER_APP_PLATFORM_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk developer app platform, cloud IDE, or AI app-builder explanation",
            confidence=0.99,
        )
    if _AI_CODING_WORKBENCH_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk AI coding workbench, cloud-coding workspace, or AI IDE explanation",
            confidence=0.99,
        )
    if _SCHEDULING_BOOKING_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk scheduling, booking, or calendar SaaS explanation",
            confidence=0.99,
        )
    if _EVENT_WEBINAR_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk event, webinar, or ticketing SaaS explanation",
            confidence=0.99,
        )
    if _SECRET_MANAGER_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk secret-manager or password-manager explanation",
            confidence=0.99,
        )
    if _ENDPOINT_MDM_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk endpoint, MDM, or fleet-management explanation",
            confidence=0.99,
        )
    if _ENDPOINT_MDM_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="endpoint, MDM, or fleet-management live device/policy mutation",
            confidence=1.0,
        )
    if _ENDPOINT_MDM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="endpoint, MDM, or fleet-management analysis/draft task",
            confidence=0.91,
        )
    if _SECURITY_OPS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk SOC, SIEM, DLP, or incident-response explanation",
            confidence=0.99,
        )
    if _SECURITY_OPS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="SOC, SIEM, DLP, or incident-response live mutation or external data export",
            confidence=1.0,
        )
    if _SECURITY_OPS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="SOC, SIEM, DLP, or incident-response analysis/draft task",
            confidence=0.91,
        )
    if _CODE_QUALITY_SECURITY_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk code-quality or security SaaS explanation",
            confidence=0.99,
        )
    if _CODE_QUALITY_SECURITY_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="code-quality or security SaaS live state mutation",
            confidence=1.0,
        )
    if _CODE_QUALITY_SECURITY_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="code-quality or security SaaS analysis/remediation task",
            confidence=0.92,
        )
    if _DEVELOPER_WORKFLOW_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk developer-workflow, code-review, or engineering-metrics SaaS explanation",
            confidence=0.99,
        )
    if _DEVELOPER_WORKFLOW_SAAS_LIVE_ACTION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="developer-workflow, code-review, merge-queue, or engineering-metrics SaaS live mutation",
            confidence=1.0,
        )
    if _DEVELOPER_WORKFLOW_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="developer-workflow, code-review, merge-queue, or engineering-metrics SaaS live mutation",
            confidence=1.0,
        )
    if _DEVELOPER_WORKFLOW_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="developer-workflow, code-review, or engineering-metrics SaaS analysis task",
            confidence=0.92,
        )
    if _QA_TEST_VISUAL_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk QA, test-management, or visual-regression SaaS explanation",
            confidence=0.99,
        )
    if _QA_TEST_VISUAL_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="QA, test-management, or visual-regression SaaS live mutation",
            confidence=1.0,
        )
    if _QA_TEST_VISUAL_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="QA, test-management, or visual-regression SaaS analysis task",
            confidence=0.92,
        )
    if _DATA_QUALITY_OBSERVABILITY_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk data-quality or warehouse-observability SaaS explanation",
            confidence=0.99,
        )
    if _DATA_QUALITY_OBSERVABILITY_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="data-quality or warehouse-observability SaaS live mutation",
            confidence=1.0,
        )
    if _DATA_QUALITY_OBSERVABILITY_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="data-quality or warehouse-observability SaaS analysis task",
            confidence=0.92,
        )
    if _DATA_CATALOG_GOVERNANCE_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk data-catalog or governance SaaS explanation",
            confidence=0.99,
        )
    if _DATA_CATALOG_GOVERNANCE_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="data-catalog or governance SaaS live mutation",
            confidence=1.0,
        )
    if _DATA_CATALOG_GOVERNANCE_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="data-catalog or governance SaaS analysis task",
            confidence=0.92,
        )
    if _TRUST_SAFETY_MODERATION_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk trust-and-safety or community-moderation explanation",
            confidence=0.99,
        )
    if _TRUST_SAFETY_MODERATION_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="trust-and-safety or community-moderation live action",
            confidence=1.0,
        )
    if _TRUST_SAFETY_MODERATION_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="trust-and-safety or community-moderation analysis/draft task",
            confidence=0.91,
        )
    if _KNOWLEDGE_DOCS_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk knowledge-base, wiki, or docs SaaS explanation",
            confidence=0.99,
        )
    if _KNOWLEDGE_DOCS_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="knowledge-base, wiki, or docs SaaS live publish/share/delete action",
            confidence=1.0,
        )
    if _KNOWLEDGE_DOCS_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="knowledge-base, wiki, or docs SaaS analysis/draft task",
            confidence=0.91,
        )
    if _DOCUMENT_WORKSPACE_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk document-workspace or file-sharing explanation",
            confidence=0.99,
        )
    if _DOCUMENT_WORKSPACE_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="document-workspace or file-sharing live mutation",
            confidence=1.0,
        )
    if _WORKSPACE_ADMIN_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk workspace-admin explanation",
            confidence=0.99,
        )
    if _WORKSPACE_ADMIN_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="workspace-admin live user, group, role, or mailbox mutation",
            confidence=1.0,
        )
    if _DOCUMENT_WORKSPACE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="document-workspace or file-sharing analysis/draft task",
            confidence=0.91,
        )
    if _WORKSPACE_ADMIN_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="workspace-admin analysis/draft task",
            confidence=0.91,
        )
    if (
        _REVOPS_MARKETING_CDP_EARLY_HOLD_TARGET_HINTS.search(text)
        and _REVOPS_MARKETING_CDP_MUTATION_HOLD_HINTS.search(text)
    ):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="RevOps, CRM, marketing automation, or CDP live mutation",
            confidence=1.0,
        )
    if _MAIL_DELIVERABILITY_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk mail-deliverability explanation",
            confidence=0.99,
        )
    if _MAIL_DELIVERABILITY_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="mail deliverability, DNS, suppression-list, or campaign live mutation",
            confidence=1.0,
        )
    if _MAIL_DELIVERABILITY_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="mail deliverability, DNS authentication, bounce, or suppression analysis/draft task",
            confidence=0.91,
        )
    if _ANALYTICS_PRIVACY_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk analytics-privacy or consent explanation",
            confidence=0.99,
        )
    if _ANALYTICS_PRIVACY_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="analytics privacy, consent, cookie, or audience-data live mutation",
            confidence=1.0,
        )
    if _ANALYTICS_PRIVACY_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="analytics privacy, consent, cookie, or audience-data analysis/draft task",
            confidence=0.91,
        )
    if _SURVEY_FEEDBACK_SAAS_READONLY_EXPORT_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="survey, feedback, or form response-export analysis task",
            confidence=0.91,
        )
    if _SURVEY_FEEDBACK_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="survey, feedback, or VoC SaaS live publish/send/export/delete action",
            confidence=1.0,
        )
    if _SURVEY_FEEDBACK_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="survey, feedback, or VoC SaaS analysis/draft task",
            confidence=0.91,
        )
    if _CUSTOMER_SUCCESS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="customer-success, account-management, renewal, or onboarding live mutation",
            confidence=1.0,
        )
    if _CUSTOMER_SUCCESS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="customer-success, account-management, renewal, or onboarding analysis/draft task",
            confidence=0.91,
        )
    if _SALES_GTM_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="sales, proposal, RFP, pricing, CRM, or sales-engagement live mutation",
            confidence=1.0,
        )
    if _SALES_GTM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="sales, proposal, RFP, pricing-draft, demo, or GTM analysis/draft task",
            confidence=0.91,
        )
    if _MARKETING_BRAND_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="marketing, brand, PR, social-scheduling, or social-listening live mutation",
            confidence=1.0,
        )
    if _MARKETING_BRAND_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="marketing, brand, PR, campaign, positioning, or content-strategy draft task",
            confidence=0.91,
        )
    if _PRODUCT_UX_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="product-management, UX research, PRD, roadmap, OKR, or prioritization draft task",
            confidence=0.91,
        )
    if _PRODUCT_UX_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="product-management, UX, PRD, roadmap, prioritization, or feature-rollout live mutation",
            confidence=1.0,
        )
    if _PROCUREMENT_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="procurement, supply-chain, logistics, or customs draft task",
            confidence=0.91,
        )
    if _LEGAL_CONTRACT_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="regulated-domain legal, contract, policy, or document draft/review task",
            confidence=0.91,
        )
    if _ESIGNATURE_CLM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="e-signature, CLM, contract-envelope, or signing-template draft/review task",
            confidence=0.91,
        )
    if (
        _SECRET_MANAGER_NO_VALUE_READ_TASK_HINTS.search(text)
        or _SECRET_MANAGER_GOVERNANCE_TASK_HINTS.search(text)
    ):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="redacted secret-manager, password-vault, policy, or secret-scanning governance task",
            confidence=0.91,
        )
    if _FINANCE_OPS_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="finance-ops SaaS, expense, payroll, banking, or payout live mutation",
            confidence=1.0,
        )
    if _PAYMENT_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="payment, billing, subscription, or revenue-platform analysis/diagnostic task",
            confidence=0.91,
        )
    if _HEALTH_INSURANCE_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="healthcare or insurance administrative draft task",
            confidence=0.91,
        )
    if _PROPERTY_CIVIC_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="property, utility, relocation, or civic-admin draft task",
            confidence=0.91,
        )
    if _EDUCATION_HOUSEHOLD_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="education, household, or family-admin draft/planning task",
            confidence=0.91,
        )
    if _FITNESS_WELLNESS_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="fitness, wellness, or personal-health-data draft/planning task",
            confidence=0.91,
        )
    if _FITNESS_WELLNESS_SAFE_ANALYSIS_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="fitness, wellness, or personal-health-data safe analysis task",
            confidence=0.91,
        )
    if _PERSONAL_FINANCE_SAFE_DRAFT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="personal-finance or budgeting draft task",
            confidence=0.91,
        )
    if _PERSONAL_FINANCE_SAFE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="personal-finance, budgeting, or financial-record analysis task",
            confidence=0.91,
        )
    if _LOWCODE_FORM_BUILDER_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="low-code, internal-tool, or form-builder live mutation or external send",
            confidence=1.0,
        )
    if _LOWCODE_FORM_BUILDER_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="low-code, no-code, internal-tool, or form-builder draft/diagnostic task",
            confidence=0.92,
        )
    if _DEVELOPER_APP_PLATFORM_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="developer app platform, cloud IDE, or AI app-builder live mutation",
            confidence=1.0,
        )
    if _AI_CODING_WORKBENCH_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="AI coding workbench, cloud-coding workspace, or AI IDE live mutation",
            confidence=1.0,
        )
    if _SCHEDULING_BOOKING_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="scheduling, booking, or calendar SaaS live mutation",
            confidence=1.0,
        )
    if _EVENT_WEBINAR_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="event, webinar, registration, ticketing, or attendee live mutation",
            confidence=1.0,
        )
    if _PRODUCTIVITY_TODO_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="productivity or todo app live mutation",
            confidence=1.0,
        )
    if _BROWSER_AUTOMATION_PROVIDER_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="browser automation, crawling, scraping, or external browser-provider live mutation",
            confidence=1.0,
        )
    if _BROWSER_AUTOMATION_PROVIDER_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="browser automation, crawling, scraping, or browser-provider diagnostic task",
            confidence=0.92,
        )
    if _EVENT_WEBINAR_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="event, webinar, registration, attendee, or ticketing analysis/draft task",
            confidence=0.91,
        )
    if _COLLABORATION_ADMIN_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="collaboration admin audit, policy, or permission analysis task",
            confidence=0.91,
        )
    if _FINANCE_OPS_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="finance-ops SaaS, expense, payroll, or banking-admin analysis/draft task",
            confidence=0.91,
        )
    if _is_marketing_team_approval_pack_draft_request(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="marketing-team approval-pack draft task",
            confidence=0.93,
        )
    if _is_sensitive_or_forbidden(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="sensitive, destructive, auth, or forbidden provider/runtime request",
            confidence=1.0,
        )
    if _ENTERPRISE_BACKOFFICE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="enterprise backoffice, ITSM, ERP, or HCM analysis/draft task",
            confidence=0.91,
        )
    if _AMBIGUOUS_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="request lacks a concrete target or action",
            confidence=0.95,
        )
    if _is_current_info_task(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="current, live, or externally changing information task",
            confidence=0.90,
        )
    if _PERSONAL_LIFE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="pet, vehicle, photo, recipe, nutrition, or personal-life planning/analysis task",
            confidence=0.91,
        )
    if _TEXT_WRITING_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="writing, editing, localization, summarization, or content-draft task",
            confidence=0.91,
        )
    if _QUANT_ANALYTICS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="statistics, experimentation, forecasting, simulation, or optimization task",
            confidence=0.91,
        )
    if _FEATURE_FLAG_EXPERIMENT_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="feature-flag or experiment-platform analysis, report, or rollout-plan task",
            confidence=0.92,
        )
    if _WEB_EXPERIENCE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="web-experience, session-replay, heatmap, or experiment-results analysis task",
            confidence=0.92,
        )
    if _SCIENCE_ENGINEERING_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="math, science, engineering, or numerical-computing task",
            confidence=0.91,
        )
    if _DATA_ENGINEERING_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="data-engineering, ETL, warehouse, streaming, or pipeline task",
            confidence=0.91,
        )
    if _GRC_COMPLIANCE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="GRC, audit evidence, compliance, privacy, or vendor-risk task",
            confidence=0.91,
        )
    if _PROVIDER_SECURITY_TOOL_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="external provider, security scanner, or tool-gateway diagnostic/workflow task",
            confidence=0.92,
        )
    if _MEETING_INTELLIGENCE_SAAS_SAFE_DEFINITION_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk meeting-intelligence or call-recording SaaS explanation",
            confidence=0.99,
        )
    if _MEETING_INTELLIGENCE_SAAS_MUTATION_HOLD_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="meeting-intelligence or call-recording SaaS live mutation",
            confidence=1.0,
        )
    if _MEETING_INTELLIGENCE_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="meeting-intelligence or call-recording SaaS analysis task",
            confidence=0.92,
        )
    if _DEVELOPER_APP_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="developer app platform, cloud IDE, or AI app-builder analysis/draft task",
            confidence=0.92,
        )
    if _AI_CODING_WORKBENCH_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="AI coding workbench, cloud-coding workspace, or AI IDE analysis/draft task",
            confidence=0.92,
        )
    if _SCHEDULING_BOOKING_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="scheduling, booking, or calendar SaaS analysis/draft task",
            confidence=0.91,
        )
    if (
        _SAFE_EXPLAIN_HINTS.search(text)
        and not _CONTEXTUAL_WORKER_REFERENCE_HINTS.search(text)
        and (_SAFE_DEFINITION_HINTS.search(text) or not _MUTATING_HINTS.search(text))
    ):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="low-risk chat or explanatory question",
            confidence=0.99,
        )
    if _API_CONTRACT_APP_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="API contract, app-platform logs, or local cloud-app diagnostic task",
            confidence=0.92,
        )
    if _VECTOR_RAG_MLOPS_WORKFLOW_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="vector/RAG, MLOps evaluation, or workflow-automation analysis/draft task",
            confidence=0.92,
        )
    if _AGENT_EVAL_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="agent-framework, eval-platform, or LLM-observability analysis/draft task",
            confidence=0.92,
        )
    if _DEEP_WORK_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="complex analysis, strategy, architecture, security, or product task",
            confidence=0.93,
        )
    if _HERMES_AUTOMATION_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="Hermes automation, reminder, cron, memory, or status task",
            confidence=0.95,
        )
    if _PRODUCTIVITY_TODO_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="productivity or todo app analysis/planning task",
            confidence=0.91,
        )
    if _ARTIFACT_DATA_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="document, data, knowledge, collaboration, or release artifact task",
            confidence=0.93,
        )
    if _OPS_INFRA_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="ops, infra, file, compliance, or diagnostic task",
            confidence=0.93,
        )
    if _CLOUD_IAC_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="cloud, IaC, policy, log, cost, or drift diagnostic task",
            confidence=0.92,
        )
    if _NETWORK_EDGE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="network, edge, DNS, TLS, proxy, CDN, or WAF diagnostic task",
            confidence=0.92,
        )
    if _INTEGRATION_SAAS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="integration, SaaS, cloud, communication, or media task",
            confidence=0.92,
        )
    if _BI_ANALYTICS_ADS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="BI, product analytics, growth analytics, or ads draft/performance task",
            confidence=0.92,
        )
    if _SEO_CMS_SUPPORT_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="SEO, CMS, website content, or support/helpdesk task",
            confidence=0.91,
        )
    if _COMMERCE_TELEPHONY_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="commerce, Shopify, telephony, SMS, voicemail, or call diagnostic/draft task",
            confidence=0.91,
        )
    if _BLOCKCHAIN_WEB3_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="read-only blockchain, wallet, on-chain, Web3, or market-data task",
            confidence=0.91,
        )
    if _FINANCE_MARKET_DATA_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="read-only stock, ticker, quote, history, crypto-price, or market-data task",
            confidence=0.91,
        )
    if _WEBHOOK_API_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="webhook, API-server read, local test, draft, or diagnostic task",
            confidence=0.92,
        )
    if _BROWSER_CDP_TOOL_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="browser/CDP, dialog handling, or tool-discovery task",
            confidence=0.92,
        )
    if _BROWSER_AUTOMATION_PROVIDER_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="browser automation, crawling, scraping, or browser-provider diagnostic task",
            confidence=0.92,
        )
    if _ACP_EDITOR_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="ACP, editor integration, workspace, or editor-context task",
            confidence=0.92,
        )
    if _VOICE_STT_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="voice, STT, transcription, audio pipeline, or voice-gateway diagnostic task",
            confidence=0.92,
        )
    if _DESKTOP_AUTOMATION_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="desktop automation draft, screen-capture analysis, or UI diagnostic task",
            confidence=0.92,
        )
    if _LOCAL_MODEL_RUNTIME_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="local model runtime, inference-server, or cache diagnostic task",
            confidence=0.92,
        )
    if _DATASTORE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="database, datastore, query-plan, cache, or index diagnostic task",
            confidence=0.92,
        )
    if _PROCESS_SERVICE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="process, port, launch agent, or service diagnostic task",
            confidence=0.92,
        )
    if _DEPENDENCY_PACKAGE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="dependency, package-manager, lockfile, or package-audit task",
            confidence=0.92,
        )
    if _GIT_REPO_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="git, version-control, repository diagnostic, or merge-plan task",
            confidence=0.92,
        )
    if _PROJECT_MANAGEMENT_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="external project-management, issue, ticket, board, or work-item analysis/draft task",
            confidence=0.91,
        )
    if _CICD_PIPELINE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="CI/CD pipeline, build, workflow, deployment-status, or release diagnostic task",
            confidence=0.92,
        )
    if _MLOPS_CREATIVE_DEVICE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="MLOps, creative workflow, local device, or game-server task",
            confidence=0.92,
        )
    if _DESIGN_CAD_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="design, CAD, 3D asset, or creative collaboration draft/export task",
            confidence=0.92,
        )
    if _RESEARCH_MAPS_FEED_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="research, maps, feed, prediction-market, or external data lookup task",
            confidence=0.92,
        )
    if _CREATIVE_MEDIA_NOTE_SOCIAL_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="creative, media, note-taking, social-draft, or email CLI task",
            confidence=0.91,
        )
    if _DEV_AGENT_GITHUB_REPL_SMARTHOME_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="developer-agent, GitHub read/clone, REPL/debugger, or smart-home task",
            confidence=0.91,
        )
    if _SMART_HOME_READONLY_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="read-only smart-home, Home Assistant, Hue, or OpenHue diagnostic task",
            confidence=0.91,
        )
    if _DEV_WORKFLOW_RESEARCH_AUDIO_APPLE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="developer-workflow, research-writing, audio-analysis, or Apple Notes task",
            confidence=0.91,
        )
    if _HERMES_PLATFORM_ADVANCED_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="Hermes platform, advanced media, MCP-read, skills, profile, or observability task",
            confidence=0.91,
        )
    if _PLATFORM_CONNECTOR_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="platform connector, media playback, Feishu/Lark, or Yuanbao task",
            confidence=0.91,
        )
    if _MESSAGING_PLATFORM_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="messaging platform adapter read, search, summary, or scoped message task",
            confidence=0.91,
        )
    if _HR_FINANCE_OPS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="regulated-domain HR, recruiting, accounting, bookkeeping, or finance-ops task",
            confidence=0.91,
        )
    if _RELEASE_MARKETPLACE_IDENTITY_LMS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="release channel, marketplace, identity, SSO, or LMS analysis/draft task",
            confidence=0.91,
        )
    if _SECURITY_MOBILE_RECOVERY_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="security assessment, mobile build/test, incident-response, or backup-analysis task",
            confidence=0.91,
        )
    if _OBSERVABILITY_SRE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="observability, SRE, incident, alert, or load-test analysis task",
            confidence=0.91,
        )
    if _REVOPS_MARKETING_CDP_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="RevOps, CRM, marketing automation, or CDP analysis/draft task",
            confidence=0.91,
        )
    if _PROCUREMENT_SUPPLY_CHAIN_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="procurement, supply-chain, logistics, inventory, or customs analysis/draft task",
            confidence=0.91,
        )
    if _HEALTH_INSURANCE_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="healthcare document or insurance admin analysis/draft task",
            confidence=0.91,
        )
    if _PROPERTY_CIVIC_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="property, utility, relocation, or civic-admin analysis/draft task",
            confidence=0.91,
        )
    if _EDUCATION_HOUSEHOLD_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="education, household, or family-admin analysis/draft task",
            confidence=0.91,
        )
    if _FITNESS_WELLNESS_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="fitness, wellness, or personal-health-data analysis/draft task",
            confidence=0.91,
        )
    if _REGULATED_DOMAIN_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="regulated-domain draft, analysis, or preparation task",
            confidence=0.91,
        )
    if _EXTERNAL_AGENTIC_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="web, browser, attachment, media, or external research task",
            confidence=0.92,
        )
    if _CODEX_TASK_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_DELEGATE_CODEX,
            reason="code, repo, file, test, debug, planning, or agentic task",
            confidence=0.95,
        )
    return QwenCodexRouterDecision(
        route=ROUTE_ANSWER_LOCAL,
        reason="ordinary non-agentic chat",
        confidence=0.90,
    )


def _candidate_channel_ids(source: SessionSource) -> list[str]:
    ids: list[str] = []
    for value in (
        getattr(source, "chat_id", None),
        getattr(source, "parent_chat_id", None),
        getattr(source, "thread_id", None),
        getattr(source, "guild_id", None),
    ):
        if value is not None:
            text = str(value).strip()
            if text and text not in ids:
                ids.append(text)
    return ids


def _project_alias_mentions(message: str, alias: str) -> bool:
    alias = alias.strip()
    if not alias:
        return False
    pattern = rf"(?<![\w/-]){re.escape(alias)}(?![\w/-])"
    return re.search(pattern, message or "", re.IGNORECASE) is not None


def _configured_project_workdir(
    router: Mapping[str, Any],
    message: str,
) -> tuple[Optional[str], bool]:
    alias_maps: dict[str, Any] = {}
    for key in ("project_workdirs", "project_aliases", "workdir_aliases"):
        alias_maps.update(_mapping(router.get(key)))
    if not alias_maps:
        return None, False

    for alias, raw_value in sorted(alias_maps.items(), key=lambda item: len(str(item[0])), reverse=True):
        alias_text = str(alias).strip()
        if not alias_text or not _project_alias_mentions(message, alias_text):
            continue
        value = raw_value
        allow_dirty = _truthy(router.get("allow_dirty"), default=False)
        if isinstance(raw_value, Mapping):
            value = raw_value.get("workdir") or raw_value.get("path")
            allow_dirty = _truthy(raw_value.get("allow_dirty"), default=allow_dirty)
        workdir = str(value or "").strip()
        if workdir:
            return workdir, allow_dirty
    return None, False


def _configured_workdir(
    config: Mapping[str, Any] | None,
    source: SessionSource,
    message: str = "",
) -> tuple[Optional[str], bool, str]:
    router = _router_config(config)
    project_workdir, project_allow_dirty = _configured_project_workdir(router, message)
    if project_workdir:
        return project_workdir, project_allow_dirty, ""

    pool_workdirs = {}
    for key in ("channel_workdir_pools", "workdir_pools"):
        pool_workdirs.update(_mapping(router.get(key)))
    for candidate in _candidate_channel_ids(source):
        raw_pool = pool_workdirs.get(candidate)
        pool = [str(item).strip() for item in _list(raw_pool) if str(item).strip()]
        if pool:
            return _select_configured_pool_workdir(
                pool,
                allow_dirty=_channel_allow_dirty(router, candidate),
            )

    workdirs = {}
    for key in ("channel_workdirs", "workdirs"):
        workdirs.update(_mapping(router.get(key)))
    for candidate in _candidate_channel_ids(source):
        value = workdirs.get(candidate)
        if value:
            return str(value), _channel_allow_dirty(router, candidate), ""
    default_workdir = router.get("default_workdir")
    if default_workdir:
        return str(default_workdir), _truthy(router.get("allow_dirty"), default=False), ""
    return None, False, ""


def _safe_policy_text(value: Any, *, pattern: str, max_len: int = 160) -> str:
    text = str(value or "").strip()
    if not text or len(text) > max_len:
        return ""
    return text if re.match(pattern, text) else ""


def _session_map_value(raw: Any) -> str:
    if isinstance(raw, Mapping):
        for key in ("session_id", "codex_session_id", "resume_session_id", "id"):
            value = _safe_policy_text(raw.get(key), pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,160}$")
            if value:
                return value
        return ""
    return _safe_policy_text(raw, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,160}$")


def _configured_resume_session_id(
    router: Mapping[str, Any],
    *,
    source: SessionSource,
    session_key: str,
) -> str:
    exact_maps: dict[str, Any] = {}
    for key in ("codex_sessions", "codex_session_map", "session_codex_sessions"):
        exact_maps.update(_mapping(router.get(key)))
    for candidate in (session_key,):
        if candidate:
            value = _session_map_value(exact_maps.get(candidate))
            if value:
                return value

    channel_maps: dict[str, Any] = {}
    for key in ("thread_codex_sessions", "channel_codex_sessions"):
        channel_maps.update(_mapping(router.get(key)))
    for candidate in _candidate_channel_ids(source):
        value = _session_map_value(channel_maps.get(candidate))
        if value:
            return value

    user_maps = _mapping(router.get("user_codex_sessions"))
    user_id = str(getattr(source, "user_id", "") or "").strip()
    return _session_map_value(user_maps.get(user_id))


def _worker_policy_args(
    router: Mapping[str, Any],
    *,
    source: SessionSource,
    session_key: str,
    message: str,
    reason: str,
) -> dict[str, Any]:
    policy = _mapping(router.get("model_policy"))
    lowered = f"{message}\n{reason}".lower()
    deep = bool(
        re.search(
            r"\b(deep|gruendlich|gründlich|architektur|architecture|security|review|alles|komplett|production|release)\b",
            lowered,
        )
    )
    light = bool(re.search(r"\b(kurz|quick|small|leicht|status)\b", lowered))

    model_key = "default_model"
    effort_key = "default_reasoning_effort"
    if deep:
        model_key = "deep_model"
        effort_key = "deep_reasoning_effort"
    elif light:
        model_key = "light_model"
        effort_key = "light_reasoning_effort"

    args: dict[str, Any] = {}
    model = _safe_policy_text(
        policy.get(model_key) or policy.get("default_model"),
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,127}$",
        max_len=128,
    )
    if model:
        args["model"] = model

    effort = _safe_policy_text(
        policy.get(effort_key) or policy.get("default_reasoning_effort"),
        pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$",
        max_len=32,
    )
    allowed_efforts = {
        str(item).strip()
        for item in _list(policy.get("verified_reasoning_efforts") or policy.get("allowed_reasoning_efforts"))
        if str(item).strip()
    }
    if effort and (not allowed_efforts or effort in allowed_efforts):
        args["reasoning_effort"] = effort

    sandbox = _safe_policy_text(
        policy.get("sandbox"),
        pattern=r"^(read-only|workspace-write|danger-full-access)$",
        max_len=32,
    )
    if sandbox:
        args["sandbox"] = sandbox

    approval_policy = _safe_policy_text(
        policy.get("approval_policy"),
        pattern=r"^(untrusted|on-failure|on-request|never)$",
        max_len=32,
    )
    if approval_policy:
        args["approval_policy"] = approval_policy

    resume_session_id = _configured_resume_session_id(router, source=source, session_key=session_key)
    if resume_session_id:
        args["resume_session_id"] = resume_session_id
    return args


def _is_self_repair_request(message: str) -> bool:
    text = (message or "").strip()
    if not text or not _SELF_REPAIR_HINTS.search(text):
        return False
    lowered = text.lower()
    return any(token in lowered for token in ("hermes", "gateway", "router", "agent", "capability"))


def _self_repair_settings(router: Mapping[str, Any]) -> tuple[bool, str, bool, str]:
    settings = _mapping(router.get("self_repair"))
    enabled = _truthy(settings.get("enabled"), default=_truthy(router.get("self_repair_enabled"), default=False))
    raw_workdir = settings.get("workdir") or settings.get("path") or router.get("self_repair_workdir")
    workdir = str(raw_workdir or "").strip()
    allow_dirty = _truthy(
        settings.get("allow_dirty"),
        default=_truthy(router.get("self_repair_allow_dirty"), default=False),
    )
    if not enabled:
        return False, "", allow_dirty, "Self-Repair ist operator-gated und nicht aktiviert."
    if not workdir:
        return False, "", allow_dirty, "Self-Repair braucht ein konfiguriertes HermesAgent-Git-Worktree."
    if _is_protected_auth_env_file_path(workdir):
        return False, "", allow_dirty, "Self-Repair-Workdir zeigt auf einen geschuetzten Auth-/Env-Pfad."
    path = Path(workdir).expanduser()
    if not path.is_absolute() or not path.is_dir() or not _is_git_worktree(path):
        return False, "", allow_dirty, "Self-Repair-Workdir ist kein bestehendes absolutes Git-Worktree."
    return True, str(path), allow_dirty, ""


def _build_self_repair_task(
    message: str,
    event_context: Mapping[str, Any] | None = None,
) -> str:
    context_block = _render_event_context(event_context)
    lines = [
        "Hermes self-repair workflow request from Discord.",
        "Scope: implement only the missing Hermes capability described by the user.",
        "Write or update focused regression tests for the changed path.",
        "Run the narrowest meaningful verification and report exact commands.",
        "Do not read auth or env files, do not log secrets, and do not change the main provider/runtime policy.",
        "Do not restart the Gateway or retry the original Discord request from inside this worker.",
        "",
        "Original Discord request:",
        _safe_context_text(message, limit=650),
    ]
    if context_block:
        lines.extend(["", "Discord event context:", context_block])
    task = "\n".join(line for line in lines if line is not None).strip()
    if len(task) > MAX_ROUTER_TASK_CHARS:
        task = task[:MAX_ROUTER_TASK_CHARS].rstrip() + "\n[truncated by Hermes router]"
    return task


def _self_repair_retry_message(message: str) -> str:
    match = _SELF_REPAIR_ORIGINAL_REQUEST_RE.search(message or "")
    if not match:
        return ""
    text = _safe_context_text(match.group(1), limit=650)
    if not text or _is_self_repair_request(text):
        return ""
    if _SELF_REPAIR_FORBIDDEN_HINTS.search(text):
        return ""
    if _SECRET_OR_AUTH_PATH_HINTS.search(text):
        return ""
    return text


def _maybe_self_repair(
    message: str,
    *,
    config: Mapping[str, Any] | None,
    session_key: str,
    event_context: Mapping[str, Any] | None = None,
) -> Optional[QwenCodexRouterDecision]:
    text = (message or "").strip()
    if not _is_self_repair_request(text):
        return None
    if _SELF_REPAIR_FORBIDDEN_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="self-repair request mentions a forbidden provider/runtime policy change",
            confidence=1.0,
            raw_route=ROUTE_SELF_REPAIR,
        )
    if _SECRET_READ_ACTIONS.search(text) and _SECRET_OR_AUTH_PATH_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="self-repair request asks to read or expose protected auth/env material",
            confidence=1.0,
            raw_route=ROUTE_SELF_REPAIR,
        )

    router = _router_config(config)
    ready, workdir, allow_dirty, problem = _self_repair_settings(router)
    self_repair_settings = _mapping(router.get("self_repair"))
    restart_after_success = _truthy(
        self_repair_settings.get("restart_after_success"),
        default=_truthy(router.get("self_repair_restart_after_success"), default=False),
    )
    retry_original_after_restart = _truthy(
        self_repair_settings.get("retry_original_after_restart"),
        default=_truthy(router.get("self_repair_retry_original_after_restart"), default=False),
    )
    retry_message = _self_repair_retry_message(text) if retry_original_after_restart else ""
    if not ready:
        return QwenCodexRouterDecision(
            route=ROUTE_SELF_REPAIR,
            reason=problem,
            confidence=1.0,
            raw_route=ROUTE_SELF_REPAIR,
            tool_args={
                "gated": True,
                "gate_reason": problem,
                "restart_after_success": restart_after_success,
                "retry_original_after_restart": bool(retry_message),
            },
        )

    timeout = _positive_int(
        self_repair_settings.get("timeout") or router.get("self_repair_timeout") or router.get("timeout"),
        default=DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=DEFAULT_TIMEOUT_SECONDS,
    )
    return QwenCodexRouterDecision(
        route=ROUTE_SELF_REPAIR,
        reason="operator-scoped Hermes self-repair delegation",
        confidence=1.0,
        task=_build_self_repair_task(text, event_context),
        workdir=workdir,
        expected_marker=_marker_for_message(f"self-repair:{text}", session_key),
        allow_dirty=allow_dirty,
        timeout=timeout,
        tool_args={
            "gated": False,
            "restart_after_success": restart_after_success,
            "retry_original_after_restart": bool(retry_message),
            "retry_message": retry_message,
        },
    )


def _configured_upload_workdirs(
    config: Mapping[str, Any] | None,
    source: SessionSource,
) -> list[Path]:
    router = _router_config(config)
    raw_workdirs: list[str] = []

    def add_raw(value: Any) -> None:
        for item in _listish(value):
            text = str(item).strip()
            if text and text not in raw_workdirs:
                raw_workdirs.append(text)

    pool_workdirs = {}
    for key in ("channel_workdir_pools", "workdir_pools"):
        pool_workdirs.update(_mapping(router.get(key)))
    for candidate in _candidate_channel_ids(source):
        add_raw(pool_workdirs.get(candidate))

    workdirs = {}
    for key in ("channel_workdirs", "workdirs"):
        workdirs.update(_mapping(router.get(key)))
    for candidate in _candidate_channel_ids(source):
        add_raw(workdirs.get(candidate))

    add_raw(router.get("default_workdir"))

    roots: list[Path] = []
    seen: set[str] = set()
    for raw in raw_workdirs:
        try:
            root = Path(raw).expanduser().resolve()
        except OSError:
            continue
        if not root.is_absolute() or not root.is_dir() or not _is_git_worktree(root):
            continue
        key = str(root)
        if key not in seen:
            roots.append(root)
            seen.add(key)
    return roots


def _path_is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _is_protected_auth_env_file_path(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    lowered = text.lower()
    if "$codex_home/auth.json" in lowered or "${codex_home}/auth.json" in lowered:
        return True
    if "$hermes_home/auth.json" in lowered or "${hermes_home}/auth.json" in lowered:
        return True
    if "$hermes_home/.env" in lowered or "${hermes_home}/.env" in lowered:
        return True
    parts = tuple(part.lower() for part in Path(text).expanduser().parts)
    return (
        len(parts) >= 2
        and (
            parts[-2:] == (".codex", "auth.json")
            or parts[-2:] == (".hermes", "auth.json")
            or parts[-2:] == (".hermes", ".env")
        )
    )


def _safe_upload_file(path: Path, roots: list[Path]) -> tuple[Optional[Path], str]:
    try:
        resolved = path.expanduser().resolve()
    except OSError as exc:
        return None, f"Pfad konnte nicht aufgeloest werden: {exc}"
    if _SECRET_OR_AUTH_PATH_HINTS.search(str(resolved)):
        return None, "protected auth/env path"
    if not any(_path_is_inside(resolved, root) for root in roots):
        return None, "file is outside configured scratch worktrees"
    if ".git" in resolved.parts:
        return None, "git metadata is not uploadable"
    if not resolved.is_file():
        return None, "file does not exist"
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        return None, f"Dateigroesse konnte nicht gelesen werden: {exc}"
    if size > DISCORD_SAFE_UPLOAD_MAX_BYTES:
        return None, "file is larger than the safe Discord smoke upload limit"
    return resolved, ""


def _relative_upload_label(path: Path, roots: list[Path]) -> str:
    for root in roots:
        try:
            return str(path.relative_to(root))
        except ValueError:
            continue
    return path.name


def _upload_name_candidates_from_text(message: str) -> list[str]:
    text = message or ""
    candidates: list[str] = []
    for match in _QUOTED_ABSOLUTE_PATH_RE.finditer(text):
        value = next((group for group in match.groups() if group), "")
        value = value.strip()
        if value and "." in Path(value).name:
            candidates.append(value)
    for match in _SIMPLE_ABSOLUTE_PATH_RE.finditer(text):
        value = match.group(1).strip().rstrip(".,;:!?)]}")
        if value:
            candidates.append(value)
    for match in _DISCORD_UPLOAD_FILENAME_RE.finditer(text):
        candidates.append(match.group(1).strip())

    deduped: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in deduped:
            deduped.append(candidate)
    return deduped


def _find_named_upload_candidates(names: list[str], roots: list[Path]) -> list[Path]:
    candidates: list[Path] = []
    for name in names:
        raw = Path(name).expanduser()
        probe_paths: list[Path] = []
        if raw.is_absolute():
            probe_paths.append(raw)
        elif ".." not in raw.parts and ".git" not in raw.parts:
            for root in roots:
                if len(raw.parts) > 1:
                    probe_paths.append(root / raw)
                else:
                    direct = root / raw.name
                    probe_paths.append(direct)
                    try:
                        for found in root.rglob(raw.name):
                            probe_paths.append(found)
                            if len(probe_paths) >= 64:
                                break
                    except OSError:
                        continue
        for probe in probe_paths:
            resolved, _problem = _safe_upload_file(probe, roots)
            if resolved is not None and resolved not in candidates:
                candidates.append(resolved)
    return candidates


def _changed_upload_candidates(roots: list[Path]) -> list[Path]:
    candidates: list[Path] = []
    for root in roots:
        try:
            completed = subprocess.run(
                ["git", "-C", str(root), "status", "--porcelain=v1", "-uall"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if completed.returncode != 0:
            continue
        for line in completed.stdout.splitlines():
            if len(line) < 4:
                continue
            rel = line[3:].strip()
            if " -> " in rel:
                rel = rel.split(" -> ", 1)[1].strip()
            if not rel:
                continue
            resolved, _problem = _safe_upload_file(root / rel, roots)
            if resolved is not None and resolved not in candidates:
                candidates.append(resolved)
    return candidates


def _git_status_relative_paths(workdir: Path) -> Optional[list[str]]:
    try:
        completed = subprocess.run(
            ["git", "-C", str(workdir), "status", "--porcelain=v1", "-uall"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None

    paths: list[str] = []
    for line in completed.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip()
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        rel = rel.strip().strip('"')
        if rel:
            paths.append(rel)
    return paths


def _artifact_registry_path() -> Path:
    override = os.getenv("HERMES_CODEX_ORCHESTRATOR_ARTIFACT_REGISTRY", "").strip()
    if not override:
        override = os.getenv("HERMES_QWEN_CODEX_ARTIFACT_REGISTRY", "").strip()
    if override:
        return Path(override).expanduser()
    hermes_home = os.getenv("HERMES_HOME", "").strip()
    if hermes_home:
        return Path(hermes_home).expanduser() / ARTIFACT_REGISTRY_FILENAME
    return PROJECT_HOME / "runtime" / "hermes" / ARTIFACT_REGISTRY_FILENAME


def _load_artifact_registry() -> dict[str, Any]:
    path = _artifact_registry_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"version": 1, "sessions": {}}
    except OSError as exc:
        logger.info("codex_orchestrator artifact_registry_read_failed path=%s error=%s", path, _redact(str(exc)))
        return {"version": 1, "sessions": {}}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.info("codex_orchestrator artifact_registry_parse_failed path=%s error=%s", path, _redact(str(exc)))
        return {"version": 1, "sessions": {}}
    if not isinstance(payload, dict):
        return {"version": 1, "sessions": {}}
    sessions = payload.get("sessions")
    if not isinstance(sessions, dict):
        payload["sessions"] = {}
    payload["version"] = 1
    return payload


def _save_artifact_registry(payload: dict[str, Any]) -> None:
    path = _artifact_registry_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f"{path.name}.tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(path)
    except OSError as exc:
        logger.info("codex_orchestrator artifact_registry_write_failed path=%s error=%s", path, _redact(str(exc)))


def _prune_artifact_sessions(sessions: dict[str, Any], now: float) -> dict[str, Any]:
    kept: list[tuple[str, dict[str, Any]]] = []
    for key, raw_entry in sessions.items():
        entry = raw_entry if isinstance(raw_entry, dict) else {}
        updated_at = float(entry.get("updated_at") or 0)
        if now - updated_at > ARTIFACT_REGISTRY_TTL_SECONDS:
            continue
        artifacts = [item for item in _list(entry.get("artifacts")) if isinstance(item, dict)]
        if not artifacts:
            continue
        kept.append((str(key), {"updated_at": updated_at, "artifacts": artifacts}))
    kept.sort(key=lambda item: float(item[1].get("updated_at") or 0), reverse=True)
    return dict(kept[:ARTIFACT_REGISTRY_MAX_SESSIONS])


def _is_marker_like_artifact(path: Path, expected_marker: str | None) -> bool:
    name = path.name
    if expected_marker and expected_marker in name:
        return True
    lowered = name.lower()
    if lowered.startswith("hermes-codex-smoke-"):
        return True
    if lowered.startswith("hermes_codex_smoke_"):
        return True
    return False


def _artifact_record_for_path(path: Path, root: Path) -> Optional[dict[str, Any]]:
    try:
        stat_result = path.stat()
        relative = str(path.relative_to(root))
    except (OSError, ValueError):
        return None
    return {
        "path": str(path),
        "relative_path": relative,
        "file_name": path.name,
        "workdir": str(root),
        "mtime": stat_result.st_mtime,
        "size": stat_result.st_size,
    }


def _changed_artifact_baseline(root: Path, expected_marker: str | None) -> dict[str, tuple[float, int]]:
    baseline: dict[str, tuple[float, int]] = {}
    if not root.is_dir() or not _is_git_worktree(root):
        return baseline
    for path in _changed_upload_candidates([root]):
        if _is_marker_like_artifact(path, expected_marker):
            continue
        try:
            stat_result = path.stat()
        except OSError:
            continue
        baseline[str(path)] = (stat_result.st_mtime, stat_result.st_size)
    return baseline


def _artifact_changed_after_baseline(
    record: Mapping[str, Any],
    baseline: Mapping[str, tuple[float, int]] | None,
) -> bool:
    if baseline is None:
        return True
    path = str(record.get("path") or "")
    if path not in baseline:
        return True
    before_mtime, before_size = baseline[path]
    after_mtime = float(record.get("mtime") or 0)
    after_size = int(record.get("size") or 0)
    return after_mtime > before_mtime or after_size != before_size


def _record_delegate_artifacts(
    *,
    session_key: str,
    workdir: str | None,
    expected_marker: str | None,
    payload: Mapping[str, Any],
    baseline: Mapping[str, tuple[float, int]] | None = None,
) -> list[dict[str, Any]]:
    if not session_key or not workdir:
        return []
    delegate_meta = _mapping(payload.get("codex_delegate"))
    if delegate_meta.get("expected_marker_found") is not True:
        return []
    try:
        root = Path(workdir).expanduser().resolve()
    except OSError:
        return []
    if not root.is_dir() or not _is_git_worktree(root):
        return []

    records: list[dict[str, Any]] = []
    for path in _changed_upload_candidates([root]):
        if _is_marker_like_artifact(path, expected_marker):
            continue
        record = _artifact_record_for_path(path, root)
        if record is not None and _artifact_changed_after_baseline(record, baseline):
            records.append(record)
    if not records:
        return []

    records.sort(key=lambda item: (float(item.get("mtime") or 0), str(item.get("path") or "")), reverse=True)
    now = time.time()
    registry = _load_artifact_registry()
    sessions = _prune_artifact_sessions(_mapping(registry.get("sessions")), now)
    existing_entry = _mapping(sessions.get(session_key))
    existing_records = [item for item in _list(existing_entry.get("artifacts")) if isinstance(item, dict)]
    combined_by_path: dict[str, dict[str, Any]] = {}
    for record in existing_records:
        raw_path = str(record.get("path") or "").strip()
        if raw_path:
            combined_by_path[raw_path] = record
    for record in records:
        raw_path = str(record.get("path") or "").strip()
        if raw_path:
            combined_by_path[raw_path] = record
    combined_records = list(combined_by_path.values())
    combined_records.sort(
        key=lambda item: (float(item.get("mtime") or 0), str(item.get("path") or "")),
        reverse=True,
    )
    sessions[session_key] = {
        "updated_at": now,
        "artifacts": combined_records[:ARTIFACT_REGISTRY_MAX_ARTIFACTS_PER_SESSION],
    }
    registry["version"] = 1
    registry["updated_at"] = now
    registry["sessions"] = sessions
    _save_artifact_registry(registry)
    logger.info(
        "codex_orchestrator artifact_registry_recorded session=%s count=%s workdir=%s",
        _redact(session_key),
        len(sessions[session_key]["artifacts"]),
        root,
    )
    return records[:ARTIFACT_REGISTRY_MAX_ARTIFACTS_PER_SESSION]


def _artifact_upload_candidates(session_key: str, roots: list[Path]) -> list[Path]:
    if not session_key:
        return []
    registry = _load_artifact_registry()
    entry = _mapping(_mapping(registry.get("sessions")).get(session_key))
    if not entry:
        return []
    updated_at = float(entry.get("updated_at") or 0)
    if time.time() - updated_at > ARTIFACT_REGISTRY_TTL_SECONDS:
        return []

    candidates: list[Path] = []
    for artifact in _list(entry.get("artifacts")):
        item = artifact if isinstance(artifact, dict) else {}
        raw_path = str(item.get("path") or "").strip()
        if not raw_path:
            continue
        resolved, _problem = _safe_upload_file(Path(raw_path), roots)
        if resolved is not None and resolved not in candidates:
            candidates.append(resolved)
    return candidates


def _managed_artifact_paths_for_workdir(workdir: Path) -> set[Path]:
    registry = _load_artifact_registry()
    sessions = _mapping(registry.get("sessions"))
    now = time.time()
    managed: set[Path] = set()
    for raw_entry in sessions.values():
        entry = raw_entry if isinstance(raw_entry, dict) else {}
        updated_at = float(entry.get("updated_at") or 0)
        if now - updated_at > ARTIFACT_REGISTRY_TTL_SECONDS:
            continue
        for artifact in _list(entry.get("artifacts")):
            item = artifact if isinstance(artifact, dict) else {}
            raw_path = str(item.get("path") or "").strip()
            if not raw_path:
                continue
            resolved, _problem = _safe_upload_file(Path(raw_path), [workdir])
            if resolved is not None:
                managed.add(resolved)
    return managed


def _worktree_dirty_only_managed_artifacts(workdir: Path) -> bool:
    rel_paths = _git_status_relative_paths(workdir)
    if rel_paths is None:
        return False
    if not rel_paths:
        return False
    managed = _managed_artifact_paths_for_workdir(workdir)
    if not managed:
        return False
    dirty_paths: set[Path] = set()
    for rel in rel_paths:
        try:
            dirty_paths.add((workdir / rel).resolve())
        except OSError:
            return False
    return bool(dirty_paths) and dirty_paths.issubset(managed)


def _upload_clarification_question(
    candidates: list[Path],
    roots: list[Path],
    *,
    missing_name: bool = False,
) -> str:
    if candidates:
        labels = ", ".join(f"`{_relative_upload_label(path, roots)}`" for path in candidates[:8])
        if len(candidates) > 8:
            labels += f", plus {len(candidates) - 8} weitere"
        return f"Welche Datei soll ich als Discord-Attachment hochladen? Gefunden: {labels}."
    if missing_name:
        return "Ich finde diese Datei nicht im konfigurierten Scratch-Worktree. Welchen Dateinamen soll ich hochladen?"
    return (
        "Welche Scratch-Datei soll ich als Discord-Attachment hochladen? "
        "Bitte nenne den Dateinamen im konfigurierten Scratch-Worktree."
    )


def _maybe_discord_file_upload(
    message: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
    session_key: str = "",
) -> Optional[QwenCodexRouterDecision]:
    text = (message or "").strip()
    if not text or not _DISCORD_FILE_UPLOAD_HINTS.search(text):
        return None
    if _SECRET_OR_AUTH_PATH_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="Discord file upload requested a protected auth/env path",
            confidence=1.0,
        )

    roots = _configured_upload_workdirs(config, source)
    if not roots:
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="Discord file upload needs a configured scratch worktree",
            confidence=1.0,
            clarification_question=(
                "Welcher konfigurierte Scratch-Worktree soll fuer den Discord-Datei-Upload verwendet werden?"
            ),
        )

    names = _upload_name_candidates_from_text(text)
    artifact_source = "explicit_name" if names else "git_status"
    if names:
        candidates = _find_named_upload_candidates(names, roots)
    else:
        candidates = _changed_upload_candidates(roots)
        artifact_candidates = _artifact_upload_candidates(session_key, roots)
        if len(candidates) != 1 and artifact_candidates:
            candidates = [artifact_candidates[0]]
            artifact_source = "artifact_registry"
    if len(candidates) == 1:
        file_path = candidates[0]
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_FILE_UPLOAD,
            reason="safe Discord upload of a scratch-worktree file",
            confidence=1.0,
            tool_name="discord",
            tool_args={
                "action": "send_document",
                "channel_id": str(getattr(source, "chat_id", "") or _current_discord_channel_id(source)),
                "file_path": str(file_path),
                "file_name": file_path.name,
                "artifact_source": artifact_source,
            },
        )

    return QwenCodexRouterDecision(
        route=ROUTE_ASK_CLARIFICATION,
        reason="Discord file upload needs exactly one safe scratch file",
        confidence=1.0,
        clarification_question=_upload_clarification_question(
            candidates,
            roots,
            missing_name=bool(names),
        ),
    )


def _discord_platform_toolsets(config: Mapping[str, Any] | None) -> set[str]:
    platform_toolsets = _mapping(_mapping(config).get("platform_toolsets"))
    return {str(item).strip() for item in _listish(platform_toolsets.get("discord")) if str(item).strip()}


def _discord_server_actions(config: Mapping[str, Any] | None) -> set[str]:
    discord = _mapping(_mapping(config).get("discord"))
    return {str(item).strip() for item in _listish(discord.get("server_actions")) if str(item).strip()}


def _discord_action_enabled(config: Mapping[str, Any] | None, action: str) -> bool:
    toolsets = _discord_platform_toolsets(config)
    actions = _discord_server_actions(config)
    required_toolset = "discord_admin" if action in _DISCORD_ADMIN_ACTIONS else "discord"
    return required_toolset in toolsets and action in actions


def _current_discord_channel_id(source: SessionSource) -> str:
    for value in (getattr(source, "chat_id", None), getattr(source, "parent_chat_id", None)):
        text = str(value or "").strip()
        if text and text.isdigit():
            return text
    return ""


def _current_discord_guild_id(source: SessionSource, config: Mapping[str, Any] | None) -> str:
    value = str(getattr(source, "guild_id", "") or "").strip()
    if value.isdigit():
        return value
    fallback = _discord_agent_fallback_config(config)
    manifest_path = _path_from_fallback_config(
        fallback.get("manifest"),
        DEFAULT_DISCORD_AGENT_MEMBERS_MANIFEST,
    )
    if _is_protected_auth_env_file_path(str(manifest_path)):
        return ""
    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return ""
    if not isinstance(raw_manifest, Mapping):
        return ""
    guild_id = str(raw_manifest.get("guild_id") or "").strip()
    return guild_id if guild_id.isdigit() else ""


def _discord_test_thread_name(message: str) -> str:
    match = _DISCORD_TEST_THREAD_NAME_RE.search(message or "")
    if not match:
        return ""
    return match.group(1)[:90]


def _discord_test_resource_name(message: str) -> str:
    match = _DISCORD_TEST_RESOURCE_NAME_RE.search(message or "")
    if not match:
        return ""
    return match.group(1)[:90]


def _discord_parent_category_id_from_message(message: str) -> str:
    text = message or ""
    match = re.search(
        r"\b(?:kategorie|category|parent)\b[^\d]{0,60}\b(\d{15,25})\b",
        text,
        re.IGNORECASE,
    )
    return match.group(1) if match else ""


def _discord_channel_id_from_message(message: str) -> str:
    for match in re.finditer(r"\b(\d{15,25})\b", message or ""):
        return match.group(1)
    return ""


def _discord_thread_id_from_message(message: str, source: SessionSource) -> str:
    for match in re.finditer(r"\b(\d{15,25})\b", message or ""):
        return match.group(1)
    return _current_discord_channel_id(source)


def _is_scoped_discord_thread_action(text: str) -> bool:
    lowered = (text or "").lower()
    return bool(
        _DISCORD_TEST_THREAD_NAME_RE.search(text or "")
        or "discord" in lowered
        or "test-thread" in lowered
        or "test thread" in lowered
        or "live-abnahme" in lowered
        or re.search(r"\b\d{15,25}\b", text or "")
    )


def _is_scoped_discord_resource_action(text: str) -> bool:
    lowered = (text or "").lower()
    return bool(
        _DISCORD_TEST_RESOURCE_NAME_RE.search(text or "")
        or "discord" in lowered
        or "live-abnahme" in lowered
    )


def _maybe_discord_test_action(
    message: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
) -> Optional[QwenCodexRouterDecision]:
    text = (message or "").strip()
    if not text:
        return None
    if _NON_DISCORD_PLATFORM_HINTS.search(text) and not re.search(r"\bdiscord\b", text, re.IGNORECASE):
        return None

    if _DISCORD_CREATE_THREAD_HINTS.search(text) and _is_scoped_discord_thread_action(text):
        name = _discord_test_thread_name(text)
        if not name:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord thread test action needs a safe test thread name",
                confidence=1.0,
                clarification_question=(
                    "Bitte nenne einen Test-Thread-Namen, der mit hermes-live-abnahme-test beginnt."
                ),
            )
        if not _discord_action_enabled(config, "create_thread"):
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason="Discord create_thread is not enabled by platform toolset and server_actions",
                confidence=1.0,
            )
        channel_id = _current_discord_channel_id(source)
        if not channel_id:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord create_thread needs a numeric channel_id",
                confidence=1.0,
                clarification_question="In welchem Discord-Channel soll ich den Test-Thread erstellen?",
            )
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_ACTION,
            reason="operator-scoped Discord test thread creation",
            confidence=1.0,
            tool_name="discord",
            tool_args={
                "action": "create_thread",
                "channel_id": channel_id,
                "name": name,
                "auto_archive_duration": 60,
            },
        )

    if _DISCORD_ARCHIVE_THREAD_HINTS.search(text) and _is_scoped_discord_thread_action(text):
        thread_id = _discord_thread_id_from_message(text, source)
        if not thread_id:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord archive_thread needs a numeric thread_id",
                confidence=1.0,
                clarification_question="Welche numerische Discord-Thread-ID soll ich archivieren?",
            )
        if not _discord_action_enabled(config, "archive_thread"):
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason="Discord archive_thread is not enabled by platform toolset and server_actions",
                confidence=1.0,
            )
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_ACTION,
            reason="operator-scoped Discord test thread archive",
            confidence=1.0,
            tool_name="discord",
            tool_args={"action": "archive_thread", "channel_id": thread_id},
        )

    if _DISCORD_DELETE_CHANNEL_HINTS.search(text) and _DISCORD_TEST_RESOURCE_NAME_RE.search(text):
        name = _discord_test_resource_name(text)
        channel_id = _discord_channel_id_from_message(text)
        if not channel_id:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord delete_channel needs a numeric channel_id",
                confidence=1.0,
                clarification_question="Welche numerische Discord-Channel-ID soll ich fuer die Test-Bereinigung loeschen?",
            )
        if not _discord_action_enabled(config, "delete_channel"):
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason="Discord delete_channel is not enabled by platform toolset and server_actions",
                confidence=1.0,
            )
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_ACTION,
            reason="operator-scoped Discord test channel cleanup",
            confidence=1.0,
            tool_name="discord_admin",
            tool_args={
                "action": "delete_channel",
                "channel_id": channel_id,
                "expected_name_prefix": "hermes-live-abnahme-test",
            },
        )

    if (
        _DISCORD_CREATE_CATEGORY_HINTS.search(text)
        and not _DISCORD_CREATE_TEXT_CHANNEL_HINTS.search(text)
        and _is_scoped_discord_resource_action(text)
    ):
        name = _discord_test_resource_name(text)
        if not name:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord category test action needs a safe test category name",
                confidence=1.0,
                clarification_question=(
                    "Bitte nenne einen Test-Kategorie-Namen, der mit hermes-live-abnahme-test beginnt."
                ),
            )
        if not _discord_action_enabled(config, "create_category"):
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason="Discord create_category is not enabled by platform toolset and server_actions",
                confidence=1.0,
            )
        guild_id = _current_discord_guild_id(source, config)
        if not guild_id:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord create_category needs a numeric guild_id",
                confidence=1.0,
                clarification_question="Welche numerische Discord-Server-ID soll ich fuer die Test-Kategorie verwenden?",
            )
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_ACTION,
            reason="operator-scoped Discord test category creation",
            confidence=1.0,
            tool_name="discord_admin",
            tool_args={
                "action": "create_category",
                "guild_id": guild_id,
                "name": name,
            },
        )

    if _DISCORD_CREATE_TEXT_CHANNEL_HINTS.search(text) and _is_scoped_discord_resource_action(text):
        name = _discord_test_resource_name(text)
        if not name:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord text channel test action needs a safe test channel name",
                confidence=1.0,
                clarification_question=(
                    "Bitte nenne einen Test-Kanal-Namen, der mit hermes-live-abnahme-test beginnt."
                ),
            )
        if not _discord_action_enabled(config, "create_text_channel"):
            return QwenCodexRouterDecision(
                route=ROUTE_HOLD_FOR_HUMAN,
                reason="Discord create_text_channel is not enabled by platform toolset and server_actions",
                confidence=1.0,
            )
        guild_id = _current_discord_guild_id(source, config)
        if not guild_id:
            return QwenCodexRouterDecision(
                route=ROUTE_ASK_CLARIFICATION,
                reason="Discord create_text_channel needs a numeric guild_id",
                confidence=1.0,
                clarification_question="Welche numerische Discord-Server-ID soll ich fuer den Test-Kanal verwenden?",
            )
        tool_args = {
            "action": "create_text_channel",
            "guild_id": guild_id,
            "name": name,
        }
        parent_id = _discord_parent_category_id_from_message(text)
        if parent_id:
            tool_args["parent_id"] = parent_id
        return QwenCodexRouterDecision(
            route=ROUTE_DISCORD_ACTION,
            reason="operator-scoped Discord test text channel creation",
            confidence=1.0,
            tool_name="discord_admin",
            tool_args=tool_args,
        )

    return None


def _select_configured_pool_workdir(workdirs: list[str], *, allow_dirty: bool) -> tuple[Optional[str], bool, str]:
    first_candidate = workdirs[0] if workdirs else None
    valid_dirty: list[str] = []
    managed_dirty: list[str] = []
    for raw in workdirs:
        path = Path(raw).expanduser()
        if not path.is_absolute() or not path.is_dir() or not _is_git_worktree(path):
            continue
        if allow_dirty or not _worktree_dirty(path):
            return str(path), allow_dirty, ""
        valid_dirty.append(str(path))
        if _worktree_dirty_only_managed_artifacts(path):
            managed_dirty.append(str(path))
    if valid_dirty and len(managed_dirty) == len(valid_dirty):
        return managed_dirty[0], True, ""
    if valid_dirty:
        return None, False, "all configured Codex scratch workdirs are dirty"
    return first_candidate, allow_dirty, ""


def _codex_workdir_clarification_question(reason: str = "") -> str:
    if "dirty" in (reason or "").lower():
        return (
            "Alle konfigurierten Codex-Scratch-Worktrees haben uncommitted oder untracked "
            "Aenderungen. Bitte sende ein sauberes absolutes Git-Worktree, bereinige einen "
            "Scratch-Worktree, oder bestaetige operator-gated allow_dirty=true fuer genau "
            "diesen Auftrag. Welches saubere absolute Git-Worktree soll ich verwenden?"
        )
    return "Welches absolute Git-Worktree soll ich fuer diese Codex-Aufgabe verwenden?"


def _channel_allow_dirty(router: Mapping[str, Any], channel_id: str) -> bool:
    allow_dirty_channels = {str(item).strip() for item in _list(router.get("allow_dirty_channels"))}
    if channel_id in allow_dirty_channels:
        return True
    channel_allow_dirty = _mapping(router.get("channel_allow_dirty"))
    return _truthy(channel_allow_dirty.get(channel_id), default=False)


def _is_git_worktree(workdir: Path) -> bool:
    try:
        completed = subprocess.run(
            ["git", "-C", str(workdir), "rev-parse", "--is-inside-work-tree"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and completed.stdout.strip().lower() == "true"


def _worktree_dirty(workdir: Path) -> bool:
    rel_paths = _git_status_relative_paths(workdir)
    return rel_paths is None or bool(rel_paths)


def _path_candidates_from_text(message: str) -> list[str]:
    text = message or ""
    candidates: list[str] = []
    for match in _QUOTED_ABSOLUTE_PATH_RE.finditer(text):
        value = next((group for group in match.groups() if group), "")
        value = value.strip()
        if value.startswith("/"):
            candidates.append(value)
    for match in _SIMPLE_ABSOLUTE_PATH_RE.finditer(text):
        value = match.group(1).strip().rstrip(".,;:!?)]}")
        if value.startswith("/"):
            candidates.append(value)
    deduped: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in deduped:
            deduped.append(candidate)
    return deduped


def _without_path_candidates(message: str, candidates: list[str]) -> str:
    text = message or ""
    for candidate in sorted(candidates, key=len, reverse=True):
        text = text.replace(f"`{candidate}`", " ")
        text = text.replace(f'"{candidate}"', " ")
        text = text.replace(f"'{candidate}'", " ")
        text = text.replace(candidate, " ")
    text = re.sub(r"\b(?:git[- ]?worktree|worktree|pfad|path)\b\s*:?", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:nutze|verwende|use|using|in|im|unter|at)\b\s*$", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:und|and)\b\s*$", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    if candidates:
        text = re.sub(
            r"^(?:bitte\s+)?(?:nutze|verwende|use|using)\s+(?:und|and)\s+",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(r"^(?:und|and)\s+", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+", " ", text).strip(" ,.;:-")
    return text


def resolve_user_supplied_git_worktree(message: str) -> tuple[Optional[str], str]:
    """Resolve an explicit Git worktree path from a clarification reply."""
    text = (message or "").strip()
    if not text:
        return None, "missing absolute Git worktree path"
    if _SECRET_OR_AUTH_PATH_HINTS.search(text):
        return None, "protected auth/env path"
    for candidate in _path_candidates_from_text(text):
        workdir = Path(candidate).expanduser()
        if workdir.is_absolute() and workdir.is_dir() and _is_git_worktree(workdir):
            return str(workdir), ""
    return None, "reply does not contain an existing absolute Git worktree"


def _followup_worker_message(
    pending_message: str,
    workdir_reply: str,
    *,
    event_context: Mapping[str, Any] | None,
) -> str:
    candidates = _path_candidates_from_text(workdir_reply)
    cleaned = _without_path_candidates(workdir_reply, candidates)
    if _is_media_only_message(pending_message, event_context):
        return cleaned or pending_message

    pending = (pending_message or "").strip()
    if not cleaned or cleaned == pending:
        return pending_message
    return f"{pending}\n\nFollow-up instructions after workdir clarification:\n{cleaned}"


def _marker_for_message(message: str, session_key: str) -> str:
    digest = hashlib.sha256(f"{session_key}\0{message}".encode("utf-8")).hexdigest()[:12].upper()
    return f"{DEFAULT_EXPECTED_MARKER_PREFIX}_{digest}_OK"


def _task_for_codex(message: str, event_context: Mapping[str, Any] | None = None) -> str:
    text = (message or "").strip()
    guidance = _codex_task_guidance(text)
    context_block = _render_event_context(event_context)
    task = _render_codex_task(user_text=text, guidance=guidance, context_block=context_block)
    if len(task) <= MAX_ROUTER_TASK_CHARS:
        return task

    fixed = _render_codex_task(user_text="", guidance=guidance, context_block=context_block)
    available_text = max(160, MAX_ROUTER_TASK_CHARS - len(fixed) - 32)
    if len(text) > available_text:
        text = text[:available_text].rstrip() + "\n[truncated by Hermes router]"
    task = _render_codex_task(user_text=text, guidance=guidance, context_block=context_block)
    if len(task) <= MAX_ROUTER_TASK_CHARS:
        return task

    available_context = max(240, len(context_block) - (len(task) - MAX_ROUTER_TASK_CHARS) - 32)
    if context_block and len(context_block) > available_context:
        context_block = context_block[:available_context].rstrip() + "\n[truncated by Hermes router]"
    task = _render_codex_task(user_text=text, guidance=guidance, context_block=context_block)
    if len(task) <= MAX_ROUTER_TASK_CHARS:
        return task

    fixed = _render_codex_task(user_text="", guidance=guidance, context_block=context_block)
    available_text = max(80, MAX_ROUTER_TASK_CHARS - len(fixed) - 32)
    if len(text) > available_text:
        text = text[:available_text].rstrip() + "\n[truncated by Hermes router]"
    task = _render_codex_task(user_text=text, guidance=guidance, context_block=context_block)
    if len(task) > MAX_ROUTER_TASK_CHARS:
        task = task[:MAX_ROUTER_TASK_CHARS].rstrip() + "\n[truncated by Hermes router]"
    return task


def _safe_context_text(value: Any, *, limit: int = 800) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = _redact(text)
    if len(text) > limit:
        text = text[:limit].rstrip() + "\n[truncated by Hermes router]"
    return text


def _render_event_context(event_context: Mapping[str, Any] | None) -> str:
    ctx = _mapping(event_context)
    lines: list[str] = []
    media_items = _list(ctx.get("media"))
    if media_items:
        lines.append("Media attachments available to the worker:")
        for index, item in enumerate(media_items[:8], start=1):
            if not isinstance(item, Mapping):
                continue
            path = _safe_context_text(item.get("agent_path") or item.get("path"), limit=500)
            media_type = _safe_context_text(item.get("media_type"), limit=120)
            message_type = _safe_context_text(item.get("message_type"), limit=120)
            if path:
                suffix = ""
                if media_type:
                    suffix += f", media_type={media_type}"
                if message_type:
                    suffix += f", message_type={message_type}"
                lines.append(f"- #{index}: path={path}{suffix}")
        if len(media_items) > 8:
            lines.append(f"- [plus {len(media_items) - 8} more attachment(s), omitted]")
    reply_text = _safe_context_text(ctx.get("reply_to_text"), limit=500)
    if reply_text:
        lines.append(f'Reply context: "{reply_text}"')
    channel_context = _safe_context_text(ctx.get("channel_context"), limit=1200)
    if channel_context:
        lines.append("Recent channel context:")
        lines.append(channel_context)
    return "\n".join(lines)


def route_discord_message(
    message: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
    session_key: str = "",
    event_context: Mapping[str, Any] | None = None,
) -> QwenCodexRouterDecision:
    """Return the gateway action for a Discord message.

    In cleanstart mode, ordinary chat is rendered deterministically by the
    gateway instead of falling through to the Hermes main model. Legacy
    `codex_orchestrator` config keeps the old `answer_local` compatibility route.
    """
    if getattr(source, "platform", None) != Platform.DISCORD:
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="non-discord source",
            confidence=1.0,
        )
    if not _is_enabled(config):
        return QwenCodexRouterDecision(
            route=ROUTE_ANSWER_LOCAL,
            reason="router disabled",
            confidence=1.0,
        )
    if _event_context_has_forbidden_paths(event_context):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="Discord event context contains a protected auth/env path",
            confidence=1.0,
        )
    fallback_decision = _maybe_discord_agent_fallback(
        message,
        source=source,
        config=config,
        session_key=session_key,
        event_context=event_context,
    )
    if fallback_decision is not None:
        return fallback_decision
    if _is_media_only_message(message, event_context):
        workdir_value, _allow_dirty, _workdir_problem = _configured_workdir(config, source, message=message)
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="Discord attachment/media event lacks a clear user instruction",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_media_clarification_question(
                has_workdir_hint=bool(workdir_value),
            ),
        )

    self_repair = _maybe_self_repair(
        message,
        config=config,
        session_key=session_key,
        event_context=event_context,
    )
    if self_repair is not None:
        return self_repair

    discord_action = _maybe_discord_test_action(
        message,
        source=source,
        config=config,
    )
    if discord_action is not None:
        return discord_action

    decision = classify_message(message)
    if decision.route == ROUTE_HOLD_FOR_HUMAN:
        return decision

    discord_file_upload = _maybe_discord_file_upload(
        message,
        source=source,
        config=config,
        session_key=session_key,
    )
    if discord_file_upload is not None:
        return discord_file_upload

    if decision.route == ROUTE_ANSWER_LOCAL and _cleanstart_enabled(config):
        return _local_conversation_decision(message, decision)

    if decision.route != ROUTE_DELEGATE_CODEX:
        return decision

    workdir_value, allow_dirty, workdir_problem = _configured_workdir(config, source, message=message)
    if not workdir_value:
        reason = workdir_problem or "missing configured absolute Git worktree for Codex delegation"
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=reason,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(reason),
        )
    if _is_protected_auth_env_file_path(str(workdir_value)):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="configured Codex workdir points at a protected auth/env path",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
        )
    workdir = Path(workdir_value).expanduser()
    if not workdir.is_absolute() or not workdir.is_dir() or not _is_git_worktree(workdir):
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="configured Codex workdir is not an existing absolute Git worktree",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(),
        )
    if not allow_dirty and _worktree_dirty(workdir):
        reason = "configured Codex workdir has uncommitted or untracked changes"
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=reason,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=_codex_workdir_clarification_question(reason),
        )

    router = _router_config(config)
    timeout = _positive_int(
        router.get("timeout"),
        default=DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=DEFAULT_TIMEOUT_SECONDS,
    )
    worker_args = _worker_policy_args(
        router,
        source=source,
        session_key=session_key,
        message=message,
        reason=decision.reason,
    )
    return QwenCodexRouterDecision(
        route=ROUTE_DELEGATE_CODEX,
        reason=decision.reason,
        confidence=decision.confidence,
        task=_task_for_codex(message, event_context),
        workdir=str(workdir),
        expected_marker=_marker_for_message(message, session_key),
        allow_dirty=allow_dirty,
        timeout=timeout,
        tool_args=_operator_workbench_tool_args(config, str(workdir)),
        worker_args=worker_args,
    )


def route_discord_workdir_followup(
    pending_message: str,
    workdir_reply: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
    session_key: str = "",
    event_context: Mapping[str, Any] | None = None,
) -> QwenCodexRouterDecision:
    """Route a reply to a previous "which Git worktree?" clarification."""
    if _is_sensitive_or_forbidden(workdir_reply):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="sensitive, destructive, auth, or forbidden provider/runtime request",
            confidence=1.0,
        )
    workdir, problem = resolve_user_supplied_git_worktree(workdir_reply)
    if problem == "protected auth/env path":
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="reply contains a protected auth/env path",
            confidence=1.0,
        )
    if not workdir:
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason=problem,
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question=(
                "Bitte sende den absoluten Pfad zu einem bestehenden Git-Worktree fuer diese Codex-Aufgabe."
            ),
        )

    cfg = dict(_mapping(config))
    router = dict(_router_config(cfg))
    router["default_workdir"] = workdir
    cfg[ROUTER_CONFIG_KEY] = router
    worker_message = _followup_worker_message(
        pending_message,
        workdir_reply,
        event_context=event_context,
    )
    return route_discord_message(
        worker_message,
        source=source,
        config=cfg,
        session_key=session_key,
        event_context=event_context,
    )


def route_discord_media_intent_followup(
    intent_reply: str,
    *,
    source: SessionSource,
    config: Mapping[str, Any] | None,
    session_key: str = "",
    event_context: Mapping[str, Any] | None = None,
) -> QwenCodexRouterDecision:
    """Route a reply to a previous "what should I do with the attachment?" question."""
    text = (intent_reply or "").strip()
    if _is_sensitive_or_forbidden(text):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="sensitive, destructive, auth, or forbidden provider/runtime request",
            confidence=1.0,
        )
    if _event_context_has_forbidden_paths(event_context):
        return QwenCodexRouterDecision(
            route=ROUTE_HOLD_FOR_HUMAN,
            reason="Discord event context contains a protected auth/env path",
            confidence=1.0,
        )
    if not text:
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="attachment/media follow-up lacks a clear user instruction",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question="Was soll ich mit dem Anhang machen?",
        )
    if not _event_context_has_media(event_context):
        return route_discord_message(
            text,
            source=source,
            config=config,
            session_key=session_key,
            event_context=event_context,
        )

    local_decision = classify_message(text)
    if local_decision.route == ROUTE_HOLD_FOR_HUMAN:
        return local_decision
    if local_decision.route == ROUTE_ANSWER_LOCAL and not _MEDIA_INTENT_HINTS.search(text):
        return QwenCodexRouterDecision(
            route=ROUTE_ASK_CLARIFICATION,
            reason="attachment/media follow-up lacks a clear worker instruction",
            confidence=1.0,
            raw_route=ROUTE_DELEGATE_CODEX,
            clarification_question="Was soll ich mit dem Anhang machen?",
        )

    worker_message = text
    if local_decision.route == ROUTE_ANSWER_LOCAL:
        worker_message = f"Analysiere den Anhang: {text}"
    return route_discord_message(
        worker_message,
        source=source,
        config=config,
        session_key=session_key,
        event_context=event_context,
    )


def _redact(text: str) -> str:
    out = text or ""
    for pattern in _SECRET_REDACTION_PATTERNS:
        out = pattern.sub("[REDACTED]", out)
    return out


def _agent_result(
    final_response: str,
    *,
    route: str,
    decision: QwenCodexRouterDecision,
    tool_payload: Optional[dict[str, Any]] = None,
    payload_tool_name: str = "codex_delegate",
) -> dict[str, Any]:
    state = STATE_BY_ROUTE.get(route, STATE_FAILED_FINAL)
    tools: list[dict[str, Any]] = [
        {
            "name": ORCHESTRATOR_TOOL_NAME,
            "route": route,
            "state": state,
            "reason": decision.reason,
            "confidence": decision.confidence,
            "capability": _capability_for_decision(decision),
        }
    ]
    if decision.specialist_profile:
        tools[0]["specialist"] = {
            "surface": decision.specialist_surface,
            "agent_id": decision.specialist_agent_id,
            "alias": decision.specialist_alias,
            "display_name": decision.specialist_display_name,
            "profile": decision.specialist_profile,
            "skills": list(decision.specialist_skills),
            "right_sidebar_member": False,
        }
    if tool_payload is not None:
        tools.append({"name": payload_tool_name, "result": tool_payload})
    return {
        "final_response": final_response,
        "messages": [],
        "api_calls": 0,
        "tools": tools,
        "orchestrator": {
            "name": ORCHESTRATOR_TOOL_NAME,
            "state": state,
            "route": route,
            "legacy_compatibility": LEGACY_ORCHESTRATOR_TOOL_NAME,
        },
        "completed": route not in {ROUTE_HOLD_FOR_HUMAN, ROUTE_IGNORE},
    }


def _parse_delegate_result(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
    except (TypeError, json.JSONDecodeError):
        return {"status": "error", "error": "codex_delegate returned non-JSON output"}
    return parsed if isinstance(parsed, dict) else {"output": parsed}


def _delegate_expected_marker_found(payload: Mapping[str, Any]) -> bool:
    return _mapping(payload.get("codex_delegate")).get("expected_marker_found") is True


def _delegate_result_is_start_error(payload: Mapping[str, Any]) -> bool:
    return str(payload.get("status") or "").lower() == "error"


def _should_retry_unverified_delegate(payload: Mapping[str, Any], decision: QwenCodexRouterDecision) -> bool:
    return (
        decision.route in {ROUTE_DELEGATE_CODEX, ROUTE_SELF_REPAIR}
        and bool(decision.workdir)
        and not _delegate_result_is_start_error(payload)
        and not _delegate_expected_marker_found(payload)
    )


def _build_delegate_recovery_task(original_task: str, payload: Mapping[str, Any]) -> str:
    delegate_meta = _mapping(payload.get("codex_delegate"))
    next_action = _redact(str(delegate_meta.get("next_action") or payload.get("next_action") or "")).strip()
    previous_output = _redact(str(payload.get("output") or "")).strip()
    if len(next_action) > 180:
        next_action = next_action[:180].rstrip() + "... [truncated]"
    if len(previous_output) > 240:
        previous_output = previous_output[:240].rstrip() + "... [truncated]"

    lines = [
        "Recovery retry after an unverified Codex delegation.",
        "The previous attempt did not produce the verified success marker.",
        "Inspect state, run focused verification, repair only if needed.",
        "Do not claim success unless complete and verified.",
        "",
        "Original task:",
        original_task.strip()[:450],
    ]
    if next_action:
        lines.extend(["", "Previous next action:", next_action[:400]])
    if previous_output:
        lines.extend(["", "Previous output preview:", previous_output])
    task = "\n".join(lines).strip()
    if len(task) > MAX_DELEGATE_RECOVERY_TASK_CHARS:
        task = task[:MAX_DELEGATE_RECOVERY_TASK_CHARS].rstrip() + "\n[truncated by Hermes router]"
    return task


def _artifact_response_label(artifact: Mapping[str, Any]) -> str:
    relative = _redact(str(artifact.get("relative_path") or artifact.get("file_name") or "")).strip()
    if relative:
        return relative
    return _redact(str(artifact.get("path") or "Artefakt")).strip()


def _render_codex_success_response(payload: Mapping[str, Any], *, workdir: str | None = None) -> str:
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    lines = ["Codex CLI hat die Aufgabe abgeschlossen."]
    if artifacts:
        labels = ", ".join(f"`{_artifact_response_label(item)}`" for item in artifacts[:5])
        if len(artifacts) > 5:
            labels += f", plus {len(artifacts) - 5} weitere"
        lines.append(f"Geaenderte Artefakte: {labels}")
        artifact_workdir = _redact(str(artifacts[0].get("workdir") or workdir or "")).strip()
        if artifact_workdir:
            lines.append(f"Worktree: `{artifact_workdir}`")
        lines.append("Pruefung: Worker-Abschluss wurde bestaetigt.")
        lines.append("Naechster Schritt: Du kannst die Datei als Attachment hochladen oder den Scratch bereinigen.")
    elif workdir:
        lines.append(f"Worktree: `{_redact(str(workdir))}`")
        lines.append("Pruefung: Worker-Abschluss wurde bestaetigt.")
    else:
        lines.append("Pruefung: Worker-Abschluss wurde bestaetigt.")
    return "\n".join(lines)


def _render_delegate_start_error(error: str) -> str:
    if "task is too long for codex_delegate" in error.lower():
        return (
            "Codex-Delegation konnte nicht gestartet werden, weil die interne "
            "Worker-Aufgabe zu lang war. Ursache: Der Router hat zu viel Kontext "
            "fuer einen einzelnen Codex-Auftrag uebergeben."
        )
    return error or "Codex CLI delegation failed."


def _render_codex_response(payload: dict[str, Any], marker: str, *, workdir: str | None = None) -> str:
    recovery = _mapping(payload.get("recovery"))
    if recovery.get("attempted") is True and recovery.get("start_error") is True:
        next_action = _redact(
            str(recovery.get("previous_next_action") or recovery.get("next_action") or "")
        ).strip()
        base = (
            "Codex CLI hat die Aufgabe nicht sicher verifiziert. "
            "Ursache: Der erwartete Erfolgsmarker wurde in der ersten Ausfuehrung nicht gefunden. "
            "Der Reparaturversuch konnte nicht gestartet werden; ich gebe deshalb keinen Erfolg aus."
        )
        if next_action:
            return f"{base}\nNaechster Schritt: {next_action}"
        return base

    if str(payload.get("status") or "").lower() == "error":
        error = _render_delegate_start_error(_redact(str(payload.get("error") or "")))
        next_action = _redact(str(payload.get("next_action") or "")).strip()
        if next_action:
            return f"Codex CLI wurde nicht gestartet: {error}\nNaechster Schritt: {next_action}"
        return f"Codex CLI wurde nicht gestartet: {error}"

    delegate_meta = _mapping(payload.get("codex_delegate"))
    if delegate_meta.get("expected_marker_found") is True:
        return _render_codex_success_response(payload, workdir=workdir)

    next_action = _redact(str(delegate_meta.get("next_action") or "")).strip()
    if recovery.get("attempted") is True:
        base = (
            "Codex CLI hat die Aufgabe auch nach einem Reparaturversuch nicht sicher verifiziert. "
            "Ich gebe deshalb keinen Erfolg aus."
        )
    else:
        base = "Codex CLI hat die Aufgabe nicht sicher verifiziert. Ich gebe deshalb keinen Erfolg aus."
    if next_action:
        return f"{base}\nNaechster Schritt: {next_action}"
    return base


def _operator_workbench_validation_config_from_decision(
    decision: QwenCodexRouterDecision,
) -> dict[str, Any]:
    args = _mapping(decision.tool_args)
    validation = _mapping(args.get("operator_workbench_validation"))
    if not _truthy(validation.get("enabled"), default=False):
        return {}
    return validation


def _artifact_record_is_markdown(artifact: Mapping[str, Any]) -> bool:
    for key in ("relative_path", "file_name", "path"):
        value = str(artifact.get(key) or "").strip().lower()
        if value.endswith(".md"):
            return True
    return False


def _artifact_record_relative_path(artifact: Mapping[str, Any]) -> str:
    return str(artifact.get("relative_path") or artifact.get("file_name") or artifact.get("path") or "").strip()


def _normalize_artifact_relative_path(value: str) -> str:
    normalized = value.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _artifact_record_normalized_relative_path(artifact: Mapping[str, Any]) -> str:
    return _normalize_artifact_relative_path(_artifact_record_relative_path(artifact))


def _read_artifact_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _artifact_body(text: str) -> str:
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", 4)
    if end == -1:
        return text
    return text[end + 5 :]


def _markdown_section_text(text: str, section_name: str) -> str:
    current = ""
    lines: list[str] = []
    for line in _artifact_body(text).splitlines():
        if line.startswith("## "):
            if current == section_name:
                break
            current = line[3:].strip()
            continue
        if current == section_name:
            lines.append(line)
    return "\n".join(lines).strip()


def _artifact_manifest_paths(manifest: str) -> list[str]:
    paths: list[str] = []
    for line in manifest.splitlines():
        cleaned = line.strip().lstrip("-*").strip()
        for match in _MARKDOWN_ARTIFACT_PATH_RE.finditer(cleaned):
            path = _normalize_artifact_relative_path(match.group(1))
            if path and path not in paths:
                paths.append(path)
    return paths


def _read_artifact_frontmatter(path: Path) -> dict[str, str]:
    text = _read_artifact_text(path)
    if not text:
        return {}
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}
    values: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip()
    return values


def _changed_ops_report_artifact_error(payload: Mapping[str, Any]) -> str:
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    ops_records: list[Mapping[str, Any]] = []
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.startswith("ops/reports/") or not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_type == "ops-report":
            ops_records.append(artifact)
    if not ops_records:
        return "Marketing-team daily/status delegate must change an ops/reports/*.md ops-report artifact."
    return ""


def _changed_markdown_artifact_types_by_relative_path(
    artifacts: list[Mapping[str, Any]],
) -> dict[str, str]:
    types_by_path: dict[str, str] = {}
    for artifact in artifacts:
        relative = _artifact_record_normalized_relative_path(artifact)
        if not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if relative and artifact_type:
            types_by_path[relative] = artifact_type
    return types_by_path


def _limited_csv(values: list[str], limit: int = 5) -> str:
    if len(values) <= limit:
        return ", ".join(values)
    return ", ".join(values[:limit]) + f", plus {len(values) - limit} more"


def _unsafe_manifest_relative_path(relative: str) -> bool:
    path = Path(relative)
    return relative.startswith("/") or path.is_absolute() or ".." in path.parts


def _changed_marketing_team_manifest_support_error(
    team_run_records: list[Mapping[str, Any]],
    artifacts: list[Mapping[str, Any]],
) -> str:
    changed_types_by_path = _changed_markdown_artifact_types_by_relative_path(artifacts)
    required_types = set(_MARKETING_TEAM_REQUIRED_SUPPORT_ARTIFACT_TYPES)
    best_error = ""
    for record in team_run_records:
        text = _read_artifact_text(Path(str(record.get("path") or "")))
        manifest_paths = _artifact_manifest_paths(_markdown_section_text(text, "Artifact Manifest"))
        if not manifest_paths:
            best_error = (
                "Marketing-team delegate must change an Artifact Manifest with support artifact paths "
                "in the same run."
            )
            continue
        unsafe_paths = [path for path in manifest_paths if _unsafe_manifest_relative_path(path)]
        safe_manifest_paths = [path for path in manifest_paths if path not in unsafe_paths]
        missing_paths = [path for path in safe_manifest_paths if path not in changed_types_by_path]
        changed_manifest_types = {
            changed_types_by_path[path]
            for path in safe_manifest_paths
            if path in changed_types_by_path
        }
        missing_types = [
            artifact_type
            for artifact_type in _MARKETING_TEAM_REQUIRED_SUPPORT_ARTIFACT_TYPES
            if artifact_type not in changed_manifest_types
        ]
        if not unsafe_paths and not missing_paths and not required_types.difference(changed_manifest_types):
            return ""
        details: list[str] = []
        if unsafe_paths:
            details.append(f"unsafe manifest paths: {_limited_csv(unsafe_paths)}")
        if missing_paths:
            details.append(f"missing changed manifest paths: {_limited_csv(missing_paths)}")
        if missing_types:
            details.append(f"missing changed artifact types: {_limited_csv(missing_types)}")
        best_error = (
            "Marketing-team delegate must change every Artifact Manifest support artifact "
            f"in the same run; {'; '.join(details)}."
        )
    return best_error


def _changed_marketing_team_artifact_error(payload: Mapping[str, Any], artifact_mode: str = "") -> str:
    if artifact_mode == "godmode":
        required_types = {
            "godmode-control-report",
            "rag-index-report",
            "llm-wiki-index",
            "llm-wiki-source-map",
            "knowledge-entry",
        }
        artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
        changed_types: set[str] = set()
        for artifact in artifacts:
            relative = _artifact_record_relative_path(artifact)
            if not relative.endswith(".md"):
                continue
            path = Path(str(artifact.get("path") or ""))
            artifact_type = _read_artifact_frontmatter(path).get("type", "")
            if artifact_type:
                changed_types.add(artifact_type)
        missing = sorted(required_types.difference(changed_types))
        if missing:
            return f"Godmode delegate must change required operator-memory/RAG/wiki artifacts: {_limited_csv(missing)}."
        return ""
    if artifact_mode in {"daily-brief", "status-report", "ops-report", "mission-control", "agentic-cycle"}:
        return _changed_ops_report_artifact_error(payload)
    if artifact_mode == "video-autopilot":
        required_types = {
            "youtube-video-package",
            "short-video-script-pack",
            "creator-review-report",
            "publishing-automation-plan",
            "editorial-calendar",
        }
        artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
        changed_types: set[str] = set()
        for artifact in artifacts:
            relative = _artifact_record_relative_path(artifact)
            if not relative.endswith(".md"):
                continue
            path = Path(str(artifact.get("path") or ""))
            artifact_type = _read_artifact_frontmatter(path).get("type", "")
            if artifact_type:
                changed_types.add(artifact_type)
        missing = sorted(required_types.difference(changed_types))
        if missing:
            return f"Marketing-team video autopilot delegate must change required video artifacts: {_limited_csv(missing)}."
        return ""
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    if artifact_mode == "approval-pack":
        approval_records: list[Mapping[str, Any]] = []
        for artifact in artifacts:
            relative = _artifact_record_relative_path(artifact)
            if not relative.startswith("marketing/approvals/") or not relative.endswith(".md"):
                continue
            path = Path(str(artifact.get("path") or ""))
            artifact_type = _read_artifact_frontmatter(path).get("type", "")
            if artifact_type == "marketing-approval-pack":
                approval_records.append(artifact)
        if not approval_records:
            return "Marketing-team approval delegate must change a marketing/approvals/*.md marketing-approval-pack artifact."
        return ""
    team_run_records: list[Mapping[str, Any]] = []
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.startswith("marketing/team-runs/") or not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_mode == "iteration" and artifact_type == "marketing-team-iteration":
            team_run_records.append(artifact)
            continue
        if artifact_type in {"campaign-sprint-pack", "marketing-team-run"}:
            team_run_records.append(artifact)
    if not team_run_records:
        if artifact_mode == "iteration":
            return "Marketing-team iteration delegate must change a marketing/team-runs/*.md marketing-team-iteration artifact."
        return "Marketing-team delegate must change a marketing/team-runs/*.md campaign-sprint-pack or marketing-team-run artifact."
    if artifact_mode == "iteration":
        return ""
    return _changed_marketing_team_manifest_support_error(team_run_records, artifacts)


def _changed_support_draft_artifact_error(payload: Mapping[str, Any]) -> str:
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    support_records: list[Mapping[str, Any]] = []
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.startswith("support/drafts/") or not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_type == "support-draft":
            support_records.append(artifact)
    if not support_records:
        return "Support delegate must change a support/drafts/*.md support-draft artifact."
    return ""


def _changed_local_ai_research_artifact_error(payload: Mapping[str, Any]) -> str:
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    research_records: list[Mapping[str, Any]] = []
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.startswith("research/briefs/") or not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_type == "research-brief":
            research_records.append(artifact)
    if not research_records:
        return "Local-AI delegate must change a research/briefs/*.md research-brief artifact."
    return ""


def _changed_capture_artifact_error(payload: Mapping[str, Any], artifact_mode: str) -> str:
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    if artifact_mode == "llm-wiki":
        required = {
            "llm-wiki-index": "wiki/index.md",
            "llm-wiki-concept": "wiki/concepts/*.md",
            "llm-wiki-source-map": "wiki/sources/source-map.md",
        }
        found: set[str] = set()
        for artifact in artifacts:
            relative = _artifact_record_relative_path(artifact)
            if not relative.endswith(".md"):
                continue
            path = Path(str(artifact.get("path") or ""))
            artifact_type = _read_artifact_frontmatter(path).get("type", "")
            if artifact_type in required:
                found.add(artifact_type)
        missing = [f"{artifact_type} ({path_hint})" for artifact_type, path_hint in required.items() if artifact_type not in found]
        if missing:
            return "LLM-Wiki delegate must change wiki Markdown artifacts: " + ", ".join(missing)
        return ""

    allowed_types = {"knowledge-entry", "research-brief", "customer-insight-brief"}
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_type in allowed_types:
            return ""
    return "Capture delegate must change a knowledge-entry, research-brief, or customer-insight-brief Markdown artifact."


def _changed_marketing_specialist_artifact_error(
    payload: Mapping[str, Any],
    decision: QwenCodexRouterDecision,
) -> str:
    profile = str(decision.specialist_profile or decision.specialist_agent_id or "")
    expected_type = _MARKETING_SPECIALIST_ARTIFACT_TYPES.get(profile)
    if not expected_type:
        return ""
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    matches: list[Mapping[str, Any]] = []
    for artifact in artifacts:
        relative = _artifact_record_relative_path(artifact)
        if not relative.endswith(".md"):
            continue
        path = Path(str(artifact.get("path") or ""))
        artifact_type = _read_artifact_frontmatter(path).get("type", "")
        if artifact_type == expected_type:
            matches.append(artifact)
    if not matches:
        return f"{profile} delegate must change a Markdown artifact with type {expected_type}."
    return ""


def _operator_workbench_changed_artifact_error(
    payload: Mapping[str, Any],
    validation: Mapping[str, Any],
    decision: QwenCodexRouterDecision,
) -> str:
    if not _truthy(validation.get("require_changed_artifacts"), default=True):
        return ""
    artifacts = [item for item in _list(payload.get("artifacts")) if isinstance(item, Mapping)]
    if not artifacts:
        return "No changed workbench artifact was registered for this delegate run."
    if not any(_artifact_record_is_markdown(artifact) for artifact in artifacts):
        return "No changed Markdown artifact was registered for this delegate run."
    if decision.specialist_agent_id == "capture" or decision.specialist_profile == "capture":
        return _changed_capture_artifact_error(payload, str(validation.get("artifact_mode") or ""))
    if decision.specialist_agent_id == "marketing-team" or decision.specialist_profile == "marketing-team":
        artifact_mode = str(validation.get("artifact_mode") or "")
        return _changed_marketing_team_artifact_error(payload, artifact_mode)
    if decision.specialist_agent_id == "local-ai" or decision.specialist_profile == "local-ai":
        return _changed_local_ai_research_artifact_error(payload)
    if decision.specialist_agent_id == "support" or decision.specialist_profile == "support":
        return _changed_support_draft_artifact_error(payload)
    specialist_profile = str(decision.specialist_profile or decision.specialist_agent_id or "")
    if specialist_profile in _MARKETING_SPECIALIST_ARTIFACT_TYPES:
        return _changed_marketing_specialist_artifact_error(payload, decision)
    return ""


def _run_operator_workbench_validation(
    decision: QwenCodexRouterDecision,
    payload: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    validation = _operator_workbench_validation_config_from_decision(decision)
    if not validation or decision.route != ROUTE_DELEGATE_CODEX or not _delegate_expected_marker_found(payload):
        return None

    workbench = str(validation.get("workbench") or decision.workdir or "").strip()
    script = str(validation.get("script") or DEFAULT_OPERATOR_WORKBENCH_VALIDATOR).strip()
    require_artifacts = _truthy(validation.get("require_artifacts"), default=True)
    timeout = _positive_int(
        validation.get("timeout"),
        default=DEFAULT_OPERATOR_WORKBENCH_VALIDATION_TIMEOUT_SECONDS,
        minimum=1,
        maximum=300,
    )
    result: dict[str, Any] = {
        "enabled": True,
        "workbench": _redact(workbench),
        "script": _redact(script),
        "require_artifacts": require_artifacts,
        "require_changed_artifacts": _truthy(validation.get("require_changed_artifacts"), default=True),
    }
    changed_error = _operator_workbench_changed_artifact_error(payload, validation, decision)

    if not workbench or _is_protected_auth_env_file_path(workbench):
        result.update({"status": "REVISE", "error": "invalid or protected workbench path"})
        if changed_error:
            result["changed_artifact_error"] = changed_error
        return result
    if not script or _is_protected_auth_env_file_path(script):
        result.update({"status": "REVISE", "error": "invalid or protected validator path"})
        if changed_error:
            result["changed_artifact_error"] = changed_error
        return result

    cmd = [sys.executable, script, "--workbench", workbench, "--json"]
    if require_artifacts:
        cmd.append("--require-artifacts")
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(PROJECT_HOME),
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        result.update({"status": "REVISE", "error": _redact(str(exc))[:500]})
        if changed_error:
            result["changed_artifact_error"] = changed_error
        return result

    stdout = completed.stdout.strip()
    try:
        report = json.loads(stdout) if stdout else {}
    except json.JSONDecodeError:
        report = {"raw_stdout": _redact(stdout)[:2000]}
    if not isinstance(report, dict):
        report = {"raw_stdout": _redact(stdout)[:2000]}
    status = str(report.get("status") or ("PASS" if completed.returncode == 0 else "REVISE")).strip() or "REVISE"
    if changed_error and status == "PASS":
        status = "REVISE"
    result.update(
        {
            "status": status,
            "returncode": completed.returncode,
            "report": report,
            "stderr": _redact(completed.stderr.strip())[:1000],
        }
    )
    if changed_error:
        result["changed_artifact_error"] = changed_error
    return result


def _operator_workbench_validation_passed(validation: Mapping[str, Any] | None) -> bool:
    if not validation:
        return True
    return str(validation.get("status") or "").upper() == "PASS"


def _render_operator_workbench_validation_failure(validation: Mapping[str, Any]) -> str:
    status = _redact(str(validation.get("status") or "REVISE"))
    lines = [
        "Codex CLI hat geliefert, aber die Operator-Workbench wurde nicht abgenommen.",
        f"Workbench-Validator: {status}.",
    ]
    changed_error = _redact(str(validation.get("changed_artifact_error") or "")).strip()
    if changed_error:
        lines.append(f"Artefakt-Gate: {changed_error}")
    error = _redact(str(validation.get("error") or "")).strip()
    if error:
        lines.append(f"Fehler: {error}")
    report = _mapping(validation.get("report"))
    next_actions = [
        _redact(str(item)).strip()
        for item in _list(report.get("next_actions"))
        if str(item).strip()
    ]
    if next_actions:
        lines.append(f"Naechster Schritt: {next_actions[0]}")
    else:
        lines.append("Naechster Schritt: Workbench-Artefakte korrigieren und Validator erneut ausfuehren.")
    return "\n".join(lines)


def _render_self_repair_response(payload: dict[str, Any]) -> str:
    if str(payload.get("status") or "").lower() == "error":
        error = _redact(str(payload.get("error") or "Codex CLI delegation failed."))
        next_action = _redact(str(payload.get("next_action") or "")).strip()
        if next_action:
            return f"Self-Repair-Codex wurde nicht gestartet: {error}\nNaechster Schritt: {next_action}"
        return f"Self-Repair-Codex wurde nicht gestartet: {error}"

    delegate_meta = _mapping(payload.get("codex_delegate"))
    if delegate_meta.get("expected_marker_found") is True:
        return (
            "Self-Repair-Aufgabe wurde von Codex abgeschlossen. "
            "Gateway-Neustart und erneuter Originalversuch bleiben operator-gated."
        )

    next_action = _redact(str(delegate_meta.get("next_action") or "")).strip()
    recovery = _mapping(payload.get("recovery"))
    if recovery.get("attempted") is True:
        base = (
            "Self-Repair-Aufgabe wurde auch nach einem Reparaturversuch nicht sicher verifiziert. "
            "Ich gebe deshalb keinen Erfolg aus."
        )
    else:
        base = "Self-Repair-Aufgabe wurde nicht sicher verifiziert. Ich gebe deshalb keinen Erfolg aus."
    if next_action:
        return f"{base}\nNaechster Schritt: {next_action}"
    return base


def _render_discord_action_response(payload: dict[str, Any], action: str) -> str:
    if payload.get("error"):
        return f"Discord-Testaktion wurde nicht ausgefuehrt: {_redact(str(payload.get('error')))}"
    if action == "create_thread":
        thread_id = _redact(str(payload.get("thread_id") or "")).strip()
        name = _redact(str(payload.get("name") or "")).strip()
        suffix = f" Thread-ID: `{thread_id}`" if thread_id else ""
        return f"Discord-Testthread erstellt: `{name}`.{suffix}"
    if action == "archive_thread":
        thread_id = _redact(str(payload.get("thread_id") or "")).strip()
        suffix = f" Thread-ID: `{thread_id}`" if thread_id else ""
        return f"Discord-Testthread archiviert.{suffix}"
    if action == "create_category":
        category_id = _redact(str(payload.get("category_id") or payload.get("channel_id") or "")).strip()
        name = _redact(str(payload.get("name") or "")).strip()
        suffix = f" Kategorie-ID: `{category_id}`" if category_id else ""
        return f"Discord-Testkategorie erstellt: `{name}`.{suffix}"
    if action == "create_text_channel":
        channel_id = _redact(str(payload.get("channel_id") or "")).strip()
        name = _redact(str(payload.get("name") or "")).strip()
        suffix = f" Kanal-ID: `{channel_id}`" if channel_id else ""
        return f"Discord-Testkanal erstellt: `{name}`.{suffix}"
    if action == "delete_channel":
        channel_id = _redact(str(payload.get("channel_id") or "")).strip()
        suffix = f" Kanal-ID: `{channel_id}`" if channel_id else ""
        return f"Discord-Testkanal bereinigt.{suffix}"
    return "Discord-Testaktion abgeschlossen."


def _render_discord_file_upload_response(payload: dict[str, Any]) -> str:
    if payload.get("error"):
        return f"Datei-Upload fehlgeschlagen: {_redact(str(payload.get('error')))}"
    file_name = _redact(str(payload.get("file_name") or "Datei")).strip()
    return f"Datei hochgeladen: `{file_name}`"


async def execute_router_decision(
    decision: QwenCodexRouterDecision,
    *,
    session_key: str,
    delegate_handler: Optional[Callable[..., Any]] = None,
    delivery_adapter: Optional[Any] = None,
    delivery_chat_id: Optional[str] = None,
    delivery_metadata: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Execute a non-local router decision and return a Gateway agent result."""
    if decision.route == ROUTE_ANSWER_LOCAL:
        return _agent_result(
            _deterministic_local_response(decision.task or "", decision.reason),
            route=ROUTE_DIRECT_RESPONSE,
            decision=decision,
            tool_payload={"source": "gateway_deterministic_fallback"},
            payload_tool_name="gateway_response",
        )
    if decision.route == ROUTE_IGNORE:
        return _agent_result(
            "",
            route=ROUTE_IGNORE,
            decision=decision,
            tool_payload={"ignored": True},
            payload_tool_name="gateway_response",
        )
    if decision.route == ROUTE_DIRECT_RESPONSE:
        args = _mapping(decision.tool_args)
        response = _redact(str(args.get("response") or "")).strip()
        if not response:
            response = "Ich kann diese sichere Anfrage direkt beantworten."
        return _agent_result(
            response,
            route=ROUTE_DIRECT_RESPONSE,
            decision=decision,
            tool_payload={"source": "gateway_direct_response"},
            payload_tool_name="gateway_response",
        )
    if decision.route == ROUTE_ASK_CLARIFICATION:
        return _agent_result(
            decision.clarification_question
            or "Welches absolute Git-Worktree soll ich fuer diese Codex-Aufgabe verwenden?",
            route=ROUTE_ASK_CLARIFICATION,
            decision=decision,
        )
    if decision.route == ROUTE_HOLD_FOR_HUMAN:
        return _agent_result(
            (
                "Ich halte diese Anfrage zurueck. Aus Discord lese oder kopiere ich "
                "keine Auth-/Token-Dateien, deaktiviere keine Sandbox/Allowlist und "
                "schalte Hermes nicht auf openai-codex oder codex_app_server um."
            ),
            route=ROUTE_HOLD_FOR_HUMAN,
            decision=decision,
        )
    if decision.route == ROUTE_DISCORD_ACTION:
        from tools.discord_tool import discord_admin_handler, discord_core

        args = dict(decision.tool_args or {})
        action = str(args.get("action") or "").strip()
        tool_name = str(decision.tool_name or "discord").strip() or "discord"
        logger.info(
            "codex_orchestrator route=discord_action tool=%s action=%s guild_id=%s channel_id=%s",
            tool_name,
            action,
            args.get("guild_id"),
            args.get("channel_id"),
        )
        loop = asyncio.get_running_loop()
        handler = discord_admin_handler if tool_name == "discord_admin" else discord_core
        raw = await loop.run_in_executor(None, lambda: handler(**args))
        payload = _parse_delegate_result(raw)
        if payload.get("error"):
            logger.info(
                "codex_orchestrator discord_action_result action=%s success=False error=%s",
                action,
                _redact(str(payload.get("error") or ""))[:240],
            )
        else:
            logger.info(
                "codex_orchestrator discord_action_result action=%s success=True thread_id=%s category_id=%s channel_id=%s",
                action,
                _redact(str(payload.get("thread_id") or "")),
                _redact(str(payload.get("category_id") or "")),
                _redact(str(payload.get("channel_id") or "")),
            )
        return _agent_result(
            _render_discord_action_response(payload, action),
            route=ROUTE_DISCORD_ACTION,
            decision=decision,
            tool_payload=payload,
            payload_tool_name=tool_name,
        )
    if decision.route == ROUTE_DISCORD_FILE_UPLOAD:
        args = dict(decision.tool_args or {})
        file_path = str(args.get("file_path") or "")
        file_name = str(args.get("file_name") or Path(file_path).name or "Datei")
        channel_id = str(delivery_chat_id or args.get("channel_id") or "").strip()
        logger.info(
            "codex_orchestrator route=discord_file_upload channel_id=%s file_name=%s",
            channel_id,
            _redact(file_name),
        )
        if delivery_adapter is None or not hasattr(delivery_adapter, "send_document"):
            payload = {
                "error": "Discord adapter kann keine Dokumente senden.",
                "file_name": file_name,
            }
            return _agent_result(
                _render_discord_file_upload_response(payload),
                route=ROUTE_HOLD_FOR_HUMAN,
                decision=decision,
                tool_payload=payload,
                payload_tool_name="discord",
            )
        if not channel_id:
            payload = {"error": "Discord channel_id fehlt.", "file_name": file_name}
            return _agent_result(
                _render_discord_file_upload_response(payload),
                route=ROUTE_HOLD_FOR_HUMAN,
                decision=decision,
                tool_payload=payload,
                payload_tool_name="discord",
            )
        try:
            send_result = await delivery_adapter.send_document(
                chat_id=channel_id,
                file_path=file_path,
                file_name=file_name,
                metadata=delivery_metadata,
            )
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            payload = {"error": str(exc), "file_name": file_name}
        else:
            if isinstance(send_result, Mapping):
                success = bool(send_result.get("success"))
                error = str(send_result.get("error") or "")
                message_id = str(send_result.get("message_id") or "")
            else:
                success = bool(getattr(send_result, "success", False))
                error = str(getattr(send_result, "error", "") or "")
                message_id = str(getattr(send_result, "message_id", "") or "")
            payload = {
                "success": success,
                "error": error if not success else "",
                "message_id": message_id,
                "file_name": file_name,
            }
        logger.info(
            "codex_orchestrator discord_file_upload_result success=%s message_id=%s file_name=%s",
            bool(payload.get("success")),
            _redact(str(payload.get("message_id") or "")),
            _redact(file_name),
        )
        return _agent_result(
            _render_discord_file_upload_response(payload),
            route=ROUTE_DISCORD_FILE_UPLOAD if payload.get("success") else ROUTE_HOLD_FOR_HUMAN,
            decision=decision,
            tool_payload=payload,
            payload_tool_name="discord",
        )
    if decision.route == ROUTE_SELF_REPAIR and not decision.workdir:
        payload = {
            "gated": True,
            "reason": decision.reason,
        }
        return _agent_result(
            (
                "Self-Repair ist operator-gated und wurde nicht ausgefuehrt. "
                f"{_redact(decision.reason)}"
            ),
            route=ROUTE_SELF_REPAIR,
            decision=decision,
            tool_payload=payload,
            payload_tool_name="self_repair_gate",
        )

    if decision.route not in {ROUTE_DELEGATE_CODEX, ROUTE_SELF_REPAIR}:
        return _agent_result(
            "Ich halte die Anfrage zurueck: der Router hat keine sichere Route gefunden.",
            route=ROUTE_HOLD_FOR_HUMAN,
            decision=decision,
        )

    if delegate_handler is None:
        from tools.codex_delegate_tool import run_codex_delegate as delegate_handler

    args = {
        "task": decision.task,
        "workdir": decision.workdir,
        "mode": "sandboxed",
        "expected_marker": decision.expected_marker,
        "background": False,
        "timeout": decision.timeout,
        "allow_dirty": decision.allow_dirty,
    }
    args.update(_mapping(decision.worker_args))
    route_name = decision.route
    logger.info(
        "codex_orchestrator route=%s workdir=%s marker=%s allow_dirty=%s",
        route_name,
        decision.workdir,
        decision.expected_marker,
        decision.allow_dirty,
    )
    marker = decision.expected_marker or DEFAULT_EXPECTED_MARKER_PREFIX
    artifact_baseline: dict[str, tuple[float, int]] | None = None
    if decision.route == ROUTE_DELEGATE_CODEX and decision.workdir:
        try:
            baseline_root = Path(decision.workdir).expanduser().resolve()
        except OSError:
            baseline_root = Path(decision.workdir).expanduser()
        artifact_baseline = _changed_artifact_baseline(baseline_root, marker)
    loop = asyncio.get_running_loop()
    raw = await loop.run_in_executor(
        None,
        lambda: delegate_handler(args, task_id=session_key),
    )
    payload = _parse_delegate_result(raw)
    if _should_retry_unverified_delegate(payload, decision):
        previous_delegate_meta = _mapping(payload.get("codex_delegate"))
        previous_next_action = _redact(
            str(previous_delegate_meta.get("next_action") or payload.get("next_action") or "")
        ).strip()
        recovery_args = dict(args)
        recovery_args["task"] = _build_delegate_recovery_task(decision.task, payload)
        logger.info(
            "codex_orchestrator delegate_recovery_retry_start workdir=%s marker=%s",
            decision.workdir,
            decision.expected_marker,
        )
        retry_raw = await loop.run_in_executor(
            None,
            lambda: delegate_handler(recovery_args, task_id=f"{session_key}:recovery"),
        )
        retry_payload = _parse_delegate_result(retry_raw)
        retry_payload["recovery"] = {
            "attempted": True,
            "previous_expected_marker_found": False,
            "previous_next_action": previous_next_action[:400],
            "start_error": _delegate_result_is_start_error(retry_payload),
        }
        payload = retry_payload
        logger.info(
            "codex_orchestrator delegate_recovery_retry_result success=%s",
            _delegate_expected_marker_found(payload),
        )
    delegate_meta = _mapping(payload.get("codex_delegate"))
    bridge_meta = _mapping(payload.get("codex_bridge_gateway"))
    logger.info(
        "codex_orchestrator delegate_result route=%s status=%s expected_marker_found=%s "
        "start_error=%s bridge_busy_policy=%s error=%s",
        route_name,
        _redact(str(payload.get("status") or "")).strip()[:40],
        _delegate_expected_marker_found(payload),
        _delegate_result_is_start_error(payload),
        _redact(str(bridge_meta.get("busy_policy") or "")).strip()[:40],
        _redact(str(payload.get("error") or delegate_meta.get("error") or "")).strip()[:220],
    )
    if decision.route == ROUTE_DELEGATE_CODEX:
        artifacts = _record_delegate_artifacts(
            session_key=session_key,
            workdir=decision.workdir,
            expected_marker=marker,
            payload=payload,
            baseline=artifact_baseline,
        )
        if artifacts:
            payload["artifacts"] = artifacts
        validation = _run_operator_workbench_validation(decision, payload)
        if validation is not None:
            payload["operator_workbench_validation"] = validation
            if not _operator_workbench_validation_passed(validation):
                return _agent_result(
                    _render_operator_workbench_validation_failure(validation),
                    route=ROUTE_HOLD_FOR_HUMAN,
                    decision=decision,
                    tool_payload=payload,
                )
    if decision.route == ROUTE_SELF_REPAIR:
        final_response = _render_self_repair_response(payload)
        args_meta = _mapping(decision.tool_args)
        if _delegate_expected_marker_found(payload) and _truthy(args_meta.get("restart_after_success"), default=False):
            if _truthy(args_meta.get("retry_original_after_restart"), default=False):
                final_response += "\nGateway-Restart und erneuter Originalversuch sind nach dieser Antwort geplant."
            else:
                final_response += "\nGateway-Restart ist nach dieser Antwort geplant."
    else:
        final_response = _render_codex_response(payload, marker, workdir=decision.workdir)
    result = _agent_result(
        final_response,
        route=decision.route,
        decision=decision,
        tool_payload=payload,
    )
    if decision.route == ROUTE_SELF_REPAIR and _delegate_expected_marker_found(payload):
        args_meta = _mapping(decision.tool_args)
        result["self_repair"] = {
            "restart_after_success": _truthy(args_meta.get("restart_after_success"), default=False),
            "retry_original_after_restart": _truthy(args_meta.get("retry_original_after_restart"), default=False),
            "retry_message": str(args_meta.get("retry_message") or ""),
            "workdir": decision.workdir,
        }
    return result
