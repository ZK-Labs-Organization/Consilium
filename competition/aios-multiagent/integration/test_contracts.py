import json
import os
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agents import create_agent_team
from workflow import Runtime, Task
from adapter.client import AdapterConfig, AdapterError, ThreshCoreClient


class LiveModelRetryContracts(unittest.TestCase):
    def test_transient_provider_failure_gets_one_attempt_within_existing_budget(self):
        from live_workflow import ask

        failure = {"response": {"status_code": 502, "finished": True, "error": "fixture"}}
        expected = {"role": "disk", "decision": "analysis_only", "evidence_refs": ["E1"],
                    "facts": {}, "summary": "observed", "confirmed_root_cause": None}
        success = {"response": {"status_code": 200, "finished": True, "response_message": json.dumps(expected)}}
        agent = Mock(agent_id="fixture_disk", role="disk", system_prompt="fixture")
        agent.context_snapshot.return_value = {}
        agent.call_model.side_effect = [failure, success]
        with patch("live_workflow.time.sleep"):
            actual = ask("http://127.0.0.1:8005", agent, ["E1"], {}, {})
        self.assertEqual(2, actual["validation_attempts"])
        self.assertEqual(2, agent.call_model.call_count)
        agent.record_model_response_failure.assert_called_once()

        for code, attempts in ((403, 1), (502, 2)):
            with self.subTest(code=code):
                agent.call_model.reset_mock()
                agent.call_model.side_effect = None
                agent.call_model.return_value = {"response": {"status_code": code, "error": "fixture"}}
                with patch("live_workflow.time.sleep"), self.assertRaises(RuntimeError):
                    ask("http://127.0.0.1:8005", agent, ["E1"], {}, {})
                self.assertEqual(attempts, agent.call_model.call_count)


class RuntimeContracts(unittest.TestCase):
    def test_model_queue_workers_require_isolated_stateless_model_route(self):
        from model_resources import llm_queue_workers
        for mode, isolated, stateful, expected in (
                ("auto", True, False, 4), ("auto", False, False, 1), ("auto", True, True, 1),
                ("1", True, False, 1), ("4", True, False, 4)):
            self.assertEqual(expected, llm_queue_workers(mode, isolated=isolated, context_manager=stateful))
        for mode, isolated, stateful in (("4", False, False), ("4", True, True), ("2", True, False)):
            with self.assertRaises(ValueError):
                llm_queue_workers(mode, isolated=isolated, context_manager=stateful)

    def test_live_timeout_default_and_explicit_overrides_remain_bounded(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("THRESHCORE_TIMEOUT_SECONDS", None)
            self.assertEqual(40, AdapterConfig.timeout_from_env(default=40))
            self.assertEqual(15, AdapterConfig.timeout_from_env())
            os.environ["THRESHCORE_TIMEOUT_SECONDS"] = "23"
            self.assertEqual(23, AdapterConfig.timeout_from_env(default=40))
            for bad in ("nan", "inf", "121", "0", "invalid"):
                os.environ["THRESHCORE_TIMEOUT_SECONDS"] = bad
                with self.assertRaises(AdapterError):
                    AdapterConfig.timeout_from_env(default=40)

    def test_failure_blocks_successor_and_keeps_independent_task(self):
        def fail(agent, results):
            raise RuntimeError("injected failure")
        runtime = Runtime([Task("a", "capacity", (), fail),
                           Task("b", "logs", ("a",), lambda a, r: self.fail("must not run")),
                           Task("c", "health", (), lambda a, r: "independent")])
        self.assertFalse(runtime.run())
        self.assertEqual(runtime.state, {"a": "FAILED", "b": "BLOCKED", "c": "SUCCEEDED"})

    def test_dependency_result_available_before_successor(self):
        runtime = Runtime([Task("a", "capacity", (), lambda a, r: 42),
                           Task("b", "logs", ("a",), lambda a, r: r["a"] + 1)])
        self.assertTrue(runtime.run())
        self.assertEqual(runtime.results["b"], 43)

    def test_cycle_and_unknown_dependency_rejected(self):
        for deps in [("a",), ("missing",)]:
            with self.assertRaises(ValueError):
                Runtime([Task("a", "capacity", deps, None)])

    def test_unknown_capability_fails(self):
        runtime = Runtime([Task("a", "shell", (), lambda a, r: None)])
        self.assertFalse(runtime.run())

    def test_write_permission_not_promoted_to_read(self):
        with self.assertRaises(AdapterError):
            ThreshCoreClient._require_permission({"operationPermissions": {"delete": "WRITE_REQUESTED"}},
                                                "delete", {"operation": "delete"}, "READ_ONLY")

    def test_remote_plaintext_is_rejected(self):
        with self.assertRaises(AdapterError):
            AdapterConfig("http://172.23.0.1:8088/award-log")

    def test_four_agent_instances_have_unique_ids_and_private_memory(self):
        agents = create_agent_team("unit")
        self.assertEqual(set(agents), {"disk", "log", "service", "safety"})
        self.assertEqual(len({agent.agent_id for agent in agents.values()}), 4)
        agents["disk"].remember_report("initial", {"summary": "disk-only evidence"})
        self.assertEqual(agents["disk"].context_snapshot()["prior_reports"]["initial"]["summary"],
                         "disk-only evidence")
        self.assertEqual(agents["log"].context_snapshot()["prior_reports"], {})

    def test_peer_question_and_reply_are_bound_to_agent_ids(self):
        agents = create_agent_team("unit")
        disk, log = agents["disk"], agents["log"]
        question = disk.send_message(log, "q-1", "question", ["E1", "E2"], {"question": "compare evidence"})
        reply = log.send_message(disk, "r-1", "reply", ["E1", "E2"], {"answer": "reviewed"}, reply_to="q-1")
        self.assertEqual(question["to_agent_id"], log.agent_id)
        self.assertEqual(reply["from_agent_id"], log.agent_id)
        self.assertEqual(reply["reply_to"], question["message_id"])
        self.assertEqual(len(disk.inbox), 1)
        self.assertEqual(len(log.inbox), 1)

    def test_agent_enforces_peer_and_evidence_boundaries(self):
        agents = create_agent_team("unit")
        with self.assertRaises(ValueError):
            agents["disk"].send_message(agents["service"], "bad-peer", "question", ["E1"], {})
        with self.assertRaises(ValueError):
            agents["safety"].receive_message({"to_agent_id": agents["safety"].agent_id,
                "from_role": "service", "evidence_refs": ["E1"]})

    def test_runtime_executes_task_on_agent_instance_and_records_identity(self):
        agents = create_agent_team("unit")
        runtime = Runtime([Task("disk", "capacity", (),
                                lambda agent, _results: {"agent_id": agent.agent_id},
                                phase="initial", evidence_refs=("E1",))], agents=agents)
        self.assertTrue(runtime.run())
        self.assertEqual(runtime.results["disk"]["agent_id"], agents["disk"].agent_id)
        start = next(event for event in runtime.events if event["event"] == "START")
        self.assertEqual(start["agent_id"], agents["disk"].agent_id)
        self.assertEqual(agents["disk"].snapshot()["task_history"][0]["status"], "SUCCEEDED")

    def test_agent_records_model_output_validation_separately_from_transport(self):
        agent = create_agent_team("unit")["disk"]
        agent.start_task("disk", "capacity", ["E1"])
        self.assertEqual(agent.call_model("initial", ["E1"], lambda agent_id: agent_id), agent.agent_id)
        self.assertTrue(agent.record_model_validation("initial", False, "role mismatch"))
        call = agent.snapshot()["llm_calls"][0]
        self.assertTrue(call["success"])
        self.assertEqual(call["validation_status"], "REJECTED")
        self.assertEqual(call["validation_error"], "role mismatch")
        agent.finish_task("disk", success=False, error="fixture test")

    def test_model_request_failure_is_not_left_pending_validation(self):
        agent = create_agent_team("unit")["disk"]
        agent.start_task("disk", "capacity", ["E1"])
        def fail_connection(_agent_id):
            raise RuntimeError("connection refused")
        with self.assertRaisesRegex(RuntimeError, "connection refused"):
            agent.call_model("initial", ["E1"], fail_connection)
        call = agent.snapshot()["llm_calls"][0]
        self.assertFalse(call["success"])
        self.assertEqual(call["validation_status"], "NOT_EVALUATED")
        self.assertIn("connection refused", call["error"])
        agent.finish_task("disk", success=False, error="connection refused")

    def test_aios_response_failure_has_distinct_status(self):
        agent = create_agent_team("unit")["disk"]
        agent.start_task("disk", "capacity", ["E1"])
        agent.call_model("initial", ["E1"], lambda agent_id: agent_id)
        self.assertTrue(agent.record_model_response_failure("initial", "AIOS syscall failed"))
        call = agent.snapshot()["llm_calls"][0]
        self.assertTrue(call["success"])
        self.assertEqual(call["validation_status"], "RESPONSE_ERROR")
        self.assertEqual(call["validation_error"], "AIOS syscall failed")
        agent.finish_task("disk", success=False, error="AIOS syscall failed")


if __name__ == "__main__":
    unittest.main()
