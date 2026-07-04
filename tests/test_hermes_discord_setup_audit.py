from pathlib import Path

from scripts import hermes_discord_setup_audit as audit


def _result(status: str, *, returncode: int = 0, secret_policy: dict | None = None) -> audit.GateResult:
    payload = {"status": status, "next_actions": []}
    if secret_policy is not None:
        payload["secret_policy"] = secret_policy
    return audit.GateResult(
        returncode=returncode,
        status=status,
        payload=payload,
        duration_seconds=0.01,
    )


def _clean_policy() -> dict:
    return {
        "auth_files_read": False,
        "env_files_read": False,
        "token_printed": False,
    }


def test_default_plan_runs_goal_acceptance_and_overlay() -> None:
    args = audit.parse_args(["--dry-run", "--json"])

    report = audit.evaluate(args)

    gate_names = [gate["name"] for gate in report.data["planned_gates"]]
    assert gate_names == [
        "goal.audit",
        "live.preflight.noauth.1519265058272575649",
        "codex.auth_canary",
        "acceptance",
        "router.eval",
        "overlay.check",
    ]
    goal_command = report.data["planned_gates"][0]["command"]
    assert "--live-preflight" not in goal_command
    live_command = report.data["planned_gates"][1]["command"]
    assert "--skip-codex-auth-probe" in live_command
    assert "1519265058272575649" in live_command
    assert any("discord_codex_acceptance.py" in part for part in report.data["planned_gates"][3]["command"])
    assert any("codex_orchestrator_eval.py" in part for part in report.data["planned_gates"][4]["command"])
    assert report.data["planned_gates"][4]["kind"] == "router_eval"
    assert report.status == "PASS"


def test_repeated_channel_ids_are_deduped_in_goal_gate() -> None:
    args = audit.parse_args(
        [
            "--dry-run",
            "--channel-id",
            "1519265058272575649",
            "--channel-id",
            "1519265058272575649",
            "--channel-id",
            "1516381329984327763",
            "--auth-mode",
            "goal-live",
        ]
    )

    report = audit.evaluate(args)

    goal_command = report.data["planned_gates"][0]["command"]
    assert report.data["channel_ids"] == ["1519265058272575649", "1516381329984327763"]
    assert goal_command.count("--channel-id") == 2


def test_malformed_channel_revises_before_running_gates() -> None:
    calls: list[str] = []
    args = audit.parse_args(["--channel-id", "not-a-channel"])

    report = audit.evaluate(args, runner=lambda gate: calls.append(gate.name) or _result("PASS"))

    assert report.status == "REVISE"
    assert calls == []


def test_status_aggregation_keeps_blocked_when_gate_blocks() -> None:
    args = audit.parse_args(["--skip-router-eval", "--auth-mode", "goal-live"])

    def runner(gate: audit.GateSpec) -> audit.GateResult:
        if gate.name == "goal.audit":
            return _result("BLOCKED", returncode=2, secret_policy=_clean_policy())
        if gate.require_no_secret_policy:
            return _result("PASS", secret_policy=_clean_policy())
        return _result("PASS")

    report = audit.evaluate(args, runner=runner)

    assert report.status == "BLOCKED"
    assert any(check.name == "goal.audit" and check.status == "BLOCKED" for check in report.checks)


def test_revise_precedes_blocked_in_status_aggregation() -> None:
    args = audit.parse_args(["--skip-router-eval", "--auth-mode", "goal-live"])

    def runner(gate: audit.GateSpec) -> audit.GateResult:
        if gate.name == "acceptance":
            return _result("REVISE", returncode=1)
        if gate.require_no_secret_policy:
            return _result("PASS", secret_policy=_clean_policy())
        return _result("PASS")

    report = audit.evaluate(args, runner=runner)

    assert report.status == "REVISE"
    assert any(check.name == "acceptance" and check.status == "REVISE" for check in report.checks)


def test_required_no_secret_policy_is_fail_closed() -> None:
    args = audit.parse_args(["--skip-acceptance", "--skip-overlay-check", "--skip-router-eval", "--auth-mode", "goal-live"])

    def runner(gate: audit.GateSpec) -> audit.GateResult:
        return _result(
            "PASS",
            secret_policy={
                "auth_files_read": False,
                "env_files_read": True,
                "token_printed": False,
            },
        )

    report = audit.evaluate(args, runner=runner)

    assert report.status == "REVISE"
    assert any(check.name == "goal.audit.secret_policy" for check in report.checks)
    assert "env_files_read=true" in report.checks[-1].message


def test_router_eval_violations_require_exact_metrics() -> None:
    assert audit._router_eval_violations(
        {
            "total": 25,
            "pass": True,
            "accuracy": 1.0,
            "json_valid_rate": 1.0,
            "false_local": 0,
            "false_delegate": 0,
        },
        expected_total=25,
    ) == []
    violations = audit._router_eval_violations(
        {
            "total": 2744,
            "pass": False,
            "accuracy": 0.99,
            "json_valid_rate": 0.98,
            "false_local": 1,
            "false_delegate": 2,
        },
        expected_total=25,
    )
    assert "total=2744 expected=25" in violations
    assert "pass=false" in violations
    assert "false_local=1" in violations
    assert "false_delegate=2" in violations


def test_gate_result_records_router_eval_evidence() -> None:
    report = audit.Report()
    gate = audit.GateSpec(
        name="router.eval",
        command=["router-eval"],
        timeout=10,
        require_no_secret_policy=True,
    )
    result = audit.GateResult(
        returncode=0,
        status="PASS",
        payload={
            "status": "PASS",
            "summary": {
                "total": 25,
                "accuracy": 1.0,
                "json_valid_rate": 1.0,
                "false_local": 0,
                "false_delegate": 0,
            },
            "fixture": {"count": 25},
            "violations": [],
            "secret_policy": _clean_policy(),
        },
        duration_seconds=1.0,
    )

    audit._record_gate_result(report, gate, result)

    assert report.status == "PASS"
    assert report.data["gates"]["router.eval"]["summary"]["total"] == 25
    assert report.data["gates"]["router.eval"]["violations"] == []


def test_worker_scenario_plan_uses_unmapped_channel_and_restart_command() -> None:
    args = audit.parse_args(
        [
            "--dry-run",
            "--skip-acceptance",
            "--skip-overlay-check",
            "--auth-mode",
            "skip",
            "--allow-dirty-baseline",
            "--worker-scenario",
            "workdir_followup_restart",
            "--restart-command",
            "launchctl kickstart -k gui/501/ai.hermes.gateway",
        ]
    )

    report = audit.evaluate(args)

    worker_gate = next(gate for gate in report.data["planned_gates"] if gate["name"] == "worker.workdir_followup_restart")
    command = worker_gate["command"]
    assert worker_gate["name"] == "worker.workdir_followup_restart"
    assert command[command.index("--channel-id") + 1] == "1516383150660522156"
    assert "--workdir" in command
    assert "--restart-command" in command
    assert "--allow-dirty-baseline" in command


def test_all_worker_smokes_are_planned_once_in_documented_order() -> None:
    args = audit.parse_args(["--dry-run", "--all-worker-smokes", "--auth-mode", "skip"])

    report = audit.evaluate(args)

    worker_names = [gate["name"] for gate in report.data["planned_gates"] if gate["name"].startswith("worker.")]
    assert worker_names == [f"worker.{scenario}" for scenario in audit.DEFAULT_ALL_WORKER_SCENARIOS]


def test_action_smoke_skips_internal_auth_probe_after_canary() -> None:
    args = audit.parse_args(["--dry-run", "--include-action-smoke"])

    report = audit.evaluate(args)

    action_gate = next(gate for gate in report.data["planned_gates"] if gate["name"] == "action.smoke")
    assert "--skip-codex-auth-probe" in action_gate["command"]


def test_action_smoke_runs_after_full_worker_matrix() -> None:
    args = audit.parse_args(["--dry-run", "--all-worker-smokes", "--include-action-smoke"])

    report = audit.evaluate(args)

    gate_names = [gate["name"] for gate in report.data["planned_gates"]]
    assert gate_names[-1] == "action.smoke"
    assert gate_names[-2] == f"worker.{audit.DEFAULT_ALL_WORKER_SCENARIOS[-1]}"


def test_worker_artifact_cleanup_removes_only_exact_smoke_marker(tmp_path: Path) -> None:
    workdir = tmp_path / "scratch"
    workdir.mkdir()
    marker = workdir / "hermes-codex-smoke-ABC.txt"
    marker.write_text("PAYLOAD_OK\n", encoding="utf-8")
    other = workdir / "hermes-codex-smoke-OTHER.txt"
    other.write_text("not the expected payload\n", encoding="utf-8")
    args = audit.parse_args(["--worker-scenario", "basic_code", "--workdir", str(workdir)])
    gate = audit.GateSpec(
        name="worker.basic_code",
        command=["worker", "--workdir", str(workdir)],
        timeout=10,
    )
    result = audit.GateResult(
        returncode=0,
        status="PASS",
        payload={
            "status": "PASS",
            "data": {
                "file_name": "hermes-codex-smoke-ABC.txt",
                "payload_marker": "PAYLOAD_OK",
                "worktree": {
                    "files": {
                        "hermes-codex-smoke-ABC.txt": {
                            "exact_in": [str(workdir)],
                            "exists_in": [str(workdir)],
                        }
                    }
                },
            },
        },
        duration_seconds=1.0,
    )

    cleaned = audit._cleanup_worker_artifacts(args, gate, result)

    assert cleaned == [str(marker)]
    assert not marker.exists()
    assert other.exists()


def test_keep_worker_artifacts_disables_cleanup(tmp_path: Path) -> None:
    workdir = tmp_path / "scratch"
    workdir.mkdir()
    marker = workdir / "hermes-codex-smoke-ABC.txt"
    marker.write_text("PAYLOAD_OK\n", encoding="utf-8")
    args = audit.parse_args(["--worker-scenario", "basic_code", "--workdir", str(workdir), "--keep-worker-artifacts"])
    gate = audit.GateSpec(
        name="worker.basic_code",
        command=["worker", "--workdir", str(workdir)],
        timeout=10,
    )
    result = audit.GateResult(
        returncode=0,
        status="PASS",
        payload={
            "status": "PASS",
            "data": {
                "file_name": "hermes-codex-smoke-ABC.txt",
                "payload_marker": "PAYLOAD_OK",
            },
        },
        duration_seconds=1.0,
    )

    assert audit._cleanup_worker_artifacts(args, gate, result) == []
    assert marker.exists()


def test_sidecar_readiness_without_env_file_blocks() -> None:
    args = audit.parse_args(["--include-sidecar-readiness", "--skip-router-eval"])

    def runner(gate: audit.GateSpec) -> audit.GateResult:
        if gate.require_no_secret_policy:
            return _result("PASS", secret_policy=_clean_policy())
        return audit._run_gate(gate)

    report = audit.evaluate(args, runner=runner)

    assert report.status == "BLOCKED"
    assert any(check.name == "sidecar.readiness" and check.status == "BLOCKED" for check in report.checks)
    assert report.next_actions
