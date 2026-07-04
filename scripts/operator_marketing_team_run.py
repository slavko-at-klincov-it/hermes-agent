#!/usr/bin/env python3
"""Create a draft-only Hermes Operator Workbench marketing-team run package."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import operator_workbench_validate as validator
except ModuleNotFoundError:  # imported as scripts.operator_marketing_team_run in tests
    from scripts import operator_workbench_validate as validator  # type: ignore


DEFAULT_WORKBENCH = Path("/Users/slavkoklincov/Code/HermesOperatorWorkbench")
DEFAULT_DATE = dt.date.today().isoformat()
MAX_BRIEF_CHARS = 2000
MAX_SLUG_CHARS = 64
SOURCE_SENSITIVE_CAMPAIGN_RE = re.compile(
    r"\b(?:latest|current|aktuell|neueste|heute|today|"
    r"local[- ]?ai|lokale ki|llm|rag|vllm|ollama|llama\.cpp|mlx|"
    r"open webui|huggingface|model|modell|quant|benchmark)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ArtifactSpec:
    role: str
    artifact_type: str
    relative_path: str
    title: str


SUPPORTING_ARTIFACTS = (
    ArtifactSpec("marketing-strategy", "marketing-strategy", "marketing/strategy/{date}-{slug}-strategy.md", "Marketing Strategy"),
    ArtifactSpec("audience-research", "audience-profile", "marketing/audience/{date}-{slug}-audience.md", "Audience Profile"),
    ArtifactSpec("campaign-planner", "campaign-plan", "marketing/campaigns/{date}-{slug}-campaign.md", "Campaign Plan"),
    ArtifactSpec("campaign-planner", "editorial-calendar", "marketing/calendar/{date}-{slug}-editorial-calendar.md", "Editorial Calendar"),
    ArtifactSpec("copywriter", "brand-voice-guide", "marketing/voice/{date}-{slug}-brand-voice.md", "Brand Voice Guide"),
    ArtifactSpec("copywriter", "social-draft-pack", "content/social/{date}-{slug}-social-drafts.md", "Social Draft Pack"),
    ArtifactSpec("social-distribution", "short-video-script-pack", "content/shorts/{date}-{slug}-short-video-scripts.md", "Short Video Script Pack"),
    ArtifactSpec("social-distribution", "repurposing-plan", "content/repurposing/{date}-{slug}-repurposing-plan.md", "Repurposing Plan"),
    ArtifactSpec("social-distribution", "distribution-plan", "marketing/distribution/{date}-{slug}-distribution.md", "Distribution Plan"),
    ArtifactSpec("podcast-producer", "podcast-production-pack", "content/podcast/{date}-{slug}-podcast-pack.md", "Podcast Production Pack"),
    ArtifactSpec("newsletter-editor", "newsletter-issue", "content/newsletter/{date}-{slug}-newsletter.md", "Newsletter Issue"),
    ArtifactSpec("growth-analytics", "analytics-report", "marketing/analytics/{date}-{slug}-measurement.md", "Measurement Plan"),
    ArtifactSpec("growth-analytics", "experiment-plan", "marketing/experiments/{date}-{slug}-experiment-plan.md", "Experiment Plan"),
    ArtifactSpec("customer-insights", "customer-insight-brief", "marketing/customer-insights/{date}-{slug}-customer-insights.md", "Customer Insight Brief"),
    ArtifactSpec("seo-content", "seo-content-brief", "marketing/seo/{date}-{slug}-seo-brief.md", "SEO Content Brief"),
    ArtifactSpec("ads-planner", "ads-campaign-plan", "marketing/ads/{date}-{slug}-ads-plan.md", "Ads Campaign Plan"),
    ArtifactSpec("email-lifecycle", "email-lifecycle-plan", "marketing/email/{date}-{slug}-email-lifecycle.md", "Email Lifecycle Plan"),
    ArtifactSpec("community-pr", "community-pr-plan", "marketing/community-pr/{date}-{slug}-community-pr.md", "Community PR Plan"),
    ArtifactSpec("revops-automation", "revops-workflow-draft", "marketing/revops/{date}-{slug}-revops-workflow.md", "RevOps Workflow Draft"),
    ArtifactSpec("marketing-team", "marketing-handoff-log", "marketing/team-runs/{date}-{slug}-handoff-log.md", "Marketing Handoff Log"),
    ArtifactSpec("marketing-reviewer", "marketing-team-review", "marketing/team-runs/{date}-{slug}-team-review.md", "Marketing Team Review"),
)
TEAM_RUN_SPEC = ArtifactSpec(
    "marketing-team",
    "campaign-sprint-pack",
    "marketing/team-runs/{date}-{slug}-campaign-sprint.md",
    "Campaign Sprint Pack",
)
PHASE_NAMES_BY_TYPE = {
    "marketing-strategy": "Strategy",
    "audience-profile": "Audience",
    "campaign-plan": "Campaign",
    "editorial-calendar": "Editorial Calendar",
    "brand-voice-guide": "Brand Voice",
    "social-draft-pack": "Content",
    "short-video-script-pack": "Short Video Scripts",
    "repurposing-plan": "Repurposing",
    "distribution-plan": "Distribution",
    "podcast-production-pack": "Podcast",
    "newsletter-issue": "Newsletter",
    "analytics-report": "Measurement",
    "experiment-plan": "Experiment",
    "customer-insight-brief": "Customer Insights",
    "seo-content-brief": "SEO",
    "ads-campaign-plan": "Ads",
    "email-lifecycle-plan": "Email Lifecycle",
    "community-pr-plan": "Community / PR",
    "revops-workflow-draft": "RevOps",
    "marketing-handoff-log": "Handoff",
    "marketing-team-review": "Review",
}


def _slugify(value: str) -> str:
    lowered = value.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    lowered = lowered.strip("-")
    if not lowered:
        lowered = "marketing-team-run"
    return lowered[:MAX_SLUG_CHARS].strip("-") or "marketing-team-run"


def _frontmatter(
    artifact_type: str,
    *,
    date: str,
    sources: list[str],
    tags: list[str],
    customer_slug: str = "",
) -> str:
    source_text = "[" + ", ".join(json.dumps(source, ensure_ascii=False) for source in sources) + "]"
    tag_text = "[" + ", ".join(tags) + "]"
    customer_line = f"customer_slug: {customer_slug}" if customer_slug else "customer_slug:"
    return "\n".join(
        [
            "---",
            f"type: {artifact_type}",
            f"date: {date}",
            f"sources: {source_text}",
            f"tags: {tag_text}",
            "status: draft",
            customer_line,
            "---",
            "",
        ]
    )


def _source_notes(sources: list[str]) -> str:
    if not sources:
        return "- No external sources provided yet; treat claims as operator assumptions until verified."
    return "\n".join(f"- {source}" for source in sources)


def _source_urls(sources: list[str]) -> list[str]:
    urls: list[str] = []
    for source in sources:
        cleaned = source.strip()
        if cleaned.startswith(("http://", "https://")) and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _brief_keywords(brief: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{2,}", brief.lower())
    stopwords = {
        "und", "oder", "der", "die", "das", "ein", "eine", "als", "fuer", "mit", "von", "den", "dem",
        "the", "and", "for", "with", "from", "into", "this", "that", "sprint", "content",
    }
    keywords: list[str] = []
    for word in words:
        if word in stopwords or word in keywords:
            continue
        keywords.append(word)
        if len(keywords) >= 6:
            break
    return keywords or ["operator", "local-ai", "marketing"]


def _keyword_text(brief: str) -> str:
    return ", ".join(_brief_keywords(brief))


def _handoff_run_state_table(manifest: list[str]) -> str:
    rows = [
        "| Phase | Owner | Status | Input Artifact | Output Artifact | Next Owner | Live Gate |",
        "|---|---|---|---|---|---|---|",
    ]
    previous_output = "operator-brief"
    for idx, (spec, output_path) in enumerate(zip(SUPPORTING_ARTIFACTS, manifest)):
        next_owner = SUPPORTING_ARTIFACTS[idx + 1].role if idx + 1 < len(SUPPORTING_ARTIFACTS) else "marketing-team"
        status = "review_ready" if spec.artifact_type == "marketing-team-review" else "draft_ready"
        rows.append(
            "| {phase} | {owner} | {status} | {input_artifact} | {output_artifact} | {next_owner} | hold_live_actions |".format(
                phase=PHASE_NAMES_BY_TYPE.get(spec.artifact_type, spec.title),
                owner=spec.role,
                status=status,
                input_artifact=previous_output,
                output_artifact=output_path,
                next_owner=next_owner,
            )
        )
        previous_output = output_path
    return "\n".join(rows)


def _section_text(
    section: str,
    *,
    brief: str,
    role: str,
    artifact_type: str,
    manifest: list[str],
    sources: list[str],
) -> str:
    manifest_text = "\n".join(f"- {item}" for item in manifest)
    keywords = _keyword_text(brief)
    generic = f"Draft from operator brief: {brief}\n\nRole owner: `{role}`."

    by_type: dict[str, dict[str, str]] = {
        "marketing-strategy": {
            "Summary": f"Strategy draft for `{brief}`. Working keywords: {keywords}.",
            "Positioning": (
                "- Position as a practical solo-operator offer, not a generic AI trend post.\n"
                "- Lead with business outcome, local implementation proof, and clear risk boundaries.\n"
                "- Use the narrative: current tech change -> operator pain -> concrete local-AI workflow."
            ),
            "Audience": (
                "- Primary: owner-led SMBs and IT decision makers who need AI value without cloud lock-in.\n"
                "- Secondary: technical founders and consultants comparing local LLM, RAG, vLLM, Ollama, and Open WebUI paths.\n"
                "- Exclude: audiences looking for hype-only content or fully managed live publishing."
            ),
            "Offers": (
                "- Diagnostic call: identify one local-AI/RAG use case and deployment risk.\n"
                "- Implementation sprint: local model serving, RAG prototype, evaluation checklist.\n"
                "- Retainer angle: monthly model/tooling watch plus customer-safe automation drafts."
            ),
            "Channels": "- LinkedIn for authority.\n- Shorts/TikTok for fast hooks.\n- Podcast for proof and personality.\n- Newsletter for weekly synthesis.",
            "Content Pillars": (
                "- Local AI explained without hype.\n- Real implementation lessons.\n- Tool comparisons and tradeoffs.\n"
                "- Customer-safe RAG/LLM patterns.\n- Solo-operator behind-the-scenes."
            ),
            "Risks": "- Do not claim benchmark certainty without sources.\n- Do not publish customer details.\n- Do not promise autonomous live actions.",
            "Decisions": "- Default to draft-only content.\n- Use source-backed claims when links are available.\n- Keep CTA consultative, not aggressive.",
            "Open Questions": "- Which customer segment should be prioritized first?\n- Which proof point can be safely referenced?",
            "Follow-ups": "- Add verified sources.\n- Turn the strongest angle into one publish-ready LinkedIn draft after approval.",
        },
        "audience-profile": {
            "Summary": f"Audience profile for `{brief}` with assumptions labeled until source/customer evidence is added.",
            "Segment": "- Solo founders, IT leads, and SMB operators evaluating practical local-AI adoption.",
            "Jobs To Be Done": "- Understand what changed.\n- Decide whether local AI is worth implementing.\n- Avoid wrong architecture and compliance mistakes.",
            "Pain Points": "- Too many tools and model releases.\n- Unclear RAG architecture choices.\n- Fear of leaking data into cloud services.\n- No time to compare Ollama, llama.cpp, vLLM, Open WebUI, MLX, and hosted APIs.",
            "Objections": "- Is local AI mature enough?\n- What does this cost to run?\n- Who maintains it after the demo?\n- How do we measure answer quality?",
            "Buying Triggers": "- A customer support bottleneck.\n- Internal knowledge search pain.\n- Data-residency pressure.\n- A competitor publicly adopting AI workflows.",
            "Language Patterns": "- `I need this to work locally.`\n- `What is the simplest safe setup?`\n- `Can we do RAG without exposing customer data?`",
            "Source Notes": _source_notes(sources),
            "Open Questions": "- Which vertical has the strongest urgent pain?\n- What exact phrases have customers used recently?",
            "Follow-ups": "- Add real call notes as redacted summaries.\n- Create objection-specific post drafts.",
        },
        "campaign-plan": {
            "Summary": f"Seven-day campaign plan for `{brief}`.",
            "Goal": "- Create visible authority around one concrete local-AI problem.\n- Produce draft assets for LinkedIn, Shorts, podcast, and newsletter.",
            "Offer": "- Soft CTA: request a local-AI/RAG architecture review or implementation sprint.",
            "Audience": "- Technical SMB operators and decision makers who need pragmatic AI implementation advice.",
            "Key Message": f"`{brief}` becomes credible when the operator shows architecture choices, tradeoffs, and safe next steps.",
            "Channel Plan": "- Day 1 LinkedIn problem framing.\n- Day 2 Shorts hook.\n- Day 3 implementation note.\n- Day 4 podcast segment.\n- Day 5 objection post.\n- Day 6 checklist.\n- Day 7 recap/newsletter.",
            "Asset List": "- 3 LinkedIn drafts.\n- 5 short-video hooks.\n- 1 podcast outline.\n- 1 newsletter skeleton.\n- 1 CTA block.",
            "Draft Tasks": "- Copywriter creates first-pass posts.\n- Distribution adapts by channel.\n- Analytics defines read-only measurement.\n- Operator approves before publishing.",
            "Measurement": "- Track saves, replies, qualified DMs, profile clicks, and booked calls manually or read-only.",
            "Approval Gates": "- Human approval required before publish, schedule, export, customer send, connector auth, ads launch, or CRM update.",
            "Open Questions": "- Which day should include the strongest customer-safe proof?\n- Which CTA is acceptable for this week?",
            "Follow-ups": "- Convert approved drafts into platform-native copy.\n- Add source URLs before making technical claims.",
        },
        "editorial-calendar": {
            "Summary": f"Draft editorial calendar for `{brief}`. No scheduling, exporting, or platform mutation is performed.",
            "Calendar": (
                "| Day | Primary Asset | Supporting Reuse | Owner | Approval |\n"
                "|---|---|---|---|---|\n"
                "| 1 | LinkedIn problem framing | Story poll | copywriter | human review |\n"
                "| 2 | Short-video hook | Instagram reel | podcast-producer | human review |\n"
                "| 3 | Implementation lesson | Newsletter note | marketing-strategy | human review |\n"
                "| 4 | Toilet Talk segment | Social cutdowns | podcast-producer | human review |\n"
                "| 5 | Objection answer | Support FAQ seed | customer-insights | human review |\n"
                "| 6 | Checklist post | SEO outline | seo-content | human review |\n"
                "| 7 | Recap/newsletter draft | Next sprint prompt | newsletter-editor | human review |"
            ),
            "Dependencies": "- Source links for current claims.\n- Brand voice review.\n- Human-selected lead asset.\n- Approval before any publish or schedule step.",
            "Risks": "- Calendar dates are draft slots, not scheduled posts.\n- Avoid implying live channel commitments without operator approval.",
            "Open Questions": "- Which day gets the strongest proof point?\n- Which asset should be skipped if the operator has no time?",
            "Follow-ups": "- Convert approved slots into platform-native drafts only after source and voice review.",
        },
        "brand-voice-guide": {
            "Summary": f"Brand voice guide for `{brief}` so drafts sound like a pragmatic solo IT operator.",
            "Voice Principles": "- Direct, practical, implementation-aware.\n- Admit uncertainty.\n- Explain tradeoffs without hype.\n- Prefer proof and checklists over grand claims.",
            "Phrases To Use": "- `Here is the tradeoff.`\n- `This is a draft, not a live recommendation.`\n- `The boring proof loop matters.`\n- `Customer data needs approval gates.`",
            "Phrases To Avoid": "- `Revolutionary`.\n- `Fully autonomous`.\n- `Guaranteed ROI`.\n- `Just plug it in`.\n- Any customer-identifying anecdote.",
            "Tone By Channel": "- LinkedIn: concrete and consultative.\n- Shorts: sharp hook, one lesson.\n- Podcast: conversational and honest.\n- Newsletter: sourced synthesis.",
            "Example Rewrites": "- Hype: `AI will change everything.`\n- Voice: `The useful question is which workflow survives real data, sources, and maintenance.`",
            "Risk Notes": "- Do not over-humanize into fake certainty.\n- Remove customer details and unsupported benchmark claims.",
            "Open Questions": "- Which words does the operator never want to use?\n- Which German/English mix fits the channel?",
            "Follow-ups": "- Apply this guide to the selected lead asset before approval review.",
        },
        "social-draft-pack": {
            "Summary": f"Draft-only social package for `{brief}`.",
            "Source Notes": _source_notes(sources),
            "LinkedIn Drafts": (
                "### LinkedIn Draft 1\n"
                f"Everyone talks about `{brief}`. The hard part is not the model. It is choosing a workflow that survives real customer data, retrieval quality, and maintenance.\n\n"
                "My current rule: start with one painful question, one trusted corpus, one evaluation checklist, then decide whether Ollama, llama.cpp, vLLM, MLX, or a hosted API is the right serving path.\n\n"
                "CTA: Want the checklist as a draft architecture review?\n\n"
                "### LinkedIn Draft 2\n"
                "Local AI is not automatically safer. It is safer only when secrets, raw attachments, model access, logs, and approval gates are designed explicitly.\n\n"
                f"This sprint focuses on `{brief}` and turns the vague AI discussion into an implementation decision.\n\n"
                "### LinkedIn Draft 3\n"
                "If your RAG demo works only on perfect questions, it is not ready. The useful test is: can it answer messy customer questions, cite its source, and admit uncertainty?"
            ),
            "Instagram Drafts": "- Carousel: `Local AI in 5 decisions`.\n- Reel: `The RAG mistake I see most often`.\n- Story poll: `Would you run AI locally for customer data?`",
            "TikTok / Shorts Concepts": "- Hook: `Stop choosing models first. Choose the workflow first.`\n- Hook: `Ollama vs vLLM is the wrong first question.`\n- Hook: `Your RAG system needs an evaluation set before another vector DB.`",
            "Hooks": "- `Everyone asks which model. I ask where the data lives.`\n- `A local LLM without evals is just a faster guess.`\n- `The boring architecture choice saves the project.`",
            "CTA Options": "- `DM me \"LOCAL\" for a draft checklist.`\n- `Reply with your current RAG bottleneck.`\n- `Book a small architecture review before buying more tooling.`",
            "Compliance / Risk Notes": "- Draft only.\n- Remove customer-identifying details.\n- Verify model/tool claims before publishing.",
            "Open Questions": "- Which draft matches the operator voice best?\n- Which claim needs a source before approval?",
            "Follow-ups": "- Humanize one LinkedIn draft.\n- Record one 45-second short from the strongest hook.",
        },
        "short-video-script-pack": {
            "Summary": f"Short-form video script pack for `{brief}` across TikTok, Shorts, Reels, and Toilet Talk cutdowns.",
            "Source Notes": _source_notes(sources),
            "Hook Matrix": (
                "- Problem hook: `Stop choosing models before the workflow is clear.`\n"
                "- Contrarian hook: `Ollama vs vLLM is not the first question.`\n"
                "- Proof hook: `A RAG answer without a source is just a formatted guess.`\n"
                "- Customer hook: `Turn repeated support questions into redacted scripts, not public anecdotes.`"
            ),
            "Daily Short Scripts": (
                f"### Day 1 - Problem\n15s: `{brief}` as one concrete operator pain, one tradeoff, one source-backed next step.\n\n"
                "### Day 2 - Mistake\n20s: explain why tool choice before workflow choice wastes time.\n\n"
                "### Day 3 - Proof\n20s: show the proof loop: source, decision, risk, open question, approval gate.\n\n"
                "### Day 4 - Customer Question\n20s: answer a redacted RAG/local-AI objection without naming a customer.\n\n"
                "### Day 5 - CTA\n15s: ask viewers which repeated local-AI question should become the next Workbench note."
            ),
            "Toilet Talk Cutdown": (
                f"- 30-second segment: what changed around `{brief}`, what is still unverified, and what the operator would test next.\n"
                "- 15-second cut: one wrong assumption and one safer operator move.\n"
                "- Outro bridge: point to the LinkedIn draft, newsletter note, or support FAQ seed."
            ),
            "Shot List": (
                "- Face-to-camera hook.\n"
                "- Source/checklist visual with no customer data visible.\n"
                "- One on-screen tradeoff.\n"
                "- Close with one question or low-pressure CTA."
            ),
            "Captions": (
                f"- `{brief}` needs a source trail before it becomes advice.\n"
                "- Local AI works when the boring proof loop survives messy questions.\n"
                "- Save this before comparing RAG, Ollama, vLLM, llama.cpp, MLX, or Open WebUI."
            ),
            "Repurposing Map": (
                "- Day 1 becomes the LinkedIn opener.\n"
                "- Day 2 becomes an Instagram carousel point.\n"
                "- Day 3 becomes a newsletter checklist.\n"
                "- Day 4 becomes a support FAQ seed.\n"
                "- Day 5 becomes a podcast CTA."
            ),
            "Approval Gates": "- No upload, publish, schedule, boost, or platform connector auth; no customer disclosure or unsupported current claim.",
            "Open Questions": "- Which script can be recorded today?\n- Which claim needs a fresher source before recording?",
            "Follow-ups": "- Pick one script for human polish.\n- Validate after edits.\n- Keep raw customer screens out of the recording.",
        },
        "repurposing-plan": {
            "Summary": f"Cross-channel repurposing plan for `{brief}`. This maps one source-backed idea into reusable draft assets without publishing or uploading anything.",
            "Source Notes": _source_notes(sources),
            "Source Assets": (
                "- Lead LinkedIn authority draft from the social pack.\n"
                "- Daily short-video scripts and Toilet Talk cutdown prompts.\n"
                "- Podcast talking points and show-note bullets.\n"
                "- Newsletter main story and CTA.\n"
                "- Customer-insight/support FAQ seed."
            ),
            "Channel Adaptations": (
                "- LinkedIn: keep the full argument, tradeoff, source caveat, and consultative CTA.\n"
                "- TikTok/Shorts/Reels: keep one hook, one lesson, one visual proof cue, and one question.\n"
                "- Podcast / Toilet Talk: expand the story, uncertainty, and implementation tradeoff.\n"
                "- Newsletter: preserve sources, decisions, and next-step synthesis.\n"
                "- Support/FAQ: keep only redacted, customer-safe repeated-question language."
            ),
            "Asset Matrix": (
                "| Source | Reuse Asset | Target Channel | Needed Edit | Live Gate |\n"
                "|---|---|---|---|---|\n"
                "| LinkedIn draft | 5-slide carousel outline | Instagram / LinkedIn | shorten and add source caveat | hold_live_actions |\n"
                "| Short script | 30s Toilet Talk cutdown | TikTok / Shorts / Reels | record and remove unsupported claims | hold_live_actions |\n"
                "| Podcast segment | Quote card and show-note paragraph | LinkedIn / Newsletter | select safe quote | hold_live_actions |\n"
                "| Newsletter story | SEO outline and FAQ seed | Website / Support | verify source and remove customer detail | hold_live_actions |\n"
                "| Customer insight | Objection post | LinkedIn / Email draft | anonymize and add approval note | hold_live_actions |"
            ),
            "Reuse Schedule": (
                "- Day 1: publish-ready candidate is selected for human review only.\n"
                "- Day 2: convert the selected idea into one short script and one carousel outline.\n"
                "- Day 3: record Toilet Talk draft and extract quote-card candidates.\n"
                "- Day 4: fold the strongest proof loop into newsletter and support FAQ drafts.\n"
                "- Day 5: feed read-only performance notes into the next iteration."
            ),
            "Approval Gates": "- No publish, schedule, export, connector auth, or asset upload. Human review required before platform-native formatting, customer send, CMS update, or paid distribution.",
            "Open Questions": "- Which source asset becomes the lead asset?\n- Which channel needs the strictest claim trimming?",
            "Follow-ups": "- Select one lead asset for the approval pack.\n- Feed any redacted performance signal into the next iteration artifact.\n- Re-run the Workbench validator after edits.",
        },
        "distribution-plan": {
            "Summary": f"Distribution draft for `{brief}`. No scheduling or publishing is performed.",
            "Channels": "- LinkedIn: authority and conversation.\n- Instagram: simplified visual explanation.\n- TikTok/Shorts: sharp technical hooks.\n- Podcast: deeper context.\n- Newsletter: weekly synthesis.",
            "Adaptation Rules": "- LinkedIn gets reasoning and tradeoffs.\n- Shorts get one hook and one concrete lesson.\n- Podcast gets story, context, and example.\n- Newsletter gets source links and decisions.",
            "Cadence": "- 1 main post, 2 short clips, 1 podcast segment, 1 recap email draft per sprint.",
            "Draft Queue": "- Problem framing.\n- Tool tradeoff.\n- Implementation checklist.\n- Objection answer.\n- Recap CTA.",
            "Measurement": "- Check replies, saves, watch completion, inbound questions, booked calls. Read-only until approved.",
            "Approval Gates": "- Human approval before schedule, publish, export, connector auth, ad spend, CRM update, or customer send.",
            "Open Questions": "- Which platform gets the first approved version?\n- Are there brand phrases to avoid?",
            "Follow-ups": "- Convert approved drafts into platform-specific final copy.\n- Add calendar dates only after approval.",
        },
        "podcast-production-pack": {
            "Summary": f"Podcast / Toilet Talk production pack for `{brief}`. Draft only; no upload or publication.",
            "Episode Angle": f"Turn `{brief}` into a short operator story: what changed, what is risky, and what the solo IT operator would do next.",
            "Talking Points": "- The current signal.\n- Why it matters to SMB operators.\n- One implementation lesson.\n- One failure mode.\n- One safe next step.",
            "Segment Plan": "- 10s hook.\n- 45s context.\n- 60s practical tradeoff.\n- 30s customer-safe example.\n- 15s CTA.",
            "Clip Ideas": "- `Stop choosing tools before the workflow.`\n- `A RAG demo without citations is not ready.`\n- `Local AI still needs approval gates.`",
            "Show Notes": f"{_source_notes(sources)}\n\n- Link this episode back to the campaign sprint and source-backed research notes.",
            "Social Cutdowns": "- LinkedIn teaser.\n- Shorts hook.\n- Newsletter recap paragraph.\n- Instagram story question.",
            "Open Questions": "- Which example can be shared without customer identification?\n- Which claim needs a source before recording?",
            "Follow-ups": "- Record only after source review.\n- Keep upload/publish blocked until explicit approval.",
        },
        "newsletter-issue": {
            "Summary": f"Newsletter issue draft for `{brief}` with source discipline and reuse hooks.",
            "Subject Lines": "- The proof loop before the AI post\n- Local AI without tool panic\n- What a solo operator should verify first",
            "Opening": f"This issue turns `{brief}` into a practical operator note instead of a hype recap.",
            "Main Story": "- Start with the operator pain.\n- Separate observed signal from interpretation.\n- Name the architecture/content tradeoff.\n- Close with one low-risk next step.",
            "Links / Sources": _source_notes(sources),
            "CTA": "- Reply with the repeated customer or local-AI question that should become the next Workbench artifact.",
            "Reuse Ideas": "- One LinkedIn post.\n- One podcast segment.\n- One short-video hook.\n- One support/FAQ seed.",
            "Open Questions": "- Which source deserves top placement?\n- Should the CTA point to an architecture review or checklist?",
            "Follow-ups": "- Human approval required before send, export, or ESP connector auth.",
        },
        "analytics-report": {
            "Summary": f"Measurement plan for `{brief}` with read-only assumptions.",
            "Inputs": "- Draft artifacts in this sprint.\n- Manual platform observations.\n- Redacted inbound questions.\n- Source-backed technical claims.",
            "Channel Performance": "- LinkedIn: saves, comments, qualified DMs.\n- Shorts: hook retention, comments, profile clicks.\n- Podcast/newsletter: replies and follow-up questions.",
            "Content Performance": "- Compare problem framing vs tool comparison vs implementation checklist.",
            "Audience Signals": "- Repeated questions about cost, data residency, quality evaluation, and maintenance indicate buying intent.",
            "Hypotheses": "- Practical architecture posts will outperform generic AI news.\n- Objection-led posts will generate more qualified replies than launch-style posts.",
            "Decisions": "- Do not optimize for vanity reach alone.\n- Promote only posts that create useful operator conversations.",
            "Next Experiments": "- Test one RAG-evaluation hook against one local-model-serving hook.\n- Test consultative CTA vs checklist CTA.",
            "Open Questions": "- Which metric matters most this week: replies, calls, or retention?\n- Is any analytics connector approved for read-only use?",
            "Follow-ups": "- Add actual metrics after publication approval.\n- Create next sprint from top inbound questions.",
        },
        "experiment-plan": {
            "Summary": f"Draft experiment plan for `{brief}`. No live experiment, ad launch, or audience mutation is performed.",
            "Hypothesis": "- Source-backed practical architecture content will generate more qualified replies than generic AI trend content.",
            "Audience": "- SMB operators and technical decision makers evaluating local AI, RAG, and customer-safe automation.",
            "Variant A": "- Problem-first LinkedIn draft with consultative CTA and no tool list in the opening.",
            "Variant B": "- Checklist-first LinkedIn draft with a local-AI/RAG implementation proof loop.",
            "Measurement": "- Read-only: saves, replies, qualified questions, profile visits, and booked architecture reviews.",
            "Stop / Continue Criteria": "- Continue if replies include concrete implementation questions.\n- Stop if engagement is vague, unsupported claims are challenged, or no approval path exists.",
            "Risks": "- No A/B launch without platform approval.\n- No customer-data export.\n- No ad budget or audience upload.",
            "Open Questions": "- Which channel can be measured read-only first?\n- What minimum signal justifies the next sprint?",
            "Follow-ups": "- Attach results manually after approved publication.\n- Feed findings into the next iteration artifact.",
        },
        "customer-insight-brief": {
            "Summary": f"Customer and market signal brief for `{brief}`. All customer context must stay redacted.",
            "Signal": "- Repeated questions, objections, or implementation fears can become content, support drafts, and offer refinements.",
            "Customer Context": "- Generalized SMB/operator context only.\n- No raw tickets, private names, emails, credentials, or customer exports.",
            "Repeated Questions": "- What should run locally?\n- How do we evaluate answer quality?\n- What is safe to automate?\n- What must remain human-approved?",
            "Product / Offer Implications": "- Package a small architecture review.\n- Add a RAG evaluation checklist.\n- Offer a maintenance and monitoring path after implementation.",
            "Content Opportunities": "- Objection-led LinkedIn post.\n- Toilet Talk answer segment.\n- Newsletter FAQ.\n- Support draft seed.",
            "Support Follow-ups": "- Convert one repeated question into a customer-safe support draft before any real reply.",
            "Open Questions": "- Which insight is backed by a real redacted source?\n- Which claims should stay internal?",
            "Follow-ups": "- Add redacted evidence.\n- Route safe insight into daily brief and next sprint.",
        },
        "seo-content-brief": {
            "Summary": f"SEO content brief for `{brief}` focused on practical local-AI implementation intent.",
            "Search Intent": "- Operators want implementation tradeoffs, not broad AI definitions.",
            "Primary Keyword": _slugify(brief).replace("-", " "),
            "Related Queries": "- local AI consulting\n- RAG implementation checklist\n- Ollama vs vLLM\n- local LLM for SMB\n- AI knowledge base setup",
            "SERP Notes": _source_notes(sources),
            "Outline": "- Problem.\n- Current signal.\n- Architecture choices.\n- Evaluation checklist.\n- Common mistakes.\n- Draft CTA.",
            "Internal Links": "- Research brief.\n- Campaign sprint pack.\n- Support FAQ draft.\n- Workbench KB entry.",
            "Risk Notes": "- Verify current tool claims before publication.\n- Do not imply live customer results without approval.",
            "Open Questions": "- Which primary keyword maps to buying intent?\n- Which source is authoritative enough for current claims?",
            "Follow-ups": "- Expand outline only after source review.\n- Keep CMS publication blocked.",
        },
        "ads-campaign-plan": {
            "Summary": f"Draft-only ads plan for `{brief}`. No launch, spend, pixel, audience export, or budget mutation.",
            "Objective": "- Test demand for an architecture review or implementation sprint after human approval.",
            "Audience": "- SMB operators and IT leads with local-AI, RAG, support, or knowledge-base pain.",
            "Offer": "- Local-AI/RAG architecture review.\n- Implementation sprint discovery.\n- Evaluation checklist lead magnet.",
            "Channel": "- Search/social concept only; no account connection.",
            "Ad Groups": "- Local AI consulting.\n- RAG implementation.\n- AI knowledge base.\n- Customer-support automation.",
            "Copy Variants": "- Practical local AI without cloud lock-in.\n- Make RAG useful before scaling it.\n- Turn repeated support questions into safe AI workflows.",
            "Landing Page Notes": "- Lead with pain, proof, process, approval boundaries, and a low-friction CTA.",
            "Budget Assumptions": "- No budget is set. Human approval required before spend, launch, or connector auth.",
            "Approval Gates": "- Block launch, spend, audience upload/export, connector auth, pixel changes, and live campaign edits.",
            "Open Questions": "- Which keyword group is safest to test first?\n- Which landing page exists or needs a draft?",
            "Follow-ups": "- Review copy for policy risk.\n- Run only after explicit approval and credential preflight.",
        },
        "email-lifecycle-plan": {
            "Summary": f"Email lifecycle draft for `{brief}`. No sending, exporting, or ESP connector mutation.",
            "Segment": "- Leads or subscribers who explicitly opted into local-AI/RAG/operator content.",
            "Trigger": "- Manual approval or approved lead-source signal only.",
            "Sequence": "- Welcome/context.\n- Problem framing.\n- Checklist/proof.\n- Soft architecture-review CTA.",
            "Subject Lines": "- Your local-AI proof loop\n- Before you automate support\n- A safer RAG checklist",
            "Body Drafts": f"- Email 1: summarize `{brief}` and ask for one repeated question.\n- Email 2: share a checklist.\n- Email 3: invite a small review.",
            "Deliverability Notes": "- Validate consent, suppression, SPF, DKIM, DMARC, and sender reputation outside this helper.",
            "Consent / Compliance Notes": "- Human approval and lawful consent required before any live send or export.",
            "Open Questions": "- Is there an approved audience and lawful basis?\n- Which ESP, if any, has a read-only preflight?",
            "Follow-ups": "- Keep send/export blocked.\n- Create a source-backed newsletter issue before lifecycle activation.",
        },
        "community-pr-plan": {
            "Summary": f"Community and PR plan for `{brief}` as helpful participation, not live outreach.",
            "Narrative": "- Practical operator lesson: source-backed, implementation-aware, and honest about limits.",
            "Channels / Communities": "- LinkedIn comments.\n- Founder/AI communities.\n- Partner conversations.\n- Podcast clips.\n- Newsletter replies.",
            "Stakeholders": "- Operator.\n- Customers.\n- Technical peers.\n- Community moderators.\n- Potential partners.",
            "Talking Points": "- What changed.\n- What to verify.\n- What to avoid.\n- What a safe first step looks like.",
            "Replies / Comment Drafts": "- Short helpful answer.\n- One clarifying question.\n- Offer checklist or architecture review without hard sell.",
            "Risk Notes": "- No journalist send, public posting, community spam, or customer disclosure without approval.",
            "Open Questions": "- Which community is acceptable for draft review?\n- Which claims require source links?",
            "Follow-ups": "- Prepare reply drafts only.\n- Human approval before any public/community action.",
        },
        "revops-workflow-draft": {
            "Summary": f"RevOps workflow draft for `{brief}`. No CRM activation, sync, import, export, or connector auth.",
            "Source System": "- Draft-only; CRM/ESP/ad/account connectors remain unauthenticated.",
            "Trigger": "- Manual operator approval or approved inbound signal.",
            "Data Fields": "- Topic.\n- Source URL.\n- Lead question.\n- Consent status.\n- Artifact path.\n- Next action.",
            "Workflow Draft": "- Capture source-backed signal.\n- Create Workbench artifact.\n- Draft content/support response.\n- Human review.\n- Approved follow-up only after explicit live gate.",
            "Failure Modes": "- Missing consent.\n- Duplicate or wrong contact.\n- Unsupported claim.\n- Secret/customer-data leakage.\n- Accidental live CRM mutation.",
            "Approval Gates": "- Block CRM updates, imports, exports, workflow activation, connector auth, and customer sends.",
            "Open Questions": "- Which CRM fields are approved for future read-only analysis?\n- What is the rollback path for a live workflow?",
            "Follow-ups": "- Build a target-environment preflight before any real connector work.\n- Keep this artifact as draft-only ops design.",
        },
        "marketing-handoff-log": {
            "Summary": f"Agentic handoff log for `{brief}`. This records the role-by-role run state, not a live publication.",
            "Run State": _handoff_run_state_table(manifest),
            "Phase Handoffs": (
                "- Strategy hands positioning, offer, and channel thesis to audience and campaign.\n"
                "- Audience hands pains, objections, triggers, and language to copywriter and planner.\n"
                "- Campaign hands day-by-day asset needs to editorial calendar, copywriter, distribution, and analytics.\n"
                "- Brand voice hands channel tone and forbidden phrases to every draft-producing role.\n"
                "- Content hands draft variants to repurposing, distribution, podcast, newsletter, SEO, ads, email, and community/PR.\n"
                "- Short-video scripts hand daily recording prompts, captions, and cutdowns to repurposing, distribution, and podcast.\n"
                "- Repurposing maps lead assets into channel variants, asset needs, reuse timing, and approval gates.\n"
                "- Customer insights hand repeated objections to support, content, offer, and RevOps drafts.\n"
                "- Distribution hands channel cadence and queue assumptions to analytics.\n"
                "- Analytics hands measurement hypotheses to experiment planning, ads, email, and next-sprint planning.\n"
                "- RevOps records only draft workflow fields and approval gates.\n"
                "- Reviewer hands revision queue and approval verdict back to marketing-team."
            ),
            "Role Inputs": f"- Operator brief: {brief}\n- Source notes:\n{_source_notes(sources)}\n- Artifact manifest:\n{manifest_text}",
            "Role Outputs": manifest_text,
            "Open Loops": "- Add real source links before technical claims.\n- Add redacted customer proof if available.\n- Select one draft for human approval.",
            "Approval Gates": "- Human approval required before publish, schedule, export, connector auth, customer send, CRM update, ads spend, install, or model-service exposure.",
            "Decisions": "- Current run state is `draft_ready`; no live approval is granted.\n- Review output controls revision priority before any external action.",
            "Open Questions": "- Which role should revise first?\n- Which channel is the first approval candidate?",
            "Follow-ups": "- Resolve reviewer revision queue.\n- Re-run validator after edits.\n- Create a next sprint from accepted learnings.",
        },
        "marketing-team-review": {
            "Summary": f"Critical team review for `{brief}`. Verdict defaults to revise-before-live.",
            "Strategy Review": "- PASS_DRAFT: positioning is specific, offer is clear, and risks are named.\n- REVISE: add sources if claims are broad or source-free.",
            "Audience Review": "- PASS_DRAFT: pains, objections, and buying triggers are explicit.\n- REVISE: sharpen language if the audience could describe almost any AI buyer.",
            "Campaign Review": "- PASS_DRAFT: goal, seven-day sequence, assets, measurement, and approval gates are present.\n- REVISE: simplify if the campaign cannot be executed by a solo operator.",
            "Content Review": "- PASS_DRAFT: brand voice, social, short-video scripts, repurposing plan, podcast, newsletter, SEO, email, ads, and community variants are present.\n- REVISE: replace hooks that are generic, unsupported, off-voice, or not reusable across channels.",
            "Distribution Review": "- PASS_DRAFT: editorial calendar, repurposing matrix, cadence, channel adaptation, community/PR boundaries, and no-scheduling policy are clear.\n- REVISE: remove wording that implies live scheduling, asset upload, or outreach happened.",
            "Measurement Review": "- PASS_DRAFT: analytics and experiment criteria are read-only and tied to operator outcomes across content, ads, email, and RevOps.\n- REVISE: reduce vanity metrics or any assumption that connectors are live.",
            "Safety Review": "- HOLD: publish, send, schedule, export, auth, connector, CRM, CMS, analytics mutation, ads, install, expose, and budget actions until explicit approval.",
            "Revision Queue": "- Add current source links.\n- Replace assumptions with customer-safe evidence where possible.\n- Pick one lead asset and polish it manually before publishing.\n- Decide which downstream path is next: podcast, newsletter, SEO, ads, email, community, or RevOps.",
            "Approval Verdict": "REVISE_BEFORE_LIVE: local draft package can be reviewed by the operator, but no external action is approved.",
            "Open Questions": "- Which source claims need verification first?\n- Which draft should be promoted into an approval request?",
            "Follow-ups": "- Apply revision queue.\n- Run validator.\n- Ask for explicit approval before any live connector or publication step.",
        },
        "campaign-sprint-pack": {
            "Summary": (
                f"Draft package for: {brief}\n\n"
                "Covers strategy, audience, campaign, editorial calendar, brand voice, social content, "
                "short-video scripts, repurposing plan, distribution, podcast, newsletter, analytics, experiment planning, customer insights, SEO, ads, email lifecycle, "
                "community/PR, RevOps, handoff, and review. "
                "All outputs are local drafts."
            ),
            "Strategy": f"Position the sprint around a practical operator thesis and use the strategy artifact for details.\n\n{manifest_text}",
            "Audience": f"Use the audience artifact to capture pains, objections, buying triggers, and language patterns.\n\n{manifest_text}",
            "Campaign Plan": f"Run the campaign as a seven-day draft sprint with editorial calendar slots and approval gates before any live action.\n\n{manifest_text}",
            "Content Package": f"Use the brand voice, social, short-video, repurposing, podcast, newsletter, SEO, ads, email, and community artifacts for channel-specific drafts and reuse paths.\n\n{manifest_text}",
            "Distribution Plan": f"Use the editorial calendar, repurposing, distribution, community/PR, email, ads, and RevOps artifacts for cadence, adaptation rules, asset reuse, and queue planning. No scheduling or connector activation.\n\n{manifest_text}",
            "Measurement Plan": f"Use the analytics, experiment, customer-insights, ads, email, and RevOps artifacts for KPIs, hypotheses, consent/privacy notes, and read-only checks.\n\n{manifest_text}",
            "Risk / Approval Notes": (
                "Human approval hold. Live publish, send, schedule, export, auth, install, expose, CRM activation, "
                "CMS changes, analytics/CMP changes, ads launch, and budget mutation are blocked."
            ),
            "Artifact Manifest": manifest_text,
            "Open Questions": "- Which source links, customer constraints, or examples should be added?\n- Which channel gets priority for the first publish-ready draft?",
            "Follow-ups": "- Review the handoff log and team review before editing drafts.\n- Resolve the revision queue.\n- Re-run the Workbench validator before treating the run as accepted.",
        },
    }
    shared: dict[str, str] = {
        "Operating Principles": "Draft locally, cite sources, label assumptions, and hold live actions for human approval.",
        "Team Roles": "\n".join(f"- `{spec.role}` -> `{spec.artifact_type}`" for spec in SUPPORTING_ARTIFACTS),
        "Workflow Phases": (
            "Strategy -> audience -> campaign -> editorial calendar -> brand voice -> content -> short-video scripts -> repurposing -> distribution -> "
            "podcast -> newsletter -> analytics -> experiment -> customer insights -> SEO -> ads -> email -> "
            "community/PR -> RevOps -> handoff -> review -> validation."
        ),
        "Artifact Contract": "Every listed Markdown artifact remains draft-only until reviewed and approved.",
        "Source Discipline": "Use safe links, summaries, and redacted notes only. Do not store secrets or raw customer exports.",
        "Approval Gates": "Human approval hold for public, customer, connector, export, auth, install, expose, and budget actions.",
        "Escalation Rules": "Ask one clarification when required input is missing; otherwise proceed with explicit assumptions.",
    }
    return by_type.get(artifact_type, {}).get(section) or shared.get(section) or generic


def _artifact_markdown(
    spec: ArtifactSpec,
    *,
    date: str,
    brief: str,
    relative_path: str,
    sources: list[str],
    tags: list[str],
    customer_slug: str,
    manifest: list[str],
) -> str:
    sections = validator.ARTIFACT_TYPES[spec.artifact_type]["sections"]
    body = "\n\n".join(
        f"## {section}\n\n{_section_text(section, brief=brief, role=spec.role, artifact_type=spec.artifact_type, manifest=manifest, sources=sources)}"
        for section in sections
    )
    return (
        _frontmatter(spec.artifact_type, date=date, sources=sources, tags=tags, customer_slug=customer_slug)
        + f"# {spec.title}\n\n"
        + body
        + "\n\n## Agentic Provenance\n\n"
        + f"- run_id: `{date}-{tags[-1]}`\n"
        + f"- role_id: `{spec.role}`\n"
        + f"- artifact_type: `{spec.artifact_type}`\n"
        + f"- output_artifact: `{relative_path}`\n"
        + "- generation_mode: deterministic_builder\n"
        + "- live_codex_worker: false\n"
        + f"- source_ref_count: {len(_source_urls(sources))}\n"
        + "- human_live_approval: required_before_live\n"
    )


def _safe_inputs(brief: str, sources: list[str]) -> list[str]:
    errors: list[str] = []
    if not brief.strip():
        errors.append("brief is required")
    if len(brief) > MAX_BRIEF_CHARS:
        errors.append(f"brief exceeds {MAX_BRIEF_CHARS} characters")
    for label, value in [("brief", brief), *[(f"source[{idx}]", source) for idx, source in enumerate(sources)]]:
        if validator.SECRET_VALUE_RE.search(value):
            errors.append(f"{label} contains token-like or private-key-like content")
        if validator.PROTECTED_PATH_RE.search(value):
            errors.append(f"{label} references a protected auth/raw-data path")
    return errors


def _preflight_write_blockers(preflight: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    for check in preflight.get("checks") or []:
        if not isinstance(check, dict):
            continue
        if str(check.get("status") or "").upper() != "REVISE":
            continue
        name = str(check.get("name") or "")
        if name == "workbench.artifacts":
            continue
        blockers.append(f"{name}: {check.get('message') or 'preflight failed'}")
    return blockers


def build_marketing_team_run(
    *,
    workbench: Path,
    brief: str,
    slug: str = "",
    date: str = DEFAULT_DATE,
    sources: list[str] | None = None,
    customer_slug: str = "",
    overwrite: bool = False,
    require_sources: bool = False,
) -> dict[str, Any]:
    clean_brief = re.sub(r"\s+", " ", brief.strip())
    clean_sources = [source.strip() for source in sources or [] if source.strip()]
    errors = _safe_inputs(clean_brief, clean_sources)
    source_urls = _source_urls(clean_sources)
    source_sensitive = bool(SOURCE_SENSITIVE_CAMPAIGN_RE.search(clean_brief))
    if (require_sources or source_sensitive) and not source_urls:
        errors.append("source-sensitive campaign sprints require at least one URL source")
    if errors:
        return {
            "status": "REVISE",
            "errors": errors,
            "artifacts": [],
            "source_required": bool(require_sources or source_sensitive),
            "external_source_count": len(source_urls),
            "secret_policy": _secret_policy(),
        }
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        return {"status": "REVISE", "errors": ["date must be YYYY-MM-DD"], "artifacts": [], "secret_policy": _secret_policy()}
    preflight = validator.validate_workbench(workbench, require_artifacts=False).as_dict()
    preflight_blockers = _preflight_write_blockers(preflight)
    if preflight_blockers:
        return {
            "status": "REVISE",
            "errors": ["workbench preflight failed", *preflight_blockers],
            "artifacts": [],
            "validator": preflight,
            "secret_policy": _secret_policy(),
        }

    run_slug = _slugify(slug or clean_brief)
    tags = ["marketing-team", "campaign-sprint", run_slug]
    artifact_specs = (*SUPPORTING_ARTIFACTS, TEAM_RUN_SPEC)
    relative_paths = [
        spec.relative_path.format(date=date, slug=run_slug)
        for spec in artifact_specs
    ]
    existing = [rel for rel in relative_paths if (workbench / rel).exists()]
    if existing and not overwrite:
        return {
            "status": "REVISE",
            "errors": ["artifact already exists: " + ", ".join(existing)],
            "artifacts": [],
            "source_required": bool(require_sources or source_sensitive),
            "external_source_count": len(source_urls),
            "secret_policy": _secret_policy(),
        }

    written: list[dict[str, str]] = []
    manifest = relative_paths[:-1]
    for spec, rel in zip(artifact_specs, relative_paths):
        path = workbench / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            _artifact_markdown(
                spec,
                date=date,
                brief=clean_brief,
                relative_path=rel,
                sources=clean_sources,
                tags=tags,
                customer_slug=customer_slug,
                manifest=manifest,
            ),
            encoding="utf-8",
        )
        written.append({"role": spec.role, "type": spec.artifact_type, "relative_path": rel, "path": str(path)})

    report = validator.validate_workbench(workbench, require_artifacts=True).as_dict()
    status = "PASS" if report.get("status") == "PASS" else "REVISE"
    return {
        "status": status,
        "workbench": str(workbench),
        "slug": run_slug,
        "date": date,
        "artifacts": written,
        "source_required": bool(require_sources or source_sensitive),
        "external_source_count": len(source_urls),
        "validator": report,
        "secret_policy": _secret_policy(),
    }


def _secret_policy() -> dict[str, bool]:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "raw_customer_files_read": False,
        "token_printed": False,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbench", default=str(DEFAULT_WORKBENCH))
    parser.add_argument("--brief", required=True)
    parser.add_argument("--slug", default="")
    parser.add_argument("--date", default=DEFAULT_DATE)
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--customer-slug", default="")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--require-sources", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_marketing_team_run(
        workbench=Path(args.workbench).expanduser(),
        brief=str(args.brief),
        slug=str(args.slug),
        date=str(args.date),
        sources=list(args.source or []),
        customer_slug=str(args.customer_slug or ""),
        overwrite=bool(args.overwrite),
        require_sources=bool(args.require_sources),
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for artifact in payload.get("artifacts", []):
            print(artifact["relative_path"])
    return 0 if payload.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
