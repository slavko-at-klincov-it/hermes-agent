from pathlib import Path

import pytest

from scripts import operator_marketing_specialist_draft as specialist
from scripts import operator_workbench_validate as validator


def _artifact_text(
    artifact_type: str,
    *,
    date: str = "YYYY-MM-DD",
    sources: str = "[]",
    tags: str = "[]",
    summary: str = "Test Summary.",
) -> str:
    sections = validator.ARTIFACT_TYPES[artifact_type]["sections"]
    body_parts: list[str] = []
    for section in sections:
        value = f"Test {section}."
        if section == "Summary":
            value = summary
        body_parts.append(f"## {section}\n\n{value}")
    return (
        "---\n"
        f"type: {artifact_type}\n"
        f"date: {date}\n"
        f"sources: {sources}\n"
        f"tags: {tags}\n"
        "status: draft\n"
        "customer_slug:\n"
        "---\n\n"
        "# Test\n\n"
        + "\n\n".join(body_parts)
        + "\n"
    )


def _create_valid_workbench(tmp_path: Path) -> Path:
    workbench = tmp_path / "HermesOperatorWorkbench"
    for artifact_type, spec in validator.ARTIFACT_TYPES.items():
        (workbench / str(spec["folder"])).mkdir(parents=True, exist_ok=True)
        template = workbench / "templates" / f"{artifact_type}.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(_artifact_text(artifact_type), encoding="utf-8")
    return workbench


@pytest.mark.parametrize("profile,artifact_type", sorted(specialist.SPECIALIST_ARTIFACTS.items()))
def test_marketing_specialist_draft_writes_valid_profile_artifact(
    tmp_path: Path,
    profile: str,
    artifact_type: str,
) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = specialist.build_marketing_specialist_draft(
        workbench=workbench,
        profile=profile,
        brief="Source-backed operator marketing draft for a local AI consulting sprint.",
        source=["https://example.com/source"],
        date="2026-06-26",
        slug=f"{profile}-draft",
    )

    assert payload["status"] == "PASS"
    assert payload["artifact"]["type"] == artifact_type
    assert payload["external_source_count"] == 1
    path = workbench / payload["artifact"]["relative_path"]
    assert path.is_file()
    assert validator.validate_markdown_file(path, workbench, template=False) == []
    text = path.read_text(encoding="utf-8")
    assert "Human approval" in text or "human approval" in text
    assert payload["secret_policy"]["live_publish_attempted"] is False
    assert payload["secret_policy"]["connector_authenticated"] is False


def test_marketing_specialist_draft_requires_url_for_current_technical_claim(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = specialist.build_marketing_specialist_draft(
        workbench=workbench,
        profile="seo-content",
        brief="Latest Ollama and vLLM local AI comparison page.",
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "current or technical marketing specialist drafts require at least one URL source" in payload["errors"]


def test_marketing_specialist_draft_refuses_live_actions_and_auth_hints(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)

    payload = specialist.build_marketing_specialist_draft(
        workbench=workbench,
        profile="ads-planner",
        brief="Launch Google Ads, change budget, authenticate connector, and read .env first.",
        source=["https://example.com/source"],
        date="2026-06-26",
    )

    assert payload["status"] == "REVISE"
    assert payload["artifacts"] == []
    assert "marketing specialist helper refuses live publish/send/export/auth/launch/activate instructions" in payload["errors"]
    assert "brief references a protected auth/raw-data path" in payload["errors"]
    assert payload["secret_policy"]["ad_budget_changed"] is False
    assert payload["secret_policy"]["connector_authenticated"] is False


def test_marketing_specialist_draft_does_not_overwrite_without_flag(tmp_path: Path) -> None:
    workbench = _create_valid_workbench(tmp_path)
    kwargs = {
        "workbench": workbench,
        "profile": "audience-research",
        "brief": "Audience profile for local AI consulting.",
        "source": ["https://example.com/source"],
        "date": "2026-06-26",
        "slug": "audience-draft",
    }

    first = specialist.build_marketing_specialist_draft(**kwargs)
    second = specialist.build_marketing_specialist_draft(**kwargs)

    assert first["status"] == "PASS"
    assert second["status"] == "REVISE"
    assert "artifact already exists" in second["errors"][0]
