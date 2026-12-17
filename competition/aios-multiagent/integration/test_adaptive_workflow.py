"""Regression coverage for the four adaptive execution paths and their gates."""
import json
import os
import tempfile
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from adaptive_workflow import DiagnosticRequest, model_observation, run
from agents import AGENT_SPECS, Agent, create_agent_team
from dashboard import create_app
from model_resources import PRIMARY, SECONDARY, resource_snapshot
from role_access import role_action_allowed, valid_service_unit


class AdaptiveWorkflowTests(TestCase):
    def execute(self, request=None, *, failed=False, ready=True, review_followup=(),
                model_failure=False, unhealthy_log=False, path_rows=(), peer_claims=None, failed_actions=(),
                model_gate=None, tool_gate=None):
        tool_calls, model_calls, agents = [], [], []
        fixture = {"ok": True, "provenance": {"kernel_sha256": "source"}}

        class TestAgent(Agent):
            def close(self):
                pass

            def call_tool_query(self, tool, params, kernel):
                action = params["action"]
                tool_calls.append((self.role, action, params.get("unit")))
                if tool_gate:
                    tool_gate(action)
                if action in failed_actions:
                    return json.dumps({"ok": False, "error_type": "AdapterError", "error": "timeout"})
                if action == "policy":
                    return json.dumps({**fixture, "data": {"platform": {"osName": "Linux"},
                        "integration_write_enabled": False, "tools": [
                            {"status": "online", "platformSupport": {"available": True}}] * 3}})
                if action == "disk":
                    business = [{"mountedOn": "/", "usePercent": "39%"}]
                elif action in ("log", "log_detail"):
                    business = {"diagnosisMode": "EVIDENCE_ONLY", "modelInvocationAllowed": False,
                                "linesAnalyzed": 1, "errorCount": int(unhealthy_log),
                                "sourceEvidence": {"sampleSha256": "log"}}
                elif action == "service_detail":
                    business = {"tool": "service-status", "success": True,
                                "output": f"{params['unit']}\nActive: {'failed' if failed else 'active'}",
                                **({"path_evidence_source": "unit_invocation_stderr", "path_evidence": list(path_rows)} if path_rows else {})}
                else:
                    business = {"tool": "systemd-failed", "success": True,
                                "output": "\u25cf demo.service loaded failed failed demo" if failed else ""}
                return json.dumps({**fixture, "data": {"success": True, "status": "SUCCESS",
                    "platformSupport": {"currentPlatform": "linux"}, "businessData": business}})

            def call_model_query(self, phase, refs, payload, kernel):
                model = payload["llms"][0]["name"]
                model_calls.append((self.role, phase, model))
                def invoke(_):
                    if model_gate:
                        model_gate(phase)
                    if model_failure and model == SECONDARY:
                        raise RuntimeError("secondary unavailable after reading telemetry")
                    return json.dumps({"summary": phase, "state": "sufficient", "evidence_refs": refs,
                                       "root_candidates": (peer_claims or {}).get(phase, []),
                                       "followup": list(review_followup) if model == SECONDARY else []})
                return self.call_model(phase, refs, invoke)

        def factory(namespace, process_isolated, roles):
            result = {role: TestAgent(f"adaptive_{role}", **AGENT_SPECS[role]) for role in roles}
            agents.extend(result)
            return result

        def get(url, timeout):
            response = Mock()
            response.json.return_value = (
                {"write_enabled": False, "code_sha256": "source", "role_acl_enabled": True,
                 "role_action_allowlist": {"generalist": []}, "llm_queue_workers": 4} if url.endswith("/status") else
                {"secondary_model": SECONDARY, "secondary_ready": ready,
                 "reason": "vram_budget" if not ready else "secondary_on_gpu"})
            return response

        with (patch("adaptive_workflow.create_agent_team", side_effect=factory),
              patch("adaptive_workflow.register_agent_team"), patch("adaptive_workflow.checked", side_effect=lambda x: x),
              patch("adaptive_workflow.requests.get", side_effect=get)):
            result = run("http://localhost:8007", DiagnosticRequest.parse(request or {}))
        return result, tool_calls, model_calls, agents

    def test_compact_prompt_keeps_path_evidence_and_policy_permissions(self):
        paths = [{"operation_path": "/broken/config", "errno": 20,
                  "components": [{"path": "/broken", "mode": "-rw-r--r--"}]},
                 {"operation_path": "/missing/config", "errno": 2,
                  "components": [{"path": "/missing", "missing": True}]}]
        observation = {"command": "systemctl show", "durationMs": 123,
                       "output": "Active: failed\n" + "a" * 4800,
                       "path_evidence": paths, "path_evidence_source": "unit_invocation_stderr"}
        result = json.loads(model_observation({"source_scope": "service_detail", "model_input": observation}))
        self.assertEqual(paths, result["path_evidence"])
        self.assertEqual("unit_invocation_stderr", result["path_evidence_source"])
        self.assertTrue(result["output"].startswith("Active: failed"))
        self.assertGreater(len(observation["output"]), len(result["output"]))
        self.assertNotIn("command", result)
        tools = [{"name": "SystemdTool", "status": "online",
                  "operationPermissions": {"status": "READ_ONLY", "restart": "WRITE_REQUESTED"},
                  "platformSupport": {"available": True, "currentPlatform": "linux",
                                      "capabilities": {"systemctl": True}}}]
        result = json.loads(model_observation({"source_scope": "policy", "model_input": {
            "platform": {"osName": "Linux"}, "integration_write_enabled": False, "tools": tools}}))
        self.assertFalse(result["integration_write_enabled"])
        self.assertEqual(tools[0]["operationPermissions"], result["tools"][0]["operationPermissions"])
        self.assertTrue(result["tools"][0]["platformSupport"]["available"])

    def test_failed_target_is_distinct_from_an_unresolved_cause(self):
        report, _, _, _ = self.execute({"target_unit": "demo.service"}, failed=True)
        self.assertEqual({"unit": "demo.service", "status": "failed", "evidence_ref": "E3"},
                         report["final"]["observed_target"])
        self.assertEqual("unresolved", report["final"]["cause_status"])
        self.assertTrue(report["final"]["needs_human_review"])
        self.assertIsNone(report["final"]["confirmed_root_cause"])

    def test_target_timeout_stops_before_inference_and_preserves_other_observations(self):
        report, tools, models, _ = self.execute(
            {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"]},
            failed=True, failed_actions=("service_detail",))
        self.assertEqual(4, len(tools))
        self.assertFalse(models)
        self.assertEqual({"E1", "E2", "E4"}, set(report["evidence"]))
        self.assertEqual("failed", report["status"])
        self.assertEqual("unknown", report["final"]["observed_target"]["status"])
        self.assertTrue(report["final"]["needs_human_review"])
        self.assertIn("target_observation_unavailable", [e.get("reason") for e in report["events"]])

    def test_disk_timeout_does_not_spend_models_on_an_incomplete_requested_graph(self):
        report, tools, models, _ = self.execute(
            {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"]},
            failed=True, failed_actions=("disk",))
        self.assertEqual(4, len(tools))
        self.assertFalse(models)
        self.assertEqual({"E2", "E3", "E4"}, set(report["evidence"]))
        self.assertEqual("failed", report["status"])
        self.assertIn("requested_observation_unavailable", [e.get("reason") for e in report["events"]])

    def test_only_cited_candidates_with_sufficient_evidence_get_supported_status(self):
        from adaptive_workflow import assessment_json, diagnostic_conclusion

        candidate = {"path": "/probe/config", "errno": 13, "evidence_ref": "E3"}
        answer = {"summary": "Configuration access failed.", "state": "sufficient",
                  "evidence_refs": ["E3"], "followup": [], "root_candidates": [candidate]}
        assessment = assessment_json(json.dumps(answer), ["E3"])
        observed = {"id": "E3", "facts": {"unit_state": "failed"}}
        for state, pending, expected in (("sufficient", False, "supported"),
                                         ("insufficient", False, "unresolved"),
                                         ("sufficient", True, "unresolved")):
            with self.subTest(state=state, pending=pending):
                result = diagnostic_conclusion("demo.service", observed, {**assessment, "state": state}, pending)
                self.assertEqual(expected, result["cause_status"])
                self.assertEqual([candidate], result["root_candidates"])
        result = diagnostic_conclusion("demo.service", {"id": "E3", "facts": {"unit_state": "active"}},
                                       assessment, False)
        self.assertEqual("active", result["observed_target"]["status"])
        self.assertEqual("unresolved", result["cause_status"])
        with self.assertRaises(ValueError):
            assessment_json(json.dumps(answer), ["E2"])

    def test_dual_candidates_are_corrected_and_require_complete_target_evidence(self):
        from adaptive_workflow import AdaptiveRun

        runner = AdaptiveRun("http://127.0.0.1", DiagnosticRequest(target_unit="demo.service"))
        rows = [
            {"operation_path": "/stage/config", "errno": 20,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/stage", "mode": "-rw-r--r--"}]},
            {"operation_path": "/queue/job", "errno": 2,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/queue", "missing": True}]},
        ]
        service = {"id": "E3", "source_scope": "service_detail",
                   "facts": {"unit_state": "failed", "directory_failure_observed": True},
                   "model_input": {"path_evidence_source": "unit_invocation_stderr", "path_evidence": rows}}
        runner.evidence = {"E3": service, "E2": {"source_scope": "log"}}
        claims = [{"path": row["operation_path"], "errno": row["errno"], "evidence_ref": "E3"}
                  for row in rows]
        assessment = {"state": "sufficient", "evidence_refs": ["E3"], "followup": [],
                      "root_candidates": claims}
        final = runner.conclusion(assessment)
        self.assertEqual("supported", final["cause_status"])
        self.assertEqual(["/stage", "/queue"], [row["path"] for row in final["evidence_chain"]])
        self.assertEqual("/stage/config", claims[0]["path"])

        for candidates in (claims[:1], [claims[0], {**claims[1], "evidence_ref": "E2"}]):
            with self.subTest(candidates=candidates):
                final = runner.conclusion({**assessment, "root_candidates": candidates})
                self.assertEqual("unresolved", final["cause_status"])

        service["facts"]["unit_state"] = "active"
        self.assertEqual("unresolved", runner.conclusion(assessment)["cause_status"])

    def test_live_peer_reviews_promote_only_a_complete_cited_cause_chain(self):
        rows = [
            {"operation_path": "/stage/config", "errno": 20,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/stage", "mode": "-rw-r--r--"}]},
            {"operation_path": "/queue/job", "errno": 2,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/queue", "missing": True}]},
        ]
        request = {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"],
                   "model_calls": 8, "output_tokens": 3072}
        one = {"path": "/stage/config", "errno": 20, "evidence_ref": "E3"}
        two = {"path": "/queue/job", "errno": 2, "evidence_ref": "E3"}
        for claims, expected in (([two], "supported"), ([], "unresolved")):
            with self.subTest(expected=expected):
                report, _, calls, _ = self.execute(
                    request, failed=True, path_rows=rows,
                    peer_claims={"peer_log_to_service": [one], "peer_service_to_safety": claims},
                )
                final = report["final"]
                self.assertEqual(expected, final["cause_status"])
                self.assertFalse(final["write_authorized"])
                observed = [(actor, phase) for actor, phase, _ in calls if phase.startswith("peer_")]
                self.assertCountEqual(observed, [("log", "peer_disk_to_log"),
                                                ("service", "peer_log_to_service"),
                                                ("safety", "peer_service_to_safety")])
                messages = [item for item in report["messages"]
                            if item["type"] == "reply" and item["message_id"].startswith("peer_")]
                self.assertEqual(3, len(messages))
                self.assertTrue(all(row["current_evidence"] and row["evidence_versions"] for row in messages))
                if expected == "supported":
                    self.assertCountEqual(["/stage", "/queue"], [x["path"] for x in final["root_candidates"]])
                    self.assertTrue(final["peer_review_ids"])
                else:
                    self.assertFalse(final["root_candidates"])
                    self.assertNotIn("peer_review_ids", final)

    def test_parallel_initial_review_uses_scoped_peer_evidence_and_preserves_verdict(self):
        rows = [
            {"operation_path": "/stage/config", "errno": 20,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/stage", "mode": "-rw-r--r--"}]},
            {"operation_path": "/queue/job", "errno": 2,
             "components": [{"path": "/", "mode": "drwxr-xr-x"}, {"path": "/queue", "missing": True}]},
        ]
        request = {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"],
                   "model_calls": 8, "output_tokens": 3072}
        claims = {
            "peer_log_to_service": [{"path": "/stage/config", "errno": 20, "evidence_ref": "E3"}],
            "peer_service_to_safety": [{"path": "/queue/job", "errno": 2, "evidence_ref": "E3"}],
        }
        results = {}
        for enabled in ("0", "1"):
            with patch.dict(os.environ, {"AIOS_OVERLAP_INITIAL_REVIEW": enabled}):
                report, tools, calls, _ = self.execute(
                    request, failed=True, path_rows=rows, peer_claims=claims)
            results[enabled] = report
            self.assertEqual(4, len(tools))
            self.assertEqual(4, len(calls))
            self.assertEqual("supported", report["final"]["cause_status"])
        self.assertEqual(results["0"]["final"]["root_candidates"], results["1"]["final"]["root_candidates"])
        events = results["1"]["events"]
        wave = next(event for event in events if event["event"] == "INITIAL_REVIEW_OVERLAP")
        self.assertEqual(4, len(wave["model_tasks"]))
        self.assertEqual(4, sum(event["event"] == "START" and event.get("task") in wave["model_tasks"]
                                for event in events))
        routing = [event for event in events if event["event"] == "ROUTE"
                   and event.get("task") in wave["model_tasks"]]
        self.assertEqual(4, len(routing))
        self.assertTrue(all(len(event["candidates"]) == 1 for event in routing))
        self.assertCountEqual(["generalist", "log", "service", "safety"],
                              [event["candidates"][0]["role"] for event in routing])

    def test_auto_overlap_dispatches_all_peers_before_initial_model_returns(self):
        peers_started = threading.Event()
        lock = threading.Lock()
        seen = set()

        def gate(phase):
            if phase == "initial_assessment":
                if not peers_started.wait(3):
                    raise RuntimeError("independent peers were blocked behind the initial assessment")
            elif phase.startswith("peer_"):
                with lock:
                    seen.add(phase)
                    if len(seen) == 3:
                        peers_started.set()

        rows = [{"operation_path": "/stage/config", "errno": 20,
                 "components": [{"path": "/stage", "mode": "-rw-r--r--"}]},
                {"operation_path": "/missing/config", "errno": 2,
                 "components": [{"path": "/missing", "missing": True}]}]
        request = {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"],
                   "model_calls": 8, "output_tokens": 3072}
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AIOS_OVERLAP_INITIAL_REVIEW", None)
            report, _, calls, _ = self.execute(request, failed=True, path_rows=rows, model_gate=gate)
        self.assertEqual(3, len(seen))
        self.assertEqual(4, len(calls))
        self.assertIn("INITIAL_REVIEW_OVERLAP", [event["event"] for event in report["events"]])
        self.assertTrue(report["agents"]["generalist"]["llm_calls"][0]["success"])

    def test_opt_in_pipeline_reviews_complete_scope_before_unrelated_disk_read(self):
        review_started = threading.Event()
        disk_finished = threading.Event()

        def tool_gate(action):
            if action == "disk":
                if not review_started.wait(3):
                    raise RuntimeError("scoped review could not start during the disk read")
                disk_finished.set()

        def model_gate(phase):
            if phase == "peer_service_to_safety" and not disk_finished.is_set():
                review_started.set()

        rows = [{"operation_path": "/stage/config", "errno": 20,
                 "components": [{"path": "/stage", "mode": "-rw-r--r--"}]},
                {"operation_path": "/missing/config", "errno": 2,
                 "components": [{"path": "/missing", "missing": True}]}]
        claims = {"initial_assessment": [
            {"path": row["operation_path"], "errno": row["errno"], "evidence_ref": "E3"}
            for row in rows]}
        request = {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"],
                   "model_calls": 8, "output_tokens": 3072}
        with patch.dict(os.environ, {"AIOS_PIPELINE_TARGET_REVIEW": "1"}):
            report, tools, calls, _ = self.execute(request, failed=True, path_rows=rows,
                peer_claims=claims, model_gate=model_gate, tool_gate=tool_gate)
        self.assertTrue(review_started.is_set())
        self.assertEqual("supported", report["final"]["cause_status"])
        self.assertEqual(4, len(tools))
        self.assertCountEqual(["initial_assessment", "peer_disk_to_log", "peer_log_to_service",
                               "peer_service_to_safety"], [phase for _, phase, _ in calls])
        replies = [message for message in report["messages"] if message["type"] == "reply"
                   and message["message_id"].startswith("peer_")]
        self.assertEqual(3, len(replies))
        for reply in replies:
            self.assertTrue(reply["current_evidence"])
            self.assertTrue(reply["review_valid"])
            self.assertEqual({ref: report["evidence"][ref]["raw_sha256"] for ref in reply["evidence_refs"]},
                             reply["evidence_versions"])

    def test_service_priority_releases_disk_even_when_the_target_query_fails(self):
        with patch.dict(os.environ, {"AIOS_PRIORITIZE_SERVICE_OBSERVATION": "1",
                                     "AIOS_PIPELINE_TARGET_REVIEW": "0"}):
            report, tools, models, _ = self.execute(
                {"target_unit": "demo.service", "domains": ["disk", "log", "service", "safety"]},
                failed=True, failed_actions=("service_detail",))
        events = [(event["event"], event.get("task")) for event in report["events"]]
        self.assertLess(events.index(("FAILED", "service_detail")), events.index(("START", "disk")))
        self.assertEqual(4, len(tools))
        self.assertEqual(0, len(models))
        self.assertEqual({"E1", "E2", "E4"}, set(report["evidence"]))

    def test_final_report_keeps_unverified_candidates_out_of_confirmed_roots(self):
        from adaptive_workflow import publishable_conclusion

        hypothesis = {"path": "/neighbor/config", "errno": 2, "evidence_ref": "E2"}
        for observed, prior, expected in (("succeeded", "unresolved", "not_applicable"),
                                          ("failed", "unresolved", "unresolved"),
                                          ("failed", "supported", "supported")):
            with self.subTest(observed=observed, prior=prior):
                raw = {"observed_target": {"status": observed}, "cause_status": prior,
                       "root_candidates": [hypothesis]}
                final = publishable_conclusion(raw, "model hypothesis")
                self.assertEqual(expected, final["cause_status"])
                self.assertEqual([hypothesis] if prior == "supported" else [], final["root_candidates"])
                self.assertEqual([hypothesis], raw["root_candidates"])

    def test_process_roles_can_start_alone_then_bind_a_new_peer(self):
        team = create_agent_team(process_isolated=True, roles=("generalist",))
        try:
            self.assertEqual(["generalist"], list(team))
            team.update(create_agent_team(process_isolated=True, roles=("service",)))
            for agent in team.values():
                agent.bind_peer_ids(team)
            msg = team["generalist"].send_message(team["service"], "test", "question", ["E3"], {})
            self.assertEqual(team["service"].agent_id, msg["to_agent_id"])
        finally:
            for agent in team.values():
                agent.close()

    def test_l1_keeps_one_agent_and_model(self):
        report, tools, models, agents = self.execute()
        self.assertEqual("L1", report["strategy"]["selected"])
        self.assertEqual(["generalist"], agents)
        self.assertEqual([("generalist", "service", None)], tools)
        self.assertEqual([("generalist", "initial_assessment", PRIMARY)], models)
        self.assertFalse(report["final"]["write_authorized"])

    def test_l2_uses_specialists_and_two_way_receipts(self):
        report, tools, models, agents = self.execute({"domains": ["disk", "log", "service", "safety"]})
        self.assertEqual("L2", report["strategy"]["selected"])
        self.assertCountEqual(["generalist", "disk", "log", "service", "safety"], agents)
        self.assertCountEqual(["disk", "log", "service", "safety"], [r[0] for r in tools])
        self.assertEqual(4, sum(m["type"] == "reply" and bool(m["reply_to"]) for m in report["messages"]))
        self.assertEqual([PRIMARY], [r[2] for r in models])

    def test_l3_uses_two_models_in_same_agent(self):
        report, _, models, agents = self.execute({"risk": "elevated", "target_unit": "demo.service"})
        self.assertEqual(["L1", "L3"], [row["mode"] for row in report["strategy"]["history"]])
        self.assertEqual(["generalist"], agents)
        self.assertEqual([PRIMARY, SECONDARY, PRIMARY], [r[2] for r in models])

    def test_l4_is_reachable_by_evidence_or_review(self):
        report, tools, _, _ = self.execute({"risk": "elevated"}, failed=True, review_followup=("service_detail",))
        self.assertEqual(["L1", "L2", "L4"], [row["mode"] for row in report["strategy"]["history"]])
        self.assertIn(("service", "service_detail", "demo.service"), tools)
        self.assertIn("prior_observations", report["evidence"]["E3"])
        report, _, _, _ = self.execute({"risk": "elevated"}, review_followup=("disk",))
        self.assertEqual(["L1", "L3", "L4"], [row["mode"] for row in report["strategy"]["history"]])

    def test_real_signals_can_escalate_without_requested_risk(self):
        report, _, _, _ = self.execute({"domains": ["log"]}, unhealthy_log=True)
        self.assertEqual(["L1", "L2", "L4"], [row["mode"] for row in report["strategy"]["history"]])

    def test_budget_and_vram_keep_existing_path_and_require_review(self):
        for changes, ready, reason in (({"model_calls": 2}, True, "review_budget"),
                                       ({"output_tokens": 768}, True, "review_budget"),
                                       ({}, False, "vram_budget")):
            with self.subTest(reason=reason, changes=changes):
                report, _, models, _ = self.execute({"risk": "elevated", **changes}, ready=ready)
                self.assertEqual("L1", report["strategy"]["selected"])
                self.assertEqual([PRIMARY], [row[2] for row in models])
                self.assertTrue(report["final"]["needs_human_review"])
                self.assertIn(reason, report["results"]["summary"]["limitations"])

    def test_failed_secondary_keeps_provisional_primary(self):
        report, _, _, _ = self.execute({"risk": "elevated"}, model_failure=True)
        self.assertEqual("L1", report["strategy"]["selected"])
        self.assertEqual("initial_assessment", report["final"]["summary"])
        self.assertTrue(report["final"]["needs_human_review"])

    def test_high_risk_retains_policy_check_and_defers_when_budget_ends(self):
        report, tools, models, _ = self.execute({"risk": "high", "tool_calls": 1, "output_tokens": 300})
        self.assertEqual([("generalist", "policy", None)], tools)
        self.assertFalse(models)
        self.assertEqual("failed", report["status"])
        self.assertTrue(report["final"]["needs_human_review"])
        self.assertIn("tool_budget", report["results"]["summary"]["limitations"])

    def test_role_and_arguments_never_authorize_write_or_fixture_access(self):
        self.assertTrue(role_action_allowed("generalist", "service_detail"))
        self.assertFalse(role_action_allowed("generalist", "service_fixture"))
        self.assertFalse(role_action_allowed("disk", "service_detail"))
        self.assertFalse(role_action_allowed("generalist", "restart"))
        for value in ("--help.service", "foo;bar.service", "../demo.service", "demo.service\n"):
            self.assertFalse(valid_service_unit(value))
        for request in ({"domains": ["disk", "disk"]}, {"tool_calls": True}, {"target_unit": "-x.service"}):
            with self.assertRaises(ValueError):
                DiagnosticRequest.parse(request)

    def test_dashboard_validates_and_uses_adaptive_entry_and_exports_route(self):
        report, _, _, _ = self.execute({"risk": "elevated"})
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict("os.environ", {"CONSILIUM_AUDIT_DIR": directory,
                                           "AIOS_ROLE_REGISTRATION_TOKEN": "test-only"}):
                with patch("adaptive_workflow.run", return_value=report) as run_mock:
                    with TestClient(create_app(), base_url="http://localhost") as client:
                        invalid = client.post("/api/runs", json={"diagnosis": {"risk": "unknown"}})
                        self.assertEqual(422, invalid.status_code)
                        response = client.post("/api/runs", json={"diagnosis": {"risk": "elevated"}})
                        self.assertEqual(202, response.status_code)
                        endpoint = "/api/runs/" + response.json()["run_id"]
                        for _ in range(100):
                            archived = client.get(endpoint).json()
                            if archived.get("report"):
                                break
                            time.sleep(0.01)
                        self.assertEqual("L3", archived["report"]["strategy"]["selected"])
                        self.assertFalse(archived["report"]["final"]["write_authorized"])
                        self.assertEqual("elevated", run_mock.call_args.kwargs["request"].risk)

    def test_resource_probe_requires_resident_or_free_memory(self):
        tag, ps = Mock(), Mock()
        tag.json.return_value = {"models": [{"name": SECONDARY}]}
        with patch("model_resources.requests.Session") as session:
            get = session.return_value.__enter__.return_value.get
            for models, free, is_ready in (
                    ([{"name": SECONDARY, "size": 1, "size_vram": 1}], None, True),
                    ([], 6200, True), ([], None, False), ([], 100, False)):
                ps.json.return_value = {"models": models}
                get.side_effect = [tag, ps]
                with patch("model_resources.gpu_free_mib", return_value=free):
                    self.assertEqual(is_ready, resource_snapshot("http://localhost:11436", True)["secondary_ready"])
