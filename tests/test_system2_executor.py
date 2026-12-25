from __future__ import annotations

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import ContractViolation
from mcts_engine.generators import DEFAULT_EXECUTOR_TEMPERATURE, FinalExecutorProtocol
from mcts_engine.models import StateSnapshot


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class System2ExecutorTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S07_1 and MCTSP3_S07_2."""

    def test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S07_1",
            "LocalChatServer with HttpFinalExecutor at low temperature plus empty, whitespace, and malformed responses",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import (
            FinalExecutor,
            HttpChatGateway,
            HttpFinalExecutor,
        )

        self.assertIs(FinalExecutor, HttpFinalExecutor)

        terminal_snapshot = StateSnapshot(
            goal="Synthesize verified deployment plan",
            history=("root -> check_schema -> verify_bounds",),
            domain_rules=("Fail closed on missing fields",),
            constraints=("Zero plaintext credentials",),
            retrieved_data=("fact: all invariants hold",),
            node_id="leaf_42",
            depth=2,
        )
        golden_trajectory = ("root", "node_check", "leaf_42")

        with LocalChatServer() as server:
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-executor-v1",
                timeout=3.0,
                max_retries=1,
            )
            executor = FinalExecutor(gateway)
            self.assertIsInstance(executor, FinalExecutorProtocol)

            server.queue_chat_content("Final verified deployment decision.")
            answer = executor.execute(golden_trajectory, terminal_snapshot)

            # AC-ASSERT: MCTSP3_S07_1 FinalExecutor sends low temperature and golden trajectory context, returns non-empty string, and raises ContractViolation on blank or malformed responses
            self.assertEqual(answer, "Final verified deployment decision.")
            self.assertEqual(server.request_count, 1)
            req_payload = server.received_payloads[0]
            self.assertAlmostEqual(
                req_payload["temperature"], DEFAULT_EXECUTOR_TEMPERATURE
            )
            self.assertLessEqual(DEFAULT_EXECUTOR_TEMPERATURE, 0.2)
            req_text = "\n".join(str(m.get("content", "")) for m in req_payload["messages"])
            self.assertIn("leaf_42", req_text)
            self.assertIn("node_check", req_text)
            self.assertIn(terminal_snapshot.to_text(), req_text)

            server.queue_chat_content("")
            with self.assertRaises(ContractViolation):
                executor.execute(golden_trajectory, terminal_snapshot)
            self.assertEqual(server.request_count, 2)

            server.queue_chat_content("   \n\t ")
            with self.assertRaises(ContractViolation):
                executor.execute(golden_trajectory, terminal_snapshot)
            self.assertEqual(server.request_count, 3)

            server.queue_json_response({"model": "sys2-executor-v1", "choices": []})
            with self.assertRaises(ContractViolation):
                executor.execute(golden_trajectory, terminal_snapshot)
            self.assertEqual(server.request_count, 4)

            server.queue_json_response(
                {"model": "sys2-executor-v1", "choices": [{"message": {"role": "assistant"}}]}
            )
            with self.assertRaises(ContractViolation):
                executor.execute(golden_trajectory, terminal_snapshot)
            self.assertEqual(server.request_count, 5)

            with self.assertRaises(ContractViolation):
                executor.execute(golden_trajectory, terminal_snapshot, timeout=0.0)
            self.assertEqual(server.request_count, 5)

        with LocalChatServer() as late_exec_server:
            late_gateway = HttpChatGateway(
                late_exec_server.base_url,
                model="sys2-executor-v1",
                timeout=1.0,
                max_retries=0,
                clock=lambda: 102.0 if late_exec_server.request_count >= 1 else 100.0,
            )
            late_executor = FinalExecutor(late_gateway)
            late_exec_server.queue_chat_content(
                "Non-empty deployment decision returned after deadline."
            )
            with self.assertRaises(ContractViolation):
                late_executor.execute(golden_trajectory, terminal_snapshot)
            self.assertEqual(late_exec_server.request_count, 1)

    def test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S07_2",
            "Runtime os.environ credential injection via patch.dict, missing remote credential fail-closed, and zero leak check",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import (
            FinalExecutor,
            HttpChatGateway,
            PolicyGenerator,
        )

        snapshot = StateSnapshot(goal="Verify env-only credential isolation")
        golden_trajectory = ("root", "node_cred")
        missing_env = "MCTS_TEST_MISSING_SYS2_CRED_902"

        remote_gateway = HttpChatGateway(
            "https://example.com",
            model="sys2-remote-v1",
            api_key_env=missing_env,
            allow_remote=True,
        )
        remote_exec = FinalExecutor(remote_gateway)

        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(missing_env, None)
            with self.assertRaises(ContractViolation):
                remote_exec.execute(golden_trajectory, snapshot)

        with unittest.mock.patch.dict(os.environ, {missing_env: "   \t "}, clear=False):
            with self.assertRaises(ContractViolation):
                remote_exec.execute(golden_trajectory, snapshot)

        with LocalChatServer() as server:
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-cred-v1",
                timeout=3.0,
                max_retries=0,
            )
            policy_gen = PolicyGenerator(gateway)
            executor = FinalExecutor(gateway)

            env_var = gateway.api_key_env
            fake_cred = "-".join(("unit", "ephemeral", "val", "901"))
            expected_auth = " ".join(("Bearer", fake_cred))

            with unittest.mock.patch.dict(
                os.environ, {env_var: fake_cred}, clear=False
            ):
                server.queue_chat_content("Authorized response")
                out = executor.execute(golden_trajectory, snapshot)

                # AC-ASSERT: MCTSP3_S07_2 Authorization header carries env credential without storing on gateway, remote fails closed when env missing, and repr/exceptions never leak credential
                self.assertEqual(out, "Authorized response")
                headers_ci = {
                    k.lower(): v for k, v in server.received_headers[0].items()
                }
                self.assertEqual(headers_ci.get("authorization"), expected_auth)

                self.assertNotIn(fake_cred, repr(gateway))
                self.assertNotIn(fake_cred, repr(policy_gen))
                self.assertNotIn(fake_cred, repr(executor))

                reflected_500 = json.dumps(
                    {
                        "error": "upstream crash",
                        "echo_headers": server.received_headers[0],
                        "echo_cred": fake_cred,
                    }
                )
                server.queue_http_error(500, reflected_500)
                with self.assertRaises(ContractViolation) as exc_exec:
                    executor.execute(golden_trajectory, snapshot)
                self.assertNotIn(fake_cred, str(exc_exec.exception))
                self.assertNotIn(fake_cred, repr(exc_exec.exception))

                server.queue_chat_content("bad json containing " + fake_cred)
                with self.assertRaises(ContractViolation) as exc_pol:
                    policy_gen.generate_candidates(snapshot)
                self.assertNotIn(fake_cred, str(exc_pol.exception))
                self.assertNotIn(fake_cred, repr(exc_pol.exception))


if __name__ == "__main__":
    unittest.main()
