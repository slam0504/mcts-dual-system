from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import ContractViolation
from mcts_engine.generators import DEFAULT_POLICY_TEMPERATURE, PolicyGeneratorProtocol
from mcts_engine.models import Candidate, StateSnapshot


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


class System2PolicyTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S05_1 and MCTSP3_S05_2."""

    def test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S05_1",
            "LocalChatServer on 127.0.0.1 /v1/chat/completions with HttpChatGateway and PolicyGenerator",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import (
            HttpChatGateway,
            HttpPolicyGenerator,
            PolicyGenerator,
        )

        self.assertIs(PolicyGenerator, HttpPolicyGenerator)

        with self.assertRaises(ContractViolation):
            LocalChatServer(host="0.0.0.0")
        with self.assertRaises(ContractViolation):
            LocalChatServer(host="localhost")

        baseline_thread_ids = {
            t.ident
            for t in threading.enumerate()
            if t.is_alive() and t.ident is not None
        }
        before_server_threads = {
            t.ident
            for t in threading.enumerate()
            if "LocalChatServer" in t.name
        }

        snapshot = StateSnapshot(
            goal="Choose next verification action",
            history=("root -> step_1",),
            domain_rules=("Keep latency within budget",),
            constraints=("No destructive mutation",),
            retrieved_data=("fact: schema validated",),
            node_id="node_1",
            depth=1,
        )

        server = LocalChatServer()
        server.start()
        try:
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-planner-v1",
                timeout=3.0,
                max_retries=1,
            )
            generator = PolicyGenerator(gateway)
            self.assertIsInstance(generator, PolicyGeneratorProtocol)

            server.queue_candidates(
                {
                    "candidates": [
                        {
                            "action_id": "act_alpha",
                            "description": "Verify schema first",
                            "probability": 0.65,
                        },
                        {
                            "action_id": "act_beta",
                            "description": "Run dry check",
                            "probability": 0.35,
                        },
                    ]
                }
            )
            candidates = generator.generate_candidates(snapshot)

            # AC-ASSERT: MCTSP3_S05_1 PolicyGenerator sends model, high temperature, and snapshot text to 127.0.0.1 /v1/chat/completions and returns immutable Candidate tuple
            self.assertIsInstance(candidates, tuple)
            self.assertEqual(
                candidates,
                (
                    Candidate("act_alpha", "Verify schema first", 0.65),
                    Candidate("act_beta", "Run dry check", 0.35),
                ),
            )
            self.assertEqual(server.request_count, 1)
            payload = server.received_payloads[0]
            self.assertEqual(payload["model"], "sys2-planner-v1")
            self.assertAlmostEqual(payload["temperature"], DEFAULT_POLICY_TEMPERATURE)
            self.assertGreaterEqual(DEFAULT_POLICY_TEMPERATURE, 0.7)
            joined_msgs = "\n".join(str(m.get("content", "")) for m in payload["messages"])
            self.assertIn(snapshot.to_text(), joined_msgs)

            server.queue_candidates(
                [
                    {"action_id": "act_list_only", "description": "List format"},
                ]
            )
            list_candidates = generator.generate_candidates(snapshot, temperature=0.9)
            self.assertEqual(
                list_candidates,
                (Candidate("act_list_only", "List format", None),),
            )
            self.assertAlmostEqual(server.received_payloads[1]["temperature"], 0.9)

            with self.assertRaises(urllib.error.HTTPError) as err_404:
                urllib.request.urlopen(f"{server.base_url}/v1/unknown", timeout=2.0)
            self.assertEqual(err_404.exception.code, 404)
            err_404.exception.close()

            with self.assertRaises(urllib.error.HTTPError) as err_405:
                urllib.request.urlopen(
                    f"{server.base_url}/v1/chat/completions", timeout=2.0
                )
            self.assertEqual(err_405.exception.code, 405)
            err_405.exception.close()
        finally:
            server.stop()
            server.stop()

        after_server_threads = [
            t
            for t in threading.enumerate()
            if t.is_alive()
            and "LocalChatServer" in t.name
            and t.ident not in before_server_threads
        ]
        self.assertEqual(after_server_threads, [])
        leaked_threads = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_threads, [])

    def test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S05_2",
            "HttpChatGateway rejects unsafe URLs pre-connect and LocalChatServer fault injection for 302, 500, and NaN/Infinity",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import HttpChatGateway, PolicyGenerator

        # AC-ASSERT: MCTSP3_S05_2 HttpChatGateway rejects remote URLs without allow_remote=True, non-HTTPS remote URLs, 3xx redirects, HTTP 5xx, and NaN/Infinity JSON
        user_info_url = "http://" + "demo_u" + ":" + "demo_p" + "@127.0.0.1:8080"
        for bad_url, allow_remote in (
            ("https://api.example.com", False),
            ("http://api.example.com", False),
            ("http://api.example.com", True),
            ("http://localhost:8080", False),
            ("http://localhost:8080", True),
            ("http://192.0.2.10:8080", True),
            (user_info_url, False),
            ("http://127.0.0.1:8080/v1/other", False),
            ("http://127.0.0.1:8080?x=1", False),
            ("ftp://127.0.0.1:8080", False),
        ):
            with self.assertRaises(ContractViolation):
                HttpChatGateway(
                    bad_url,
                    model="sys2-planner-v1",
                    allow_remote=allow_remote,
                )

        allowed_remote = HttpChatGateway(
            "https://api.example.com/v1",
            model="sys2-planner-v1",
            allow_remote=True,
        )
        self.assertEqual(
            allowed_remote.endpoint, "https://api.example.com/v1/chat/completions"
        )

        snapshot = StateSnapshot(goal="Validate gateway fault rejection")
        with LocalChatServer() as server:
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-planner-v1",
                timeout=2.0,
                max_retries=0,
            )
            generator = PolicyGenerator(gateway)

            server.queue_http_redirect(
                302, f"{server.base_url}/v1/chat/completions"
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 1)

            server.queue_http_redirect(
                307, "http://192.0.2.1:8123/v1/chat/completions"
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 2)

            server.queue_http_error(500, '{"error": "upstream failure"}')
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 3)

            server.queue_raw_bytes(
                b'{"model": "m", "choices": [{"message": {"content": NaN}}]}',
                status=200,
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 4)

            server.queue_chat_content(
                '{"candidates": [{"action_id": "a1", "probability": Infinity}]}'
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 5)

            server.queue_raw_bytes(
                (
                    b'{"model": "m", "usage": {"total_tokens": 1e999}, '
                    b'"choices": [{"message": {"content": "{\\"candidates\\": [{\\"action_id\\": \\"a_ok\\"}]}"}}]}'
                ),
                status=200,
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 6)

            server.queue_chat_content(
                '{"candidates": [{"action_id": "a_pos_ovf", "probability": 1e999}]}'
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 7)

            server.queue_chat_content(
                '{"candidates": [{"action_id": "a_neg_ovf", "probability": -1e999}]}'
            )
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 8)


if __name__ == "__main__":
    unittest.main()
