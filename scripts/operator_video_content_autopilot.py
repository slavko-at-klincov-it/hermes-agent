#!/usr/bin/env python3
"""Build draft-only video production packages for the Hermes Operator Workbench.

This helper turns an operator brain dump, customer/project signal, benchmark
note, sources, and optional competitor references into recording-ready video
artifacts. It never uploads, publishes, schedules, authenticates connectors,
reads env/auth files, reads raw customer data, or mutates external systems.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import operator_marketing_daily_brief as daily
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_video_content_autopilot in tests
    from scripts import operator_marketing_daily_brief as daily  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 3200
MAX_SLUG_CHARS = 90
MAX_TITLE_CHARS = 130
CURRENT_NEWS_RE = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|gestern|today|yesterday|"
    r"news|release|changelog|benchmark|vergleich|compare|google|openai|anthropic|"
    r"vllm|ollama|mlx|llama\.cpp|docker model runner|rag|llm|local[- ]?ai|lokale ki)\b",
    re.IGNORECASE,
)
LIVE_UPLOAD_RE = re.compile(
    r"\b(?:upload|hochladen|publish|posten|poste|schedule|terminiere|send|sende|"
    r"tiktok hochladen|youtube hochladen|instagram hochladen|riverside connect|"
    r"connector auth|auth|token|secret|\.env|auth\.json)\b",
    re.IGNORECASE,
)
PROTECTED_VALUE_HINT_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:\.env|auth\.json)(?![A-Za-z0-9_.-])", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s<>\]\"')]+", re.IGNORECASE)

ARTIFACT_ORDER = (
    ("research-brief", "research/briefs", "video-topic-brief"),
    ("youtube-video-package", "content/youtube", "youtube-video-package"),
    ("short-video-script-pack", "content/shorts", "shorts-recording-pack"),
    ("creator-review-report", "marketing/creator-review", "creator-review"),
    ("publishing-automation-plan", "ops/workflows", "publishing-automation-plan"),
    ("editorial-calendar", "marketing/calendar", "one-hour-recording-slot"),
)


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "live_upload_attempted": False,
        "connector_auth_attempted": False,
        "external_mutation_attempted": False,
    }


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(artifact_type: str, *, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {_json_list(sources[:40])}",
            f"tags: {_json_list(tags[:14])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    return (lowered or "video-autopilot")[:MAX_SLUG_CHARS].strip("-") or "video-autopilot"


def _compact(value: str, *, limit: int) -> str:
    clean = re.sub(r"\s+", " ", value.strip())
    if len(clean) > limit:
        clean = clean[:limit].rstrip() + " [truncated]"
    return clean


def _rel(path: Path, workbench: Path) -> str:
    return path.relative_to(workbench).as_posix()


def _extract_urls(*values: str) -> list[str]:
    urls: list[str] = []
    for value in values:
        for match in URL_RE.finditer(value or ""):
            url = match.group(0).rstrip(".,;:!?")
            if url and url not in urls:
                urls.append(url)
    return urls


def _safe_input_errors(values: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    brief = str(values.get("brief") or "")
    if not brief.strip():
        errors.append("brief is required")
    if len(brief) > MAX_BRIEF_CHARS:
        errors.append(f"brief exceeds {MAX_BRIEF_CHARS} characters")
    for label, raw in values.items():
        items = raw if isinstance(raw, list) else [raw]
        for idx, item in enumerate(items):
            text = str(item or "")
            suffix = f"[{idx}]" if isinstance(raw, list) else ""
            if validator.SECRET_VALUE_RE.search(text):
                errors.append(f"{label}{suffix} contains token-like or private-key-like content")
            if validator.PROTECTED_PATH_RE.search(text) or PROTECTED_VALUE_HINT_RE.search(text):
                errors.append(f"{label}{suffix} references a protected auth/raw-data path")
    return errors


def _parse_frontmatter_list(value: str) -> list[str]:
    value = (value or "").strip()
    if not value or value == "[]":
        return []
    if value.startswith("[") and value.endswith("]"):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    return [item.strip().strip("\"'") for item in value.strip("[]").split(",") if item.strip()]


def _source_candidates(workbench: Path, *, limit: int) -> list[dict[str, Any]]:
    candidates = daily._source_candidates(workbench, limit=max(1, limit))
    return candidates[: max(1, limit)]


def _candidate_source_lines(candidates: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for candidate in candidates[:8]:
        rel = str(candidate.get("path") or "").strip()
        summary = str(candidate.get("summary") or Path(rel).stem.replace("-", " ")).strip()
        external = [str(item) for item in candidate.get("external_sources") or [] if str(item).strip()]
        if external:
            lines.append(f"- `{rel}`: {summary} Sources: {', '.join(external[:3])}")
        else:
            lines.append(f"- `{rel}`: {summary} No external URL source; verify before public claims.")
    if not lines:
        lines.append("- No existing Workbench source artifact selected.")
    return lines


def _source_notes(*, sources: list[str], candidates: list[dict[str, Any]], benchmark_signal: str, customer_signal: str) -> str:
    lines: list[str] = []
    if sources:
        lines.extend(f"- URL source: {source}" for source in sources)
    lines.extend(_candidate_source_lines(candidates))
    if benchmark_signal:
        lines.append(f"- Benchmark signal to verify visually before public claim: {benchmark_signal}")
    if customer_signal:
        lines.append("- Customer/project signal is a content seed only after redaction; do not expose names, URLs, screenshots, or private implementation detail.")
    return "\n".join(lines)


def _title_from_brief(brief: str, title: str) -> str:
    if title.strip():
        return _compact(title, limit=MAX_TITLE_CHARS)
    first = re.split(r"[.!?\n]", brief.strip(), maxsplit=1)[0]
    return _compact(first or brief, limit=MAX_TITLE_CHARS)


def _common_summary(title: str, *, timebox_minutes: int, channel_mode: str, recording_tool: str, source_count: int) -> str:
    return (
        f"Draft-only video autopilot package for `{title}`. "
        f"Channel mode: `{channel_mode}`. Recording tool: `{recording_tool}`. "
        f"Target timebox: {timebox_minutes} minutes. Source URLs: {source_count}. "
        "Use this to record faster; do not upload, publish, schedule, or authenticate connectors from this package."
    )


def _research_markdown(
    *,
    title: str,
    brief: str,
    sources: list[str],
    candidates: list[dict[str, Any]],
    customer_signal: str,
    benchmark_signal: str,
    date: str,
    tags: list[str],
) -> str:
    return (
        _frontmatter("research-brief", date=date, sources=sources, tags=tags)
        + f"# Video Topic Brief - {title}\n\n"
        + "## Summary\n\n"
        + f"Topic seed from operator brain dump: {brief}\n\n"
        + "## Source Notes\n\n"
        + _source_notes(sources=sources, candidates=candidates, benchmark_signal=benchmark_signal, customer_signal=customer_signal)
        + "\n\n## Tradeoffs\n\n"
        + "- Public claims need URL-backed evidence or visible benchmark proof.\n"
        + "- Customer/project material can create a story angle, but must be anonymized.\n"
        + "- Fast recording is valuable only if the proof assets are ready before OBS/Riverside starts.\n\n"
        + "## Decisions\n\n"
        + "- Prepare both a main-channel scripted path and a Tech Toilet Talk unscripted path when channel mode is `both`.\n"
        + "- Keep benchmark claims as `needs verification` until numbers, hardware, model, versions, and command shape are documented.\n"
        + "- Use Riverside for recording and automatic short extraction only after explicit connector/platform approval.\n\n"
        + "## Open Questions\n\n"
        + "- Which exact source or benchmark screenshot should be shown on screen?\n"
        + "- Which customer/project details must be generalized before recording?\n\n"
        + "## Follow-ups\n\n"
        + "- Add primary/current sources before recording if this is a latest/news claim.\n"
        + "- Capture the final benchmark command and environment in a separate research brief if needed.\n"
    )


def _youtube_markdown(
    *,
    title: str,
    brief: str,
    sources: list[str],
    candidates: list[dict[str, Any]],
    customer_signal: str,
    benchmark_signal: str,
    channel_mode: str,
    recording_tool: str,
    timebox_minutes: int,
    date: str,
    tags: list[str],
) -> str:
    proof_asset = benchmark_signal or "one source-backed demo, screenshot, benchmark table, or code/output clip"
    customer_line = customer_signal or "a redacted customer/project situation that proves this is not theory"
    transcript_needed = channel_mode in {"main", "both"}
    return (
        _frontmatter("youtube-video-package", date=date, sources=sources, tags=tags)
        + f"# YouTube Video Package - {title}\n\n"
        + "## Summary\n\n"
        + _common_summary(title, timebox_minutes=timebox_minutes, channel_mode=channel_mode, recording_tool=recording_tool, source_count=len(sources))
        + "\n\n## Source Notes\n\n"
        + _source_notes(sources=sources, candidates=candidates, benchmark_signal=benchmark_signal, customer_signal=customer_signal)
        + "\n\n## Audience Fit\n\n"
        + "- Main channel: show what I actually build, test, and learn as a solo IT/local-AI operator.\n"
        + "- Tech Toilet Talk: fast take, rough edge, one opinion, no full transcript needed.\n"
        + "- Audience payoff: they get a concrete proof loop, not another tool announcement.\n\n"
        + "## Proof Assets\n\n"
        + f"- Show asset: {proof_asset}.\n"
        + f"- Story asset: {customer_line}.\n"
        + "- Source asset: open the strongest primary source or Workbench note on screen.\n"
        + "- Safety asset: state what is not proven yet before making the claim bigger.\n\n"
        + "## Main Channel Transcript\n\n"
        + (
            (
                f"Hook: Today I want to show you why `{title}` matters in real projects, not just in announcements.\n\n"
                f"Context: The operator signal is this: {brief}\n\n"
                "Proof: I would show the source or benchmark first, then explain the setup: hardware, model, serving path, and the exact comparison. "
                "If the claim is something like vLLM on Mac through Docker Model Runner being slower than a local path, I name the environment and show the caveat before the punchline.\n\n"
                "Meaning: The lesson for my audience is not `tool A is bad`. The lesson is: local AI decisions need proof in your workflow. "
                "A demo is not enough; you need latency, throughput, memory, deployment friction, and recovery behavior.\n\n"
                "Operator takeaway: If I had one hour, I would test the path, save the output, record the source proof, and turn that into a short practical video.\n\n"
                "CTA: If you want, send me one local-AI setup you are unsure about and I will turn it into a proof-loop checklist."
            )
            if transcript_needed
            else "Not needed for Tech Toilet Talk only. Use the notes below instead of a full script."
        )
        + "\n\n## Tech Toilet Talk Notes\n\n"
        + "- No full transcript. Use 3 bullets only: what happened, why it matters, what I would test next.\n"
        + f"- Take: `{title}` is interesting only if it changes a real operator decision.\n"
        + "- Say the caveat out loud: this is a fast take, not a final benchmark unless sources and commands are shown.\n"
        + "- End with one question for the comments.\n\n"
        + "## Recording Run Of Show\n\n"
        + f"- 00:00-05:00 Open {recording_tool}, confirm mic/camera/screen, open the source/proof tabs.\n"
        + "- 05:00-10:00 Read the hook and decide whether this is main-channel, Toilet Talk, or both.\n"
        + "- 10:00-35:00 Record main explanation or rough take.\n"
        + "- 35:00-45:00 Record one short version and one correction/caveat version.\n"
        + "- 45:00-55:00 Save, label files, capture source links in the Workbench.\n"
        + "- 55:00-60:00 Write upload notes and unresolved proof questions.\n\n"
        + "## Shorts Plan\n\n"
        + "- Short 1: the contrarian claim in one sentence.\n"
        + "- Short 2: the benchmark/proof asset and one caveat.\n"
        + "- Short 3: the customer/project lesson without private details.\n"
        + "- Riverside can extract candidates, but cross-platform upload remains blocked until explicit approval.\n\n"
        + "## Upload Checklist\n\n"
        + "- Title, description, source links, and pinned comment drafted only.\n"
        + "- Remove customer identifiers, private repo paths, private dashboards, and unsupported numbers.\n"
        + "- Verify latest/current claims against primary sources on recording day.\n"
        + "- Human approval required before YouTube, TikTok, Instagram, Shorts, or newsletter publication.\n\n"
        + "## Approval Gates\n\n"
        + "- No upload, publish, schedule, connector auth, or platform mutation.\n"
        + "- Do not claim benchmark results publicly until commands, environment, versions, and source files are reviewable.\n"
        + "- Customer/project details must stay anonymized unless separately approved.\n\n"
        + "## Open Questions\n\n"
        + "- Which proof asset is visible enough for the audience?\n"
        + "- Should this be recorded as main-channel, Tech Toilet Talk, or both?\n\n"
        + "## Follow-ups\n\n"
        + "- Record inside the one-hour slot.\n"
        + "- After recording, feed the saved video title and rough notes into the creator-review helper.\n"
    )


def _shorts_markdown(
    *,
    title: str,
    sources: list[str],
    candidates: list[dict[str, Any]],
    customer_signal: str,
    benchmark_signal: str,
    date: str,
    tags: list[str],
) -> str:
    source_notes = _source_notes(sources=sources, candidates=candidates, benchmark_signal=benchmark_signal, customer_signal=customer_signal)
    return (
        _frontmatter("short-video-script-pack", date=date, sources=sources, tags=tags)
        + f"# Shorts Recording Pack - {title}\n\n"
        + "## Summary\n\n"
        + "Draft-only short-form pack for TikTok, YouTube Shorts, Instagram Reels, and Tech Toilet Talk cutdowns.\n\n"
        + "## Source Notes\n\n"
        + source_notes
        + "\n\n## Hook Matrix\n\n"
        + f"- `I tested this because a real project made {title} painful.`\n"
        + "- `The benchmark result is not the story. The deployment path is.`\n"
        + "- `Do not trust local-AI demos until the boring workflow is measured.`\n"
        + "- `This is the kind of thing I wish I knew before choosing the stack.`\n\n"
        + "## Daily Short Scripts\n\n"
        + "- 15s proof short: name the claim, show the proof asset, state the caveat.\n"
        + "- 20s operator short: what I would test before recommending this to a customer.\n"
        + "- 30s breakdown: setup, result, interpretation, next test.\n"
        + "- 15s opinion: fast take for Tech Toilet Talk, no full transcript.\n\n"
        + "## Toilet Talk Cutdown\n\n"
        + "- Start with the messy claim.\n"
        + "- Say why it matters for solo operators and customer projects.\n"
        + "- End with one test the audience should run.\n\n"
        + "## Shot List\n\n"
        + "- Face camera hook.\n"
        + "- Source/benchmark screen for 3-5 seconds.\n"
        + "- Terminal, graph, or diagram if it contains no secrets/customer data.\n"
        + "- Closing CTA.\n\n"
        + "## Captions\n\n"
        + f"- `{title}` needs proof before advice.\n"
        + "- Local AI is fast only when the deployment path is fast.\n"
        + "- Save this benchmark checklist before choosing the stack.\n\n"
        + "## Repurposing Map\n\n"
        + "- Main video -> 3 shorts.\n"
        + "- Toilet Talk -> one fast take and one comment reply draft.\n"
        + "- Benchmark note -> LinkedIn authority post.\n\n"
        + "## Approval Gates\n\n"
        + "- No upload to TikTok, YouTube Shorts, Instagram Reels, or Riverside export automation.\n"
        + "- No connector auth or platform scheduling without separate approval.\n"
        + "- Remove secrets, customer identifiers, internal URLs, and unsupported metrics.\n\n"
        + "## Open Questions\n\n"
        + "- Which short has the strongest first 2 seconds?\n"
        + "- Which claim needs a visual proof asset?\n\n"
        + "## Follow-ups\n\n"
        + "- Record one main version and one short version in the same hour.\n"
    )


def _creator_review_markdown(
    *,
    title: str,
    sources: list[str],
    competitors: list[str],
    reviewed_assets: list[str],
    date: str,
    tags: list[str],
) -> str:
    competitor_lines = [f"- {item}" for item in competitors] or [
        "- No competitor/source creator URL supplied yet; add 2-3 channels for stronger comparative feedback."
    ]
    reviewed_lines = [f"- {item}" for item in reviewed_assets] or [
        "- Review the next recorded video, hook retention, proof clarity, pacing, and CTA after export."
    ]
    return (
        _frontmatter("creator-review-report", date=date, sources=sources + competitors + reviewed_assets, tags=tags)
        + f"# Creator Review - {title}\n\n"
        + "## Summary\n\n"
        + "Draft-only creator coaching report. It gives concrete improvement tasks but does not scrape, DM, comment, upload, or mutate platforms.\n\n"
        + "## Reviewed Assets\n\n"
        + "\n".join(reviewed_lines)
        + "\n\n## Competitor Notes\n\n"
        + "\n".join(competitor_lines)
        + "\n\n## Strengths\n\n"
        + "- Real customer/project work creates stronger authority than generic news reactions.\n"
        + "- Benchmarks, source links, and screen proof can differentiate the channel.\n"
        + "- Two-channel model is useful: main channel for proof, Tech Toilet Talk for fast opinions.\n\n"
        + "## Fixes\n\n"
        + "- Lead with the result or tension in the first 5 seconds.\n"
        + "- Show one proof asset before explaining the whole context.\n"
        + "- Cut any section that does not help the viewer decide what to test next.\n"
        + "- Turn caveats into trust signals instead of apologizing for them.\n"
        + "- End with a concrete audience task or question.\n\n"
        + "## Experiments\n\n"
        + "- A/B hook: benchmark-result-first vs customer-problem-first.\n"
        + "- Try one screen-share proof within 15 seconds.\n"
        + "- Compare scripted main-channel take against unscripted Toilet Talk take.\n"
        + "- Track comments that ask for implementation details; convert repeated questions into next videos.\n\n"
        + "## Recording Feedback\n\n"
        + "- Target: record, save, and upload draft assets inside one hour.\n"
        + "- If the proof asset is not ready after 10 minutes, downgrade to Toilet Talk and schedule the main-channel version later.\n"
        + "- If the source claim is current/news-based, re-check it on the recording day.\n\n"
        + "## Open Questions\n\n"
        + "- Which 2-3 creators should become the comparison set?\n"
        + "- Which metric matters most this month: watch time, saves, comments, or leads?\n\n"
        + "## Follow-ups\n\n"
        + "- Add read-only platform performance snapshots when available.\n"
        + "- Feed the review into the next video package before recording.\n"
    )


def _automation_markdown(
    *,
    title: str,
    sources: list[str],
    recording_tool: str,
    date: str,
    tags: list[str],
) -> str:
    return (
        _frontmatter("publishing-automation-plan", date=date, sources=sources, tags=tags)
        + f"# Publishing Automation Plan - {title}\n\n"
        + "## Summary\n\n"
        + "Draft-only automation design for Riverside -> YouTube/TikTok/Instagram short-form distribution. It does not authenticate connectors or upload anything.\n\n"
        + "## Platforms\n\n"
        + "- Main YouTube channel: needs title, description, source links, thumbnail idea, transcript, and proof assets.\n"
        + "- Tech Toilet Talk: needs fast-take notes, not a full transcript.\n"
        + "- YouTube Shorts, TikTok, Instagram Reels: can use Riverside-generated clips after human review.\n\n"
        + "## Riverside Workflow\n\n"
        + f"- Record in {recording_tool} when the proof assets are ready.\n"
        + "- Use Riverside automatic clip suggestions as draft candidates only.\n"
        + "- Export clip names and notes into Workbench before any platform upload.\n"
        + "- Keep raw recordings out of Git; store only summaries, source links, and draft metadata.\n\n"
        + "## Upload Queue\n\n"
        + "| Asset | Platform | Status | Human Gate |\n"
        + "|---|---|---|---|\n"
        + "| Main video | YouTube | draft_metadata_ready | approve_before_upload |\n"
        + "| Short 1 | YouTube Shorts | draft_clip_candidate | approve_before_upload |\n"
        + "| Short 2 | TikTok | draft_clip_candidate | approve_before_upload |\n"
        + "| Short 3 | Instagram Reels | draft_clip_candidate | approve_before_upload |\n\n"
        + "## Connector Requirements\n\n"
        + "- Read-only performance import can be added first.\n"
        + "- Upload/publish connectors need separate credentials, least-privilege scopes, dry-run mode, and explicit operator approval.\n"
        + "- No token, cookie, keychain, session, or auth file is read by this plan.\n\n"
        + "## Approval Gates\n\n"
        + "- Upload, publish, schedule, delete, edit live metadata, comment, DM, or connector auth remain blocked.\n"
        + "- Human review required for title, description, claims, source links, and customer redaction.\n"
        + "- A future uploader must support dry-run, redacted evidence, and per-platform allowlists.\n\n"
        + "## Failure Modes\n\n"
        + "- Wrong channel selected.\n"
        + "- Customer/private screen appears in clip.\n"
        + "- Benchmark claim lacks environment details.\n"
        + "- Riverside auto-short cuts out the caveat.\n"
        + "- Connector rate limit or auth scope too broad.\n\n"
        + "## Open Questions\n\n"
        + "- Which account IDs and upload scopes are approved later?\n"
        + "- Should Riverside be source of truth for clips or only a clip suggestion tool?\n\n"
        + "## Follow-ups\n\n"
        + "- Build read-only performance import before upload automation.\n"
        + "- Build upload dry-run evidence before any live posting workflow.\n"
    )


def _calendar_markdown(
    *,
    title: str,
    sources: list[str],
    date: str,
    tags: list[str],
    timebox_minutes: int,
    recording_tool: str,
) -> str:
    return (
        _frontmatter("editorial-calendar", date=date, sources=sources, tags=tags)
        + f"# One-Hour Recording Slot - {title}\n\n"
        + "## Summary\n\n"
        + f"Timeboxed recording plan for `{title}`. Target slot: {timebox_minutes} minutes.\n\n"
        + "## Calendar\n\n"
        + f"- 00:00 Open {recording_tool}, OBS if needed, source tabs, Workbench package.\n"
        + "- 05:00 Decide main-channel vs Tech Toilet Talk vs both.\n"
        + "- 10:00 Record the main take or rough take.\n"
        + "- 35:00 Record short-form variants.\n"
        + "- 45:00 Save files, label assets, write source notes.\n"
        + "- 55:00 Mark unresolved proof questions.\n\n"
        + "## Dependencies\n\n"
        + "- Source URLs or benchmark proof for current/technical claims.\n"
        + "- Redacted customer/project signal when the story comes from client work.\n"
        + "- Recording setup checked before the slot starts.\n\n"
        + "## Risks\n\n"
        + "- Recording starts before proof assets are ready.\n"
        + "- The main-channel transcript becomes too long for the timebox.\n"
        + "- Shorts are uploaded without claim/source review.\n\n"
        + "## Open Questions\n\n"
        + "- Which day/time should this slot occupy?\n"
        + "- Which proof asset must be open before recording starts?\n\n"
        + "## Follow-ups\n\n"
        + "- After the slot, run creator review with the saved video notes.\n"
        + "- Keep uploads blocked until an approval workflow exists.\n"
    )


def _artifact_paths(workbench: Path, *, date: str, slug: str) -> list[tuple[str, Path]]:
    return [(artifact_type, workbench / folder / f"{date}-{slug}-{suffix}.md") for artifact_type, folder, suffix in ARTIFACT_ORDER]


def build_video_content_autopilot(
    *,
    workbench: Path,
    brief: str,
    source: list[str] | None = None,
    title: str = "",
    channel_mode: str = "both",
    recording_tool: str = "riverside",
    timebox_minutes: int = 60,
    customer_signal: str = "",
    benchmark_signal: str = "",
    competitor: list[str] | None = None,
    reviewed_asset: list[str] | None = None,
    require_sources: bool = False,
    require_current_sources: bool = False,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_brief = _compact(brief, limit=MAX_BRIEF_CHARS)
    clean_title = _title_from_brief(clean_brief, title)
    clean_channel_mode = channel_mode if channel_mode in {"main", "toilet-talk", "both"} else "both"
    clean_sources = []
    for item in [*(source or []), *_extract_urls(clean_brief, customer_signal, benchmark_signal)]:
        item = str(item).strip()
        if item and item not in clean_sources:
            clean_sources.append(item)
    clean_competitors = [str(item).strip() for item in competitor or [] if str(item).strip()]
    clean_reviewed_assets = [str(item).strip() for item in reviewed_asset or [] if str(item).strip()]
    errors = _safe_input_errors(
        {
            "brief": brief,
            "source": clean_sources,
            "title": clean_title,
            "customer_signal": customer_signal,
            "benchmark_signal": benchmark_signal,
            "competitor": clean_competitors,
            "reviewed_asset": clean_reviewed_assets,
        }
    )
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if timebox_minutes < 15 or timebox_minutes > 240:
        errors.append("timebox_minutes must be between 15 and 240")
    if require_sources and not any(item.startswith(("http://", "https://")) for item in clean_sources):
        errors.append("require_sources is set but no URL source was provided")
    current_like = bool(CURRENT_NEWS_RE.search(" ".join([clean_brief, benchmark_signal, clean_title])))
    if require_current_sources and current_like and not any(item.startswith(("http://", "https://")) for item in clean_sources):
        errors.append("current/latest/news/benchmark video requests need at least one URL source before packaging")
    if errors:
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": errors,
            "artifacts": [],
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": ["workbench validation is not PASS"],
            "artifacts": [],
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    candidates = _source_candidates(workbench, limit=8)
    tags = ["video-autopilot", "youtube", "toilet-talk", "riverside", "draft-only"]
    if current_like:
        tags.append("current-source-gate")
    if benchmark_signal:
        tags.append("benchmark")
    if customer_signal:
        tags.append("customer-signal")
    content_slug = _slugify(slug or clean_title)
    target_paths = _artifact_paths(workbench, date=date, slug=content_slug)
    existing = [_rel(path, workbench) for _artifact_type, path in target_paths if path.exists()]
    if existing and not overwrite:
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": [f"artifact already exists: {', '.join(existing)}"],
            "artifacts": [],
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    markdown_by_type = {
        "research-brief": _research_markdown(
            title=clean_title,
            brief=clean_brief,
            sources=clean_sources,
            candidates=candidates,
            customer_signal=customer_signal,
            benchmark_signal=benchmark_signal,
            date=date,
            tags=tags,
        ),
        "youtube-video-package": _youtube_markdown(
            title=clean_title,
            brief=clean_brief,
            sources=clean_sources,
            candidates=candidates,
            customer_signal=customer_signal,
            benchmark_signal=benchmark_signal,
            channel_mode=clean_channel_mode,
            recording_tool=recording_tool,
            timebox_minutes=timebox_minutes,
            date=date,
            tags=tags,
        ),
        "short-video-script-pack": _shorts_markdown(
            title=clean_title,
            sources=clean_sources,
            candidates=candidates,
            customer_signal=customer_signal,
            benchmark_signal=benchmark_signal,
            date=date,
            tags=tags,
        ),
        "creator-review-report": _creator_review_markdown(
            title=clean_title,
            sources=clean_sources,
            competitors=clean_competitors,
            reviewed_assets=clean_reviewed_assets,
            date=date,
            tags=tags,
        ),
        "publishing-automation-plan": _automation_markdown(
            title=clean_title,
            sources=clean_sources,
            recording_tool=recording_tool,
            date=date,
            tags=tags,
        ),
        "editorial-calendar": _calendar_markdown(
            title=clean_title,
            sources=clean_sources,
            date=date,
            tags=tags,
            timebox_minutes=timebox_minutes,
            recording_tool=recording_tool,
        ),
    }

    artifacts: list[dict[str, str]] = []
    artifact_errors: list[str] = []
    for artifact_type, path in target_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown_by_type[artifact_type], encoding="utf-8")
        rel = _rel(path, workbench)
        artifacts.append({"type": artifact_type, "relative_path": rel, "path": str(path)})
        artifact_errors.extend(validator.validate_markdown_file(path, workbench, template=False))

    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after video content autopilot")
    status = "PASS" if not artifact_errors else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "title": clean_title,
        "channel_mode": clean_channel_mode,
        "recording_tool": recording_tool,
        "timebox_minutes": timebox_minutes,
        "source_count": len(clean_sources),
        "source_paths": [str(candidate.get("path") or "") for candidate in candidates],
        "current_source_gate": bool(current_like),
        "errors": artifact_errors,
        "artifacts": artifacts,
        "validator": report,
        "live_actions_held": True,
        "held_live_action_terms": sorted(set(match.group(0).lower() for match in LIVE_UPLOAD_RE.finditer(clean_brief))),
        "secret_policy": _secret_policy(),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--title", default="")
    parser.add_argument("--channel-mode", choices=["main", "toilet-talk", "both"], default="both")
    parser.add_argument("--recording-tool", default="riverside")
    parser.add_argument("--timebox-minutes", type=int, default=60)
    parser.add_argument("--customer-signal", default="")
    parser.add_argument("--benchmark-signal", default="")
    parser.add_argument("--competitor", action="append", default=[])
    parser.add_argument("--reviewed-asset", action="append", default=[])
    parser.add_argument("--require-sources", action="store_true")
    parser.add_argument("--require-current-sources", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_video_content_autopilot(
        workbench=Path(args.workbench),
        brief=str(args.brief or ""),
        source=list(args.source or []),
        title=str(args.title or ""),
        channel_mode=str(args.channel_mode or "both"),
        recording_tool=str(args.recording_tool or "riverside"),
        timebox_minutes=int(args.timebox_minutes),
        customer_signal=str(args.customer_signal or ""),
        benchmark_signal=str(args.benchmark_signal or ""),
        competitor=list(args.competitor or []),
        reviewed_asset=list(args.reviewed_asset or []),
        require_sources=bool(args.require_sources),
        require_current_sources=bool(args.require_current_sources),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for artifact in payload.get("artifacts", []):
            print(f"- {artifact.get('relative_path')}")
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
