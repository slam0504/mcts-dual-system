from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCHEMAS_DIR = REPO_ROOT / "schemas"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.adapter import (
    NOUL_GOAL_COMPLETION_KIND,
    NOUL_GOAL_COMPLETION_STATEMENT,
    NOUL_VIABILITY_KIND,
    NOUL_VIABILITY_STATEMENT,
    KevClientProtocol,
    System1Adapter,
)
from mcts_engine.errors import ContractViolation, System1Unavailable
from mcts_engine.fake_evaluator import FakeFastEvaluator
from mcts_engine.local_server import LocalSystemOneServer
from mcts_engine.models import StateSnapshot
from mcts_engine.transport import HttpSystemOneTransport, KevClientBridge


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


class _ReadOnlyTimeoutClient:
    """Duck-typed KevClientProtocol double with read-only timeout property."""

    def __init__(self) -> None:
        self._timeout = 60.0
        self._lock = threading.Lock()
        self.received_timeouts: List[Optional[float]] = []

    @property
    def timeout(self) -> float:
        return self._timeout

    @timeout.setter
    def timeout(self, value: float) -> None:
        raise AssertionError(f"Shared client timeout must never be mutated (got {value!r})")

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            self.received_timeouts.append(timeout)
        return {
            "model": model or "kev-4b",
            "backend": "duck-typed-shared",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": {
                qid: {"question_id": qid, "type": "score", "score": 7.5}
                for qid in questions
            },
            "latency_ms": 2.0,
        }


class _FactoryWorkerClient:
    """Per-thread KevClientProtocol instance recording calling thread IDs."""

    def __init__(self, instance_id: int) -> None:
        self.instance_id = instance_id
        self.thread_ids: List[int] = []

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        self.thread_ids.append(threading.get_ident())
        return {
            "model": model or "kev-4b",
            "backend": "factory-worker",
            "isolation_mode": "one_question_per_request",
            "request_count": len(questions),
            "answers": {
                qid: {"question_id": qid, "type": "score", "score": 8.0}
                for qid in questions
            },
            "latency_ms": 1.5,
        }


class System1TransportTests(unittest.TestCase):
    """Acceptance tests for MCTS_S05_1 through MCTS_S05_5."""

    def test_MCTS_S05_1_http_transport_roundtrip_against_loopback_server(self) -> None:
        _record_source(
            self,
            "MCTS_S05_1",
            "LocalSystemOneServer on 127.0.0.1 with FakeFastEvaluator and HttpSystemOneTransport",
        )
        before_server_threads = {
            t.ident
            for t in threading.enumerate()
            if "LocalSystemOneServer" in t.name
        }
        evaluator = FakeFastEvaluator(model="kev-4b")
        server = LocalSystemOneServer(evaluator)
        server.start()
        try:
            transport = HttpSystemOneTransport(
                server.base_url, model="kev-4b", timeout=2.0
            )
            self.assertIsInstance(transport, KevClientProtocol)
            adapter = System1Adapter(
                transport, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )

            direct_resp = transport.system_one(
                "Direct loopback transport state",
                {"score": {"type": "score", "criteria": [str(i) for i in range(1, 11)]}},
            )
            self.assertEqual(direct_resp["backend"], "http-systemone")
            self.assertEqual(direct_resp["request_count"], 1)

            evaluator.queue_choice({"act_a": 0.75, "act_b": 0.25})
            choice_res = adapter.choice(
                StateSnapshot(goal="Select best action over HTTP"),
                ["act_a", "act_b"],
                top_k=1,
            )
            evaluator.queue_noul(0.92, 0.96)
            evaluator.queue_noul(0.92, 0.96)
            noul_res = adapter.noul("Evaluate goal completion over HTTP")
            evaluator.queue_score(8.25)
            score_res = adapter.score("Evaluate value score over HTTP")

            # AC-ASSERT: MCTS_S05_1 HttpSystemOneTransport completes Choice/Noul/Score roundtrip, preserves unrounded floats, and cleans up server threads
            self.assertEqual(choice_res.selected_choice, "act_a")
            self.assertEqual(noul_res.outcome, "goal_reached")
            self.assertTrue(noul_res.early_stop)
            self.assertAlmostEqual(score_res.score, 8.25)
            self.assertAlmostEqual(score_res.normalized_value, (8.25 - 1.0) / 9.0)

            payloads = server.received_payloads
            self.assertGreaterEqual(len(payloads), 5)
            for item in payloads:
                self.assertEqual(set(item.keys()), {"state", "model", "questions"})

            evaluator.queue_score(0.9999999)
            with self.assertRaises(ContractViolation):
                adapter.score("Unrounded below-lower-bound score must fail closed")

            evaluator.queue_score(10.0000001)
            with self.assertRaises(ContractViolation):
                adapter.score("Unrounded above-upper-bound score must fail closed")
        finally:
            server.stop()

        after_server_threads = [
            t
            for t in threading.enumerate()
            if t.is_alive()
            and "LocalSystemOneServer" in t.name
            and t.ident not in before_server_threads
        ]
        self.assertEqual(after_server_threads, [])

        import socket
        import time

        baseline_thread_ids = {
            t.ident
            for t in threading.enumerate()
            if t.is_alive() and t.ident is not None
        }
        trunc_server = LocalSystemOneServer()
        trunc_server.start()
        conn = socket.create_connection(("127.0.0.1", trunc_server.port), timeout=2.0)
        try:
            partial_post = (
                f"POST /v1/systemone HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{trunc_server.port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: 128\r\n"
                f"\r\n"
                f"1234"
            ).encode("ascii")
            conn.sendall(partial_post)
            wait_deadline = time.monotonic() + 1.0
            while trunc_server.in_flight < 1 and time.monotonic() < wait_deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(trunc_server.in_flight, 1)
            stop_start = time.monotonic()
            trunc_server.stop()
            stop_elapsed = time.monotonic() - stop_start
        finally:
            conn.close()
        self.assertLess(stop_elapsed, 0.9)
        self.assertEqual(trunc_server.in_flight, 0)
        leaked_threads = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_threads, [])

    def test_MCTS_S05_2_enforces_single_question_per_http_request(self) -> None:
        _record_source(
            self,
            "MCTS_S05_2",
            "LocalSystemOneServer recording per-request question counts during isolated Noul calls",
        )
        evaluator = FakeFastEvaluator(model="kev-4b")
        with LocalSystemOneServer(evaluator) as server:
            transport = HttpSystemOneTransport(
                server.base_url, model="kev-4b", timeout=2.0
            )
            adapter = System1Adapter(
                transport, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )

            noul_questions: Dict[str, Dict[str, Any]] = {
                "viability": {
                    "type": "noul",
                    "kind": NOUL_VIABILITY_KIND,
                    "statement": NOUL_VIABILITY_STATEMENT,
                },
                "goal_completion": {
                    "type": "noul",
                    "kind": NOUL_GOAL_COMPLETION_KIND,
                    "statement": NOUL_GOAL_COMPLETION_STATEMENT,
                },
            }
            raw_resp = transport.system_one(
                "Verify single-question HTTP splitting", noul_questions
            )
            self.assertEqual(raw_resp["request_count"], 2)
            self.assertEqual(raw_resp["isolation_mode"], "one_question_per_request")

            adapter.noul(StateSnapshot(goal="Verify adapter Noul isolation over HTTP"))

            # AC-ASSERT: MCTS_S05_2 Noul splits into two single-question HTTP requests and rejects one_question_per_request=False
            self.assertEqual(server.request_count, 4)
            self.assertEqual(server.question_counts, [1, 1, 1, 1])

            with self.assertRaises(ContractViolation):
                HttpSystemOneTransport(server.base_url, one_question_per_request=False)
            with self.assertRaises(ContractViolation):
                transport.system_one(
                    "Reject non-isolated call",
                    {"score": {"type": "score"}},
                    one_question_per_request=False,
                )

    def test_MCTS_S05_3_dispatches_isolated_noul_requests_in_parallel(self) -> None:
        _record_source(
            self,
            "MCTS_S05_3",
            "LocalSystemOneServer with threading.Barrier(2, timeout=2.0) proving parallel Noul HTTP dispatch",
        )
        evaluator = FakeFastEvaluator(model="kev-4b")
        with LocalSystemOneServer(evaluator) as server:
            transport = HttpSystemOneTransport(
                server.base_url, model="kev-4b", timeout=2.0
            )
            adapter = System1Adapter(
                transport, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )

            noul_questions: Dict[str, Dict[str, Any]] = {
                "viability": {
                    "type": "noul",
                    "kind": NOUL_VIABILITY_KIND,
                    "statement": NOUL_VIABILITY_STATEMENT,
                },
                "goal_completion": {
                    "type": "noul",
                    "kind": NOUL_GOAL_COMPLETION_KIND,
                    "statement": NOUL_GOAL_COMPLETION_STATEMENT,
                },
            }
            server.set_request_barrier(threading.Barrier(2, timeout=2.0))
            direct_res = transport.system_one(
                "Parallel barrier check via transport", noul_questions
            )
            self.assertEqual(direct_res["request_count"], 2)

            server.set_request_barrier(threading.Barrier(2, timeout=2.0))
            noul_res = adapter.noul("Parallel barrier check via System1Adapter")

            # AC-ASSERT: MCTS_S05_3 Both isolated Noul requests reach the server barrier concurrently with peak_in_flight >= 2
            self.assertEqual(noul_res.outcome, "continue")
            self.assertEqual(server.request_count, 4)
            self.assertEqual(server.question_counts, [1, 1, 1, 1])
            self.assertGreaterEqual(server.peak_in_flight, 2)

    def test_MCTS_S05_4_maps_timeout_connection_and_http_errors(self) -> None:
        _record_source(
            self,
            "MCTS_S05_4",
            "LocalSystemOneServer fault injection for delay timeout, HTTP 500, malformed JSON, missing answers, and connection refused",
        )
        sample_questions: Dict[str, Dict[str, Any]] = {
            "score": {"type": "score", "criteria": [str(i) for i in range(1, 11)]}
        }
        server = LocalSystemOneServer()
        server.start()
        closed_url = server.base_url
        try:
            transport = HttpSystemOneTransport(
                server.base_url, model="kev-4b", timeout=1.0
            )
            release_ev = threading.Event()
            server.queue_delay(1.0, release_event=release_ev)

            # AC-ASSERT: MCTS_S05_4 Timeout, connection refused, and HTTP 500 map to System1Unavailable while malformed payloads and non-127.0.0.1 URLs raise ContractViolation
            with self.assertRaises(System1Unavailable):
                transport.system_one(
                    "Timeout test state", sample_questions, timeout=0.05
                )
            release_ev.set()

            server.queue_http_error(500, '{"error": "internal failure"}')
            with self.assertRaises(System1Unavailable):
                transport.system_one("HTTP 500 test state", sample_questions)

            server.queue_raw_bytes(b"{corrupted-non-json", status=200)
            with self.assertRaises(ContractViolation):
                transport.system_one("Corrupted JSON test state", sample_questions)

            server.queue_raw_bytes(b'{"model": "kev-4b"}', status=200)
            with self.assertRaises(ContractViolation):
                transport.system_one("Missing answers test state", sample_questions)

            server.queue_raw_bytes(
                b'{"model": "kev-4b", "answers": {"score": {"score": NaN}}}',
                status=200,
            )
            with self.assertRaises(ContractViolation):
                transport.system_one("Non-finite NaN JSON test state", sample_questions)
        finally:
            server.stop()

        closed_transport = HttpSystemOneTransport(closed_url, model="kev-4b", timeout=0.5)
        with self.assertRaises(System1Unavailable):
            closed_transport.system_one("Connection refused test state", sample_questions)

        with self.assertRaises(ContractViolation):
            HttpSystemOneTransport("http://localhost:8008")
        with self.assertRaises(ContractViolation):
            HttpSystemOneTransport("https://127.0.0.1:8008")
        with self.assertRaises(ContractViolation):
            HttpSystemOneTransport("http://192.168.1.50:8008")

        import email.message
        import io
        import urllib.request

        class _InMemoryRedirectHandler(urllib.request.HTTPHandler):
            def __init__(self, status_code: int, target_url: str) -> None:
                super().__init__()
                self.status_code = status_code
                self.target_url = target_url
                self.requests: List[Tuple[str, str]] = []

            def http_open(self, req: urllib.request.Request) -> Any:
                self.requests.append((req.full_url, req.get_method()))
                hdrs = email.message.Message()
                hdrs["Location"] = self.target_url
                resp = urllib.request.addinfourl(
                    io.BytesIO(b""), hdrs, req.full_url, code=self.status_code
                )
                resp.msg = "Redirect"
                return resp

        mem_transport = HttpSystemOneTransport(
            "http://127.0.0.1:8008", model="kev-4b", timeout=1.0
        )
        preserved_handlers = [
            h
            for h in mem_transport._opener.handlers
            if isinstance(
                h, (urllib.request.ProxyHandler, urllib.request.HTTPRedirectHandler)
            )
        ]
        ext_redirect_stub = _InMemoryRedirectHandler(
            302, "http://192.0.2.1:8123/v1/systemone"
        )
        mem_transport._opener = urllib.request.build_opener(
            *preserved_handlers, ext_redirect_stub
        )
        with self.assertRaises(System1Unavailable):
            mem_transport.system_one("In-memory 302 external redirect", sample_questions)
        self.assertEqual(
            ext_redirect_stub.requests,
            [("http://127.0.0.1:8008/v1/systemone", "POST")],
        )

        same_host_redirect_stub = _InMemoryRedirectHandler(
            307, "http://127.0.0.1:8008/other"
        )
        mem_transport._opener = urllib.request.build_opener(
            *preserved_handlers, same_host_redirect_stub
        )
        with self.assertRaises(System1Unavailable):
            mem_transport.system_one("In-memory 307 loopback redirect", sample_questions)
        self.assertEqual(
            same_host_redirect_stub.requests,
            [("http://127.0.0.1:8008/v1/systemone", "POST")],
        )

        with LocalSystemOneServer() as redirect_server:
            redirect_transport = HttpSystemOneTransport(
                redirect_server.base_url, model="kev-4b", timeout=1.0
            )
            redirect_adapter = System1Adapter(
                redirect_transport, model_id="kev-4b", schema_dir=SCHEMAS_DIR
            )
            redirect_server.queue_http_redirect(
                302, "http://192.0.2.1:8123/redirected"
            )
            with self.assertRaises(System1Unavailable):
                redirect_adapter.score("Loopback 302 external redirect must fail")
            self.assertEqual(redirect_server.request_count, 1)

            redirect_server.queue_http_redirect(
                302, f"{redirect_server.base_url}/other"
            )
            with self.assertRaises(System1Unavailable):
                redirect_adapter.score("Loopback 302 same-host redirect must fail")
            self.assertEqual(redirect_server.request_count, 2)

    def test_MCTS_S05_5_kev_client_bridge_thread_safe_without_mutating_timeout(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTS_S05_5",
            "Thread-local client_factory and read-only timeout duck-typed KevClient under 8-thread concurrent barrier",
        )
        creation_lock = threading.Lock()
        created_clients: List[Tuple[int, _FactoryWorkerClient]] = []
        counter = [0]

        def _make_worker_client() -> _FactoryWorkerClient:
            with creation_lock:
                counter[0] += 1
                inst = _FactoryWorkerClient(counter[0])
                created_clients.append((threading.get_ident(), inst))
                return inst

        bridge_factory = KevClientBridge(client_factory=_make_worker_client)
        self.assertIsInstance(bridge_factory, KevClientProtocol)
        factory_barrier = threading.Barrier(8, timeout=2.0)

        def _run_factory_worker(idx: int) -> Tuple[int, float]:
            factory_barrier.wait()
            first = bridge_factory.system_one(
                f"Factory worker state {idx}",
                {"score": {"type": "score"}},
                timeout=0.5 + idx * 0.05,
            )
            second = bridge_factory.system_one(
                f"Factory worker repeat {idx}",
                {"score": {"type": "score"}},
                timeout=0.5 + idx * 0.05,
            )
            return threading.get_ident(), float(first["answers"]["score"]["score"] + second["answers"]["score"]["score"])

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_run_factory_worker, i) for i in range(8)]
            factory_results = [f.result() for f in futures]

        # AC-ASSERT: MCTS_S05_5 KevClientBridge creates per-thread factory instances and calls shared client concurrently without mutating timeout
        self.assertEqual(len(factory_results), 8)
        self.assertEqual(len(created_clients), 8)
        for tid, inst in created_clients:
            self.assertEqual(inst.thread_ids, [tid, tid])

        shared_client = _ReadOnlyTimeoutClient()
        bridge_shared = KevClientBridge(shared_client)
        shared_barrier = threading.Barrier(8, timeout=2.0)

        def _run_shared_worker(idx: int) -> float:
            shared_barrier.wait()
            res = bridge_shared.system_one(
                f"Shared client state {idx}",
                {"score": {"type": "score"}},
                timeout=0.25 + idx * 0.1,
            )
            return float(res["answers"]["score"]["score"])

        with ThreadPoolExecutor(max_workers=8) as pool:
            shared_futures = [pool.submit(_run_shared_worker, i) for i in range(8)]
            shared_scores = [f.result() for f in shared_futures]

        self.assertEqual(shared_scores, [7.5] * 8)
        self.assertEqual(shared_client.timeout, 60.0)
        self.assertEqual(len(shared_client.received_timeouts), 8)

        class _ErrorClient:
            def __init__(self, exc: BaseException) -> None:
                self._exc = exc

            def system_one(
                self,
                state: Any,
                questions: Mapping[str, Mapping[str, Any]],
                *,
                model: Optional[str] = None,
                one_question_per_request: Optional[bool] = None,
            ) -> Dict[str, Any]:
                raise self._exc

        class _CustomResponseError(Exception):
            pass

        with self.assertRaises(ContractViolation):
            KevClientBridge(_ErrorClient(ValueError("bad value"))).system_one(
                "s", {"score": {"type": "score"}}
            )
        with self.assertRaises(ContractViolation):
            KevClientBridge(_ErrorClient(_CustomResponseError("bad resp"))).system_one(
                "s", {"score": {"type": "score"}}
            )
        with self.assertRaises(ContractViolation):
            KevClientBridge(
                _ErrorClient(json.JSONDecodeError("bad", "x", 0))
            ).system_one("s", {"score": {"type": "score"}})
        with self.assertRaises(System1Unavailable):
            KevClientBridge(_ErrorClient(RuntimeError("conn lost"))).system_one(
                "s", {"score": {"type": "score"}}
            )


if __name__ == "__main__":
    unittest.main()
