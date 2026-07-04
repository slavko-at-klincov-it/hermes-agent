#!/usr/bin/env python3
"""Build source-backed draft content packs from the Hermes Operator Workbench.

The helper reads only validator-approved Markdown artifacts. It writes draft-only
social, short-video, repurposing, podcast, and newsletter artifacts. It does not publish,
schedule, send, export, authenticate connectors, install services, expose model
endpoints, read env/auth files, or read raw customer data.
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
except ModuleNotFoundError:  # imported as scripts.operator_content_draft_pack in tests
    from scripts import operator_marketing_daily_brief as daily  # type: ignore
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_TOPIC_CHARS = 220
MAX_SLUG_CHARS = 80
ARTIFACT_ORDER = (
    ("social-draft-pack", "content/social", "social-draft-pack"),
    ("short-video-script-pack", "content/shorts", "short-video-script-pack"),
    ("repurposing-plan", "content/repurposing", "repurposing-plan"),
    ("podcast-production-pack", "content/podcast", "podcast-production-pack"),
    ("newsletter-issue", "content/newsletter", "newsletter-issue"),
)


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "content-draft-pack"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "content-draft-pack"


def _json_list(values: list[str]) -> str:
    return "[" + ", ".join(json.dumps(value, ensure_ascii=False) for value in values) + "]"


def _frontmatter(artifact_type: str, *, date: str, sources: list[str], tags: list[str]) -> str:
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {_json_list(sources[:30])}",
            f"tags: {_json_list(tags[:12])}",
            "status: draft",
            "customer_slug:",
            "---",
            "",
        ]
    )


def _safe_topic(value: str) -> str:
    clean = re.sub(r"\s+", " ", value.strip())
    if len(clean) > MAX_TOPIC_CHARS:
        clean = clean[:MAX_TOPIC_CHARS].rstrip() + " [truncated]"
    return clean


def _candidate_sources(candidates: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for candidate in candidates:
        rel = str(candidate.get("path") or "").strip()
        if rel and rel not in values:
            values.append(rel)
        for source in candidate.get("external_sources") or []:
            source_text = str(source).strip()
            if source_text and source_text not in values:
                values.append(source_text)
    return values


def _candidate_matches_source_filter(candidate: dict[str, Any], source_filter: list[str]) -> bool:
    if not source_filter:
        return True
    rel = str(candidate.get("path") or "").strip()
    path_filters = [
        item.strip()
        for item in source_filter
        if item.strip() and not item.strip().startswith(("http://", "https://"))
    ]
    if path_filters:
        return any(cleaned == rel or rel in cleaned for cleaned in path_filters)
    candidate_sources = [str(item).strip() for item in candidate.get("sources") or []]
    candidate_sources.extend(str(item).strip() for item in candidate.get("external_sources") or [])
    values = [rel, *candidate_sources]
    for wanted in source_filter:
        cleaned = wanted.strip()
        if not cleaned:
            continue
        is_url_filter = cleaned.startswith(("http://", "https://"))
        if cleaned == rel or (not is_url_filter and rel in cleaned):
            return True
        if not is_url_filter:
            continue
        if any(cleaned == value for value in values):
            return True
    return False


def _filter_candidates(candidates: list[dict[str, Any]], source_filter: list[str], *, limit: int) -> list[dict[str, Any]]:
    filtered = [candidate for candidate in candidates if _candidate_matches_source_filter(candidate, source_filter)]
    return filtered[: max(1, limit)]


def _source_note_lines(candidates: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for candidate in candidates[:8]:
        rel = str(candidate.get("path") or "").strip()
        summary = str(candidate.get("summary") or rel or "source artifact").strip()
        external = ", ".join(str(item) for item in candidate.get("external_sources") or [])
        if external:
            lines.append(f"- `{rel}`: {summary} Sources: {external}")
        else:
            lines.append(f"- `{rel}`: {summary} No external URL source; verify before public claims.")
        for note in candidate.get("source_notes") or []:
            note_text = str(note).strip()
            if note_text:
                lines.append(f"  - {note_text}")
    if not lines:
        lines.append("- No source artifacts available.")
    return lines


def _topic_from_candidates(topic: str, candidates: list[dict[str, Any]]) -> str:
    clean_topic = _safe_topic(topic)
    if clean_topic:
        return clean_topic
    if candidates:
        return _safe_topic(str(candidates[0].get("summary") or "Source-backed operator content pack"))
    return "Source-backed operator content pack"


def _first_candidate_summary(candidates: list[dict[str, Any]], topic: str) -> str:
    if candidates:
        return str(candidates[0].get("summary") or topic).strip()
    return topic


def _keyword_text(candidates: list[dict[str, Any]]) -> str:
    keywords: list[str] = []
    for candidate in candidates:
        for keyword in candidate.get("keywords") or []:
            keyword_text = str(keyword).strip()
            if keyword_text and keyword_text not in keywords:
                keywords.append(keyword_text)
            if len(keywords) >= 6:
                return ", ".join(keywords)
    return "local-ai, operator-os, source-backed"


def _common_summary(topic: str, candidates: list[dict[str, Any]], external_source_count: int) -> str:
    return (
        f"Draft-only content package for `{topic}`. "
        f"Source artifacts: {len(candidates)}; external URL sources: {external_source_count}. "
        "Verify technical and latest/current claims before approval."
    )


def _social_markdown(
    *,
    topic: str,
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    date: str,
    external_source_count: int,
) -> str:
    lead = _first_candidate_summary(candidates, topic)
    keywords = _keyword_text(candidates)
    source_notes = "\n".join(_source_note_lines(candidates))
    return (
        _frontmatter("social-draft-pack", date=date, sources=sources, tags=tags)
        + f"# Social Draft Pack - {topic}\n\n"
        + "## Summary\n\n"
        + _common_summary(topic, candidates, external_source_count)
        + "\n\n## Source Notes\n\n"
        + source_notes
        + "\n\n## LinkedIn Drafts\n\n"
        + f"- Authority post: {lead} What changed, why it matters for solo operators, one tradeoff, one clear next step.\n"
        + f"- Build-in-public post: how I would test `{topic}` for a customer before turning it into a claim.\n"
        + f"- Opinion post: tools are secondary; source discipline and repeatable gates decide whether `{topic}` is useful.\n\n"
        + "## Instagram Drafts\n\n"
        + f"- Carousel: 5 decisions behind `{topic}`.\n"
        + f"- Story poll: local, hybrid, or cloud for `{topic}`?\n"
        + "- Reel caption: one practical lesson, one risk, one question for the audience.\n\n"
        + "## TikTok / Shorts Concepts\n\n"
        + f"- Hook: Stop trusting demos. Test `{topic}` with source-backed notes first.\n"
        + f"- Hook: The fastest local-AI setup still fails if `{topic}` cannot explain its tradeoffs.\n"
        + "- Hook: If your RAG answer has no source, it is a guess with better formatting.\n\n"
        + "## Hooks\n\n"
        + f"- `{topic}` sounds simple until a real customer asks for proof.\n"
        + f"- I would not publish this claim until these sources are checked: {keywords}.\n"
        + "- The operator move: capture first, draft second, publish only after approval.\n\n"
        + "## CTA Options\n\n"
        + "- Ask me for the source-backed checklist.\n"
        + "- Comment with the tool or model you want compared next.\n"
        + "- Send one repeated customer question and I will turn it into a safe draft.\n\n"
        + "## Compliance / Risk Notes\n\n"
        + "- Draft only; do not publish, schedule, boost, export, or authenticate social connectors.\n"
        + "- Recheck current model/tool details against primary sources before approval.\n"
        + "- Remove customer identifiers and private implementation details before public use.\n\n"
        + "## Open Questions\n\n"
        + "- Which claim needs a fresher source before posting?\n"
        + "- Which channel gets the first human-polished draft?\n\n"
        + "## Follow-ups\n\n"
        + "- Run operator_workbench_validate.py --json.\n"
        + "- Convert the strongest LinkedIn draft into a human-reviewed final draft.\n"
    )


def _podcast_markdown(
    *,
    topic: str,
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    date: str,
    external_source_count: int,
) -> str:
    lead = _first_candidate_summary(candidates, topic)
    return (
        _frontmatter("podcast-production-pack", date=date, sources=sources, tags=tags)
        + f"# Podcast Production Pack - {topic}\n\n"
        + "## Summary\n\n"
        + _common_summary(topic, candidates, external_source_count)
        + "\n\n## Episode Angle\n\n"
        + f"`{topic}` as a practical solo-operator decision: what is real, what is hype, and what needs proof.\n\n"
        + "## Talking Points\n\n"
        + f"- Start from the operator pain: repeated questions, customers, and content pressure around `{topic}`.\n"
        + f"- Explain the source-backed signal: {lead}\n"
        + "- Name one implementation risk and one human approval gate.\n"
        + "- End with the repeatable Workbench habit: capture, verify, draft, then approve.\n\n"
        + "## Segment Plan\n\n"
        + "- 00:00 Hook and concrete operator problem.\n"
        + "- 01:00 What the source note says and what it does not prove yet.\n"
        + "- 03:00 Customer-safe tradeoff and local-AI/RAG implication.\n"
        + "- 05:00 Draft-only content reuse and next verification step.\n\n"
        + "## Clip Ideas\n\n"
        + f"- 20 seconds: why `{topic}` needs sources before posting.\n"
        + "- 30 seconds: one RAG/local-AI misconception corrected.\n"
        + "- 45 seconds: the Workbench habit for solo operators.\n\n"
        + "## Show Notes\n\n"
        + "\n".join(_source_note_lines(candidates))
        + "\n\n## Social Cutdowns\n\n"
        + f"- LinkedIn teaser: the hard part of `{topic}` is not the tool, it is the proof loop.\n"
        + "- Shorts teaser: do not publish latest/current claims from memory.\n"
        + "- Newsletter reuse: list the source, tradeoff, decision, and open question.\n\n"
        + "## Open Questions\n\n"
        + "- Which example can be shared without customer data?\n"
        + "- Which claim must be verified with a current primary source?\n\n"
        + "## Follow-ups\n\n"
        + "- Record only after source claims are reviewed.\n"
        + "- Keep raw customer details out of transcript notes.\n"
    )


def _short_video_markdown(
    *,
    topic: str,
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    date: str,
    external_source_count: int,
) -> str:
    lead = _first_candidate_summary(candidates, topic)
    source_notes = "\n".join(_source_note_lines(candidates))
    return (
        _frontmatter("short-video-script-pack", date=date, sources=sources, tags=tags)
        + f"# Short Video Script Pack - {topic}\n\n"
        + "## Summary\n\n"
        + _common_summary(topic, candidates, external_source_count)
        + " This pack turns the source note into daily TikTok, Shorts, Reels, and Toilet Talk cutdown scripts.\n\n"
        + "## Source Notes\n\n"
        + source_notes
        + "\n\n## Hook Matrix\n\n"
        + f"- Problem hook: `{topic}` fails when the proof loop is skipped.\n"
        + f"- Contrarian hook: the tool is not the story; the source trail behind `{topic}` is.\n"
        + "- Customer hook: repeated support questions are content signals only after redaction.\n"
        + "- Safety hook: draft locally, verify claims, then ask for explicit approval.\n\n"
        + "## Daily Short Scripts\n\n"
        + f"### Day 1 - Problem\n15s script: {lead} Name the pain, one tradeoff, and one source-backed next step.\n"
        + f"### Day 2 - Mistake\n20s script: Do not choose a model before defining the workflow for `{topic}`.\n"
        + "### Day 3 - Proof\n20s script: show the checklist: source, decision, risk, open question, approval gate.\n"
        + "### Day 4 - Customer Question\n20s script: turn one redacted support objection into a safe answer draft.\n"
        + "### Day 5 - CTA\n15s script: ask for the repeated local-AI/RAG question the viewer wants tested next.\n\n"
        + "## Toilet Talk Cutdown\n\n"
        + f"- 30-second cutdown: what `{topic}` changed, what is still unproven, and what the operator would test next.\n"
        + "- 15-second cutdown: one wrong assumption and one safer operator move.\n"
        + "- Caption bridge: point back to the LinkedIn draft or newsletter source note.\n\n"
        + "## Shot List\n\n"
        + "- Face-to-camera opener.\n"
        + "- Screen or notebook shot with the source/checklist, no customer data visible.\n"
        + "- One text overlay naming the tradeoff.\n"
        + "- Close on one question or CTA.\n\n"
        + "## Captions\n\n"
        + f"- `{topic}` needs sources before it becomes advice.\n"
        + "- Local AI is useful when the boring proof loop survives real questions.\n"
        + "- Save this if you are comparing RAG, vLLM, Ollama, llama.cpp, or Open WebUI for a real workflow.\n\n"
        + "## Repurposing Map\n\n"
        + "- Day 1 becomes a LinkedIn opener.\n"
        + "- Day 2 becomes an Instagram carousel slide.\n"
        + "- Day 3 becomes a newsletter checklist.\n"
        + "- Day 4 becomes a support FAQ seed.\n"
        + "- Day 5 becomes a podcast CTA.\n\n"
        + "## Approval Gates\n\n"
        + "- No upload, publish, schedule, boost, or platform connector auth from this pack.\n"
        + "- Remove customer identifiers, private screens, internal URLs, and unsupported benchmark claims before approval.\n"
        + "- Recheck latest/current claims against primary sources before public use.\n\n"
        + "## Open Questions\n\n"
        + "- Which script can be recorded without exposing customer context?\n"
        + "- Which claim needs a fresher source before recording?\n\n"
        + "## Follow-ups\n\n"
        + "- Pick one daily script for human polish.\n"
        + "- Validate the Workbench after edits.\n"
    )


def _repurposing_markdown(
    *,
    topic: str,
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    date: str,
    external_source_count: int,
) -> str:
    lead = _first_candidate_summary(candidates, topic)
    source_notes = "\n".join(_source_note_lines(candidates))
    return (
        _frontmatter("repurposing-plan", date=date, sources=sources, tags=tags)
        + f"# Repurposing Plan - {topic}\n\n"
        + "## Summary\n\n"
        + f"Cross-channel repurposing plan for `{topic}`. "
        + _common_summary(topic, candidates, external_source_count)
        + "\n\n## Source Notes\n\n"
        + source_notes
        + "\n\n## Source Assets\n\n"
        + f"- Lead insight: {lead}\n"
        + "- Social draft pack: long-form authority, comments, and CTA options.\n"
        + "- Short-video script pack: hooks, Toilet Talk cutdowns, shot list, and captions.\n"
        + "- Podcast production pack: segment plan, clip ideas, and show-note material.\n"
        + "- Newsletter issue: sourced synthesis and reuse ideas.\n\n"
        + "## Channel Adaptations\n\n"
        + f"- LinkedIn: keep the reasoning arc for `{topic}`, one tradeoff, one source caveat, and one low-pressure CTA.\n"
        + "- TikTok / Shorts / Reels: compress to one hook, one lesson, one visual proof cue, and one question.\n"
        + "- Podcast / Toilet Talk: expand uncertainty, implementation detail, and operator context.\n"
        + "- Newsletter: preserve source links, decisions, open questions, and follow-up tasks.\n"
        + "- Support / FAQ: turn repeated questions into redacted customer-safe language only.\n\n"
        + "## Asset Matrix\n\n"
        + "| Source | Reuse Asset | Target Channel | Needed Edit | Live Gate |\n"
        + "|---|---|---|---|---|\n"
        + "| LinkedIn draft | Carousel outline | LinkedIn / Instagram | Shorten and add source caveat | hold_live_actions |\n"
        + "| Short script | Toilet Talk cutdown | TikTok / Shorts / Reels | Record and remove unsupported claims | hold_live_actions |\n"
        + "| Podcast segment | Quote card | LinkedIn / Newsletter | Select safe quote | hold_live_actions |\n"
        + "| Newsletter story | SEO / FAQ seed | Website / Support | Verify source and remove customer detail | hold_live_actions |\n"
        + "| Customer insight | Objection post | LinkedIn / Email draft | Anonymize and add approval note | hold_live_actions |\n\n"
        + "## Reuse Schedule\n\n"
        + "- Day 1: select the lead draft for human review only.\n"
        + "- Day 2: turn the same idea into a short script and carousel outline.\n"
        + "- Day 3: record a Toilet Talk draft and extract quote-card candidates.\n"
        + "- Day 4: fold the strongest proof loop into newsletter and FAQ drafts.\n"
        + "- Day 5: feed redacted read-only performance notes into the next iteration.\n\n"
        + "## Approval Gates\n\n"
        + "- No publish, schedule, export, connector auth, or asset upload.\n"
        + "- Human review required before platform-native formatting, customer send, CMS update, paid distribution, or connector use.\n"
        + "- Recheck current/local-AI claims against primary sources before approval.\n\n"
        + "## Open Questions\n\n"
        + "- Which source asset becomes the lead asset?\n"
        + "- Which channel needs the strictest claim trimming?\n\n"
        + "## Follow-ups\n\n"
        + "- Select one lead asset for the approval pack.\n"
        + "- Feed read-only performance signals into the next iteration.\n"
        + "- Run operator_workbench_validate.py --json after edits.\n"
    )


def _newsletter_markdown(
    *,
    topic: str,
    candidates: list[dict[str, Any]],
    sources: list[str],
    tags: list[str],
    date: str,
    external_source_count: int,
) -> str:
    lead = _first_candidate_summary(candidates, topic)
    return (
        _frontmatter("newsletter-issue", date=date, sources=sources, tags=tags)
        + f"# Newsletter Issue - {topic}\n\n"
        + "## Summary\n\n"
        + _common_summary(topic, candidates, external_source_count)
        + "\n\n## Subject Lines\n\n"
        + f"- The operator note behind `{topic}`\n"
        + "- Source-backed local AI beats tool-chasing\n"
        + "- What I would verify before publishing this claim\n\n"
        + "## Opening\n\n"
        + f"This week I am turning one repeated operator signal into a safer draft: {lead}\n\n"
        + "## Main Story\n\n"
        + f"`{topic}` is useful only if it survives a proof loop: source note, decision, tradeoff, open question, and human approval. "
        + "The practical move is to separate what the source says from what I infer for customers or content.\n\n"
        + "## Links / Sources\n\n"
        + "\n".join(_source_note_lines(candidates))
        + "\n\n## CTA\n\n"
        + "- Reply with one local-AI or RAG question you keep repeating.\n"
        + "- Ask for the draft-only checklist before turning this into a public claim.\n\n"
        + "## Reuse Ideas\n\n"
        + "- Turn the main story into a LinkedIn post with one tradeoff.\n"
        + "- Turn the source note into a 30-second Toilet Talk clip.\n"
        + "- Turn the open question into a customer-safe support FAQ draft.\n\n"
        + "## Open Questions\n\n"
        + "- Which reader segment should this issue serve first?\n"
        + "- Which current/latest detail needs a fresh source?\n\n"
        + "## Follow-ups\n\n"
        + "- Validate the Workbench after writing.\n"
        + "- Do not send through newsletter software without explicit approval.\n"
    )


def _artifact_paths(workbench: Path, *, date: str, slug: str) -> list[tuple[str, Path]]:
    return [
        (artifact_type, workbench / folder / f"{date}-{slug}-{suffix}.md")
        for artifact_type, folder, suffix in ARTIFACT_ORDER
    ]


def build_content_draft_pack(
    *,
    workbench: Path,
    topic: str = "",
    source: list[str] | None = None,
    limit: int = 8,
    require_sources: bool = False,
    date: str = DEFAULT_DATE,
    slug: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    workbench = workbench.expanduser()
    clean_sources = [str(item).strip() for item in source or [] if str(item).strip()]
    errors: list[str] = []
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        errors.append("date must be YYYY-MM-DD")
    if validator.SECRET_VALUE_RE.search(topic) or validator.PROTECTED_PATH_RE.search(topic):
        errors.append("topic contains token-like content or protected auth/raw-data path")
    for index, item in enumerate(clean_sources):
        if validator.SECRET_VALUE_RE.search(item) or validator.PROTECTED_PATH_RE.search(item):
            errors.append(f"source[{index}] contains token-like content or protected auth/raw-data path")
    validation = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    if validation.get("status") != "PASS":
        errors.append("workbench validation is not PASS")
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": errors,
            "artifacts": [],
            "source_count": 0,
            "external_source_count": 0,
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }
    if errors:
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": errors,
            "artifacts": [],
            "source_count": 0,
            "external_source_count": 0,
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    candidate_limit = 500 if clean_sources else max(1, limit)
    candidates = daily._source_candidates(workbench, limit=candidate_limit)
    candidates = _filter_candidates(candidates, clean_sources, limit=max(1, limit))
    external_source_count = sum(len(candidate.get("external_sources", [])) for candidate in candidates)
    if require_sources and external_source_count == 0:
        if clean_sources:
            errors.append("no source-backed Workbench artifacts matched the requested source filter")
        else:
            errors.append("no source-backed Workbench artifacts found")
    clean_topic = _topic_from_candidates(topic, candidates)
    content_slug = _slugify(slug or clean_topic)
    target_paths = _artifact_paths(workbench, date=date, slug=content_slug)
    existing = [path.relative_to(workbench).as_posix() for _artifact_type, path in target_paths if path.exists()]
    if existing and not overwrite:
        errors.append(f"artifact already exists: {', '.join(existing)}")
    if errors:
        return {
            "status": "REVISE",
            "workbench": str(workbench),
            "errors": errors,
            "artifacts": [],
            "source_count": len(candidates),
            "external_source_count": external_source_count,
            "source_paths": [str(candidate.get("path") or "") for candidate in candidates],
            "source_filter": clean_sources,
            "validator": {"status": validation.get("status"), "checks": validation.get("checks", [])},
            "live_actions_held": True,
            "secret_policy": _secret_policy(),
        }

    sources = _candidate_sources(candidates)
    tags = ["content", "draft-pack", "operator-os"]
    for candidate in candidates:
        for tag in candidate.get("tags") or []:
            tag_text = str(tag).strip()
            if tag_text and tag_text not in tags:
                tags.append(tag_text)
            if len(tags) >= 10:
                break
    markdown_by_type = {
        "social-draft-pack": _social_markdown(
            topic=clean_topic,
            candidates=candidates,
            sources=sources,
            tags=tags,
            date=date,
            external_source_count=external_source_count,
        ),
        "short-video-script-pack": _short_video_markdown(
            topic=clean_topic,
            candidates=candidates,
            sources=sources,
            tags=tags,
            date=date,
            external_source_count=external_source_count,
        ),
        "repurposing-plan": _repurposing_markdown(
            topic=clean_topic,
            candidates=candidates,
            sources=sources,
            tags=tags,
            date=date,
            external_source_count=external_source_count,
        ),
        "podcast-production-pack": _podcast_markdown(
            topic=clean_topic,
            candidates=candidates,
            sources=sources,
            tags=tags,
            date=date,
            external_source_count=external_source_count,
        ),
        "newsletter-issue": _newsletter_markdown(
            topic=clean_topic,
            candidates=candidates,
            sources=sources,
            tags=tags,
            date=date,
            external_source_count=external_source_count,
        ),
    }

    artifacts: list[dict[str, str]] = []
    artifact_errors: list[str] = []
    for artifact_type, path in target_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown_by_type[artifact_type], encoding="utf-8")
        rel = path.relative_to(workbench).as_posix()
        artifacts.append({"type": artifact_type, "relative_path": rel, "path": str(path)})
        artifact_errors.extend(validator.validate_markdown_file(path, workbench, template=False))

    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    if report.get("status") != "PASS":
        artifact_errors.append("workbench validation failed after content draft pack")
    status = "PASS" if not artifact_errors else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "date": date,
        "topic": clean_topic,
        "errors": artifact_errors,
        "artifacts": artifacts,
        "source_count": len(candidates),
        "external_source_count": external_source_count,
        "source_paths": [str(candidate.get("path") or "") for candidate in candidates],
        "source_filter": clean_sources,
        "validator": report,
        "live_actions_held": True,
        "secret_policy": _secret_policy(),
    }


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
        "live_publish_attempted": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--topic", default="")
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--require-sources", action="store_true")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_content_draft_pack(
        workbench=Path(args.workbench),
        topic=str(args.topic or ""),
        source=list(args.source or []),
        limit=max(1, int(args.limit)),
        require_sources=bool(args.require_sources),
        date=str(args.date),
        slug=str(args.slug or ""),
        overwrite=bool(args.overwrite),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        print(f"sources={payload['source_count']} external_sources={payload['external_source_count']}")
        for artifact in payload.get("artifacts", []):
            print(f"- {artifact.get('relative_path')}")
        for error in payload.get("errors", []):
            print(f"error: {error}", file=sys.stderr)
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
