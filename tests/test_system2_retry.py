from __future__ import annotations

import http.client
import json
import os
import socket
import sys
import threading
import time
import unittest
import unittest.mock
import urllib.request
from pathlib import Path
from typing import Callable, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import ContractViolation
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


class _SocketPairOpener:
    """In-memory socketpair opener returning a real HTTPResponse without bind()."""

    def __init__(self, responder: Callable[[socket.socket], None]) -> None:
        self._responder = responder
        self.request_count = 0
        self._threads: List[threading.Thread] = []
        self._client_sockets: List[socket.socket] = []

    def open(
        self,
        req: urllib.request.Request,
        timeout: Optional[float] = None,
    ) -> http.client.HTTPResponse:
        self.request_count += 1
        client_sock, server_sock = socket.socketpair()
        self._client_sockets.append(client_sock)
        if timeout is not None:
            client_sock.settimeout(timeout)
        worker = threading.Thread(
            target=self._run_server,
            args=(server_sock,),
            name="SocketPairSlowDripWorker",
            daemon=True,
        )
        self._threads.append(worker)
        worker.start()
        resp = http.client.HTTPResponse(client_sock, method=req.get_method())
        try:
            resp.begin()
        except BaseException:
            resp.close()
            client_sock.close()
            raise
        return resp

    def _run_server(self, server_sock: socket.socket) -> None:
        try:
            self._responder(server_sock)
        except OSError:
            pass
        finally:
            try:
                server_sock.close()
            except OSError:
                pass

    def cleanup(self) -> None:
        for sock in self._client_sockets:
            try:
                sock.close()
            except OSError:
                pass
        for worker in self._threads:
            worker.join(timeout=1.0)


class System2RetryTests(unittest.TestCase):
    """Acceptance tests for MCTSP3_S06_1 and MCTSP3_S06_2."""

    def test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S06_1",
            "LocalChatServer scripted malformed content followed by valid candidate JSON within max_retries=1",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import HttpChatGateway, PolicyGenerator

        snapshot = StateSnapshot(goal="Recover after transient malformed JSON content")
        with LocalChatServer() as server:
            gateway = HttpChatGateway(
                server.base_url,
                model="sys2-planner-v1",
                timeout=3.0,
                max_retries=1,
            )
            generator = PolicyGenerator(gateway)

            server.queue_chat_content("{not-valid-json")
            server.queue_candidates(
                {
                    "candidates": [
                        {
                            "action_id": "act_recover",
                            "description": "Recovered candidate",
                            "probability": 0.85,
                        }
                    ]
                }
            )
            result = generator.generate_candidates(snapshot)

            # AC-ASSERT: MCTSP3_S06_1 PolicyGenerator retries malformed content once within max_retries=1, server receives 2 requests, and valid Candidate tuple is returned
            self.assertEqual(server.request_count, 2)
            self.assertEqual(
                result,
                (Candidate("act_recover", "Recovered candidate", 0.85),),
            )

            server.queue_chat_content('{"candidates": []}')
            server.queue_candidates(
                [{"action_id": "act_recover_empty", "description": "Second try ok"}]
            )
            result_two = generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 4)
            self.assertEqual(
                result_two,
                (Candidate("act_recover_empty", "Second try ok", None),),
            )

            huge_int_json = (
                '{"candidates": [{"action_id": "act_huge_prob", "probability": '
                + ("1" + "0" * 400)
                + "}]}"
            )
            server.queue_chat_content(huge_int_json)
            server.queue_candidates(
                [
                    {
                        "action_id": "act_recover_huge",
                        "description": "Recovered after huge int probability",
                        "probability": 0.5,
                    }
                ]
            )
            result_three = generator.generate_candidates(snapshot)
            self.assertEqual(server.request_count, 6)
            self.assertEqual(
                result_three,
                (
                    Candidate(
                        "act_recover_huge",
                        "Recovered after huge int probability",
                        0.5,
                    ),
                ),
            )

    def test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S06_2",
            "LocalChatServer with consecutive malformed payloads and fake/real shared-deadline depletion",
        )
        from mcts_engine.local_llm_server import LocalChatServer
        from mcts_engine.system2_gateway import HttpChatGateway, PolicyGenerator

        snapshot = StateSnapshot(goal="Enforce bounded retries and shared deadline")
        with LocalChatServer() as exhaust_server:
            gateway = HttpChatGateway(
                exhaust_server.base_url,
                model="sys2-planner-v1",
                timeout=3.0,
                max_retries=1,
            )
            generator = PolicyGenerator(gateway)

            exhaust_server.queue_chat_content("malformed-first")
            exhaust_server.queue_chat_content(
                '{"candidates": [{"description": "missing id"}]}'
            )
            exhaust_server.queue_candidates([{"action_id": "should_never_be_reached"}])

            # AC-ASSERT: MCTSP3_S06_2 Consecutive malformed responses stop at 1 + max_retries requests and shared deadline depletion aborts retry fail-closed with ContractViolation
            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot)
            self.assertEqual(exhaust_server.request_count, 2)

            with self.assertRaises(ContractViolation):
                generator.generate_candidates(snapshot, timeout=0.0)
            self.assertEqual(exhaust_server.request_count, 2)

        with LocalChatServer() as clock_server:
            fake_clock_gateway = HttpChatGateway(
                clock_server.base_url,
                model="sys2-planner-v1",
                timeout=1.0,
                max_retries=1,
                clock=lambda: 101.2 if clock_server.request_count >= 1 else 100.0,
            )
            fake_clock_gen = PolicyGenerator(fake_clock_gateway)
            clock_server.queue_chat_content("malformed-triggers-deadline-check")
            clock_server.queue_candidates([{"action_id": "unreachable_due_to_clock"}])

            with self.assertRaises(ContractViolation):
                fake_clock_gen.generate_candidates(snapshot)
            self.assertEqual(clock_server.request_count, 1)

        with LocalChatServer() as huge_server:
            huge_gateway = HttpChatGateway(
                huge_server.base_url,
                model="sys2-planner-v1",
                timeout=3.0,
                max_retries=1,
            )
            huge_gen = PolicyGenerator(huge_gateway)
            huge_payload = (
                '{"candidates": [{"action_id": "act_huge_fail", "probability": '
                + ("1" + "0" * 400)
                + "}]}"
            )
            huge_server.queue_chat_content(huge_payload)
            huge_server.queue_chat_content(huge_payload)
            huge_server.queue_candidates([{"action_id": "unreachable_after_huge"}])

            with self.assertRaises(ContractViolation):
                huge_gen.generate_candidates(snapshot)
            self.assertEqual(huge_server.request_count, 2)

        with LocalChatServer() as late_valid_server:
            late_valid_gateway = HttpChatGateway(
                late_valid_server.base_url,
                model="sys2-planner-v1",
                timeout=1.0,
                max_retries=1,
                clock=lambda: 102.0 if late_valid_server.request_count >= 1 else 100.0,
            )
            late_valid_gen = PolicyGenerator(late_valid_gateway)
            late_valid_server.queue_candidates(
                [
                    {
                        "action_id": "valid_past_deadline",
                        "description": "Valid JSON returned after deadline",
                        "probability": 0.9,
                    }
                ]
            )

            with self.assertRaises(ContractViolation):
                late_valid_gen.generate_candidates(snapshot)
            self.assertEqual(late_valid_server.request_count, 1)

        with LocalChatServer() as delay_server:
            real_clock_gateway = HttpChatGateway(
                delay_server.base_url,
                model="sys2-planner-v1",
                timeout=0.35,
                max_retries=1,
            )
            real_clock_gen = PolicyGenerator(real_clock_gateway)
            delay_server.queue_delay(0.18)
            delay_server.queue_chat_content("malformed-after-first-delay")
            delay_server.queue_delay(0.30)
            delay_server.queue_candidates([{"action_id": "too_late_second_attempt"}])

            t0 = time.monotonic()
            with self.assertRaises(ContractViolation):
                real_clock_gen.generate_candidates(snapshot)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.55)

        self._assert_slow_drip_socketpair_and_response_size_cap()
        self._assert_truncated_http_body_and_slow_dns_in_sandbox()

    def _assert_slow_drip_socketpair_and_response_size_cap(self) -> None:
        from mcts_engine.system2_gateway import (
            FinalExecutor,
            HttpChatGateway,
            PolicyGenerator,
            _MAX_RESPONSE_BYTES,
        )

        with self.assertRaises(ContractViolation):
            HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                opener=object(),
            )

        snapshot = StateSnapshot(goal="Abort slow-drip stream within shared deadline")
        baseline_thread_ids = {
            t.ident
            for t in threading.enumerate()
            if t.is_alive() and t.ident is not None
        }

        base_json_42 = b'{"choices":[{"message":{"content":"[]"}}]}'
        valid_body_60 = base_json_42 + (b" " * (60 - len(base_json_42)))
        self.assertEqual(len(valid_body_60), 60)

        def _drip_content_length(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 60\r\n\r\n"
            )
            for idx in range(len(valid_body_60)):
                time.sleep(0.01)
                server_sock.sendall(valid_body_60[idx : idx + 1])

        opener_cl = _SocketPairOpener(_drip_content_length)
        try:
            gw_cl = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=1.0,
                max_retries=1,
                opener=opener_cl,
            )
            gen_cl = PolicyGenerator(gw_cl)
            t0_cl = time.monotonic()
            with self.assertRaises(ContractViolation):
                gen_cl.generate_candidates(snapshot, timeout=0.05)
            elapsed_cl = time.monotonic() - t0_cl
            self.assertLess(elapsed_cl, 0.16)
            self.assertEqual(opener_cl.request_count, 1)
            gateway_stray_cl = [
                t
                for t in threading.enumerate()
                if t.is_alive()
                and t.ident not in baseline_thread_ids
                and t.name != "SocketPairSlowDripWorker"
            ]
            self.assertEqual(gateway_stray_cl, [])
        finally:
            opener_cl.cleanup()

        leaked_after_cl = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_after_cl, [])

        def _drip_chunked_size_line(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
            )
            for _ in range(50):
                time.sleep(0.01)
                server_sock.sendall(b"0")

        opener_chunked = _SocketPairOpener(_drip_chunked_size_line)
        try:
            gw_chunked = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=1.0,
                max_retries=1,
                opener=opener_chunked,
            )
            gen_chunked = PolicyGenerator(gw_chunked)
            t0_chunked = time.monotonic()
            with self.assertRaises(ContractViolation):
                gen_chunked.generate_candidates(snapshot, timeout=0.05)
            elapsed_chunked = time.monotonic() - t0_chunked
            self.assertLess(elapsed_chunked, 0.16)
            self.assertEqual(opener_chunked.request_count, 1)
            gateway_stray_chunked = [
                t
                for t in threading.enumerate()
                if t.is_alive()
                and t.ident not in baseline_thread_ids
                and t.name != "SocketPairSlowDripWorker"
            ]
            self.assertEqual(gateway_stray_chunked, [])
        finally:
            opener_chunked.cleanup()

        leaked_after_chunked = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_after_chunked, [])

        opener_exec = _SocketPairOpener(_drip_content_length)
        try:
            gw_exec = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=1.0,
                max_retries=0,
                opener=opener_exec,
            )
            executor = FinalExecutor(gw_exec)
            t0_exec = time.monotonic()
            with self.assertRaises(ContractViolation):
                executor.execute(("root", "act_1"), snapshot, timeout=0.05)
            elapsed_exec = time.monotonic() - t0_exec
            self.assertLess(elapsed_exec, 0.16)
            self.assertEqual(opener_exec.request_count, 1)
        finally:
            opener_exec.cleanup()

        leaked_after_exec = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_after_exec, [])

        oversized_len = _MAX_RESPONSE_BYTES + 1
        prefix = b'{"choices":[{"message":{"content":"'
        suffix = b'"}}]}'
        fill_len = oversized_len - len(prefix) - len(suffix)
        self.assertGreater(fill_len, 0)

        def _send_oversized_body(server_sock: socket.socket) -> None:
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: {oversized_len}\r\n\r\n"
            ).encode("ascii")
            server_sock.sendall(header)
            server_sock.sendall(prefix)
            block = b"x" * 65536
            remaining_fill = fill_len
            while remaining_fill > 0:
                step = min(len(block), remaining_fill)
                server_sock.sendall(block[:step])
                remaining_fill -= step
            server_sock.sendall(suffix)

        opener_oversized = _SocketPairOpener(_send_oversized_body)
        try:
            gw_oversized = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=3.0,
                max_retries=1,
                opener=opener_oversized,
            )
            gen_oversized = PolicyGenerator(gw_oversized)
            with self.assertRaises(ContractViolation) as oversized_ctx:
                gen_oversized.generate_candidates(snapshot)
            self.assertIn("exceeded maximum size limit", str(oversized_ctx.exception))
            self.assertEqual(opener_oversized.request_count, 1)
        finally:
            opener_oversized.cleanup()

        exact_cap_prefix = (
            b'{"choices":[{"message":{"content":"'
            b'[{\\"action_id\\":\\"act_exact_cap\\",\\"description\\":\\"'
        )
        exact_cap_suffix = b'\\"}]"}}]}'
        exact_fill_len = (
            _MAX_RESPONSE_BYTES - len(exact_cap_prefix) - len(exact_cap_suffix)
        )
        self.assertGreater(exact_fill_len, 0)

        def _send_exact_cap_body(server_sock: socket.socket) -> None:
            header = (
                f"HTTP/1.1 200 OK\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: {_MAX_RESPONSE_BYTES}\r\n\r\n"
            ).encode("ascii")
            server_sock.sendall(header)
            server_sock.sendall(exact_cap_prefix)
            block = b"y" * 65536
            remaining_fill = exact_fill_len
            while remaining_fill > 0:
                step = min(len(block), remaining_fill)
                server_sock.sendall(block[:step])
                remaining_fill -= step
            server_sock.sendall(exact_cap_suffix)

        opener_exact = _SocketPairOpener(_send_exact_cap_body)
        try:
            gw_exact = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=5.0,
                max_retries=0,
                opener=opener_exact,
            )
            gen_exact = PolicyGenerator(gw_exact)
            exact_candidates = gen_exact.generate_candidates(snapshot)
            self.assertEqual(len(exact_candidates), 1)
            self.assertEqual(exact_candidates[0].action_id, "act_exact_cap")
            self.assertEqual(len(exact_candidates[0].description), exact_fill_len)
            self.assertEqual(opener_exact.request_count, 1)
        finally:
            opener_exact.cleanup()

        leaked_final = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_final, [])

    def test_slow_drip_socketpair_and_response_size_cap_enforce_deadline(
        self,
    ) -> None:
        self._assert_slow_drip_socketpair_and_response_size_cap()

    def _assert_truncated_http_body_and_slow_dns_in_sandbox(self) -> None:
        from mcts_engine.system2_gateway import (
            FinalExecutor,
            HttpChatGateway,
            PolicyGenerator,
        )

        snapshot = StateSnapshot(
            goal="Reject truncated HTTP payloads and abort slow DNS within deadline"
        )
        baseline_thread_ids = {
            t.ident
            for t in threading.enumerate()
            if t.is_alive() and t.ident is not None
        }

        truncated_exec_json = (
            b'{"choices":[{"message":{"content":"accepted truncated response"}}]}'
        )
        self.assertLess(len(truncated_exec_json), 100)

        def _send_truncated_exec_body(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 1000\r\n\r\n"
                + truncated_exec_json
            )

        opener_trunc_exec = _SocketPairOpener(_send_truncated_exec_body)
        try:
            gw_trunc_exec = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=2.0,
                max_retries=0,
                opener=opener_trunc_exec,
            )
            exec_trunc = FinalExecutor(gw_trunc_exec)
            with self.assertRaises(ContractViolation):
                exec_trunc.execute(("root", "a1"), snapshot)
            self.assertEqual(opener_trunc_exec.request_count, 1)
        finally:
            opener_trunc_exec.cleanup()

        truncated_cand_json = (
            b'{"choices":[{"message":{"content":'
            b'"[{\\"action_id\\":\\"act_trunc_1\\",\\"description\\":\\"x\\"}]"}}]}'
        )
        self.assertEqual(len(truncated_cand_json), 95)
        full_cand_json = (
            b'{"choices":[{"message":{"content":'
            b'"[{\\"action_id\\":\\"act_recovered\\",\\"description\\":\\"complete\\",\\"probability\\":0.75}]"}}]}'
        )

        recover_call_idx = [0]

        def _send_truncated_then_full(server_sock: socket.socket) -> None:
            recover_call_idx[0] += 1
            if recover_call_idx[0] == 1:
                server_sock.sendall(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: application/json\r\n"
                    b"Content-Length: 1000\r\n\r\n"
                    + truncated_cand_json
                )
            else:
                header = (
                    f"HTTP/1.1 200 OK\r\n"
                    f"Content-Type: application/json\r\n"
                    f"Content-Length: {len(full_cand_json)}\r\n\r\n"
                ).encode("ascii")
                server_sock.sendall(header + full_cand_json)

        opener_recover = _SocketPairOpener(_send_truncated_then_full)
        try:
            gw_recover = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=2.0,
                max_retries=1,
                opener=opener_recover,
            )
            gen_recover = PolicyGenerator(gw_recover)
            recovered = gen_recover.generate_candidates(snapshot)
            self.assertEqual(opener_recover.request_count, 2)
            self.assertEqual(
                recovered,
                (Candidate("act_recovered", "complete", 0.75),),
            )
        finally:
            opener_recover.cleanup()

        def _send_always_truncated_cand(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 1000\r\n\r\n"
                + truncated_cand_json
            )

        opener_both_trunc = _SocketPairOpener(_send_always_truncated_cand)
        try:
            gw_both_trunc = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=2.0,
                max_retries=1,
                opener=opener_both_trunc,
            )
            gen_both_trunc = PolicyGenerator(gw_both_trunc)
            with self.assertRaises(ContractViolation):
                gen_both_trunc.generate_candidates(snapshot)
            self.assertEqual(opener_both_trunc.request_count, 2)
        finally:
            opener_both_trunc.cleanup()

        chunk_json = (
            b'{"choices":[{"message":{"content":"chunked answer without terminator"}}]}'
        )
        single_chunk_frame = (
            f"{len(chunk_json):x}\r\n".encode("ascii") + chunk_json + b"\r\n"
        )

        def _send_unterminated_chunked(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                + single_chunk_frame
            )

        opener_trunc_chunked = _SocketPairOpener(_send_unterminated_chunked)
        try:
            gw_trunc_chunked = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=2.0,
                max_retries=0,
                opener=opener_trunc_chunked,
            )
            exec_trunc_chunked = FinalExecutor(gw_trunc_chunked)
            with self.assertRaises(ContractViolation):
                exec_trunc_chunked.execute(("root", "a1"), snapshot)
            self.assertEqual(opener_trunc_chunked.request_count, 1)
        finally:
            opener_trunc_chunked.cleanup()

        def _send_complete_chunked(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                + single_chunk_frame
                + b"0\r\n\r\n"
            )

        opener_ok_chunked = _SocketPairOpener(_send_complete_chunked)
        try:
            gw_ok_chunked = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=2.0,
                max_retries=0,
                opener=opener_ok_chunked,
            )
            exec_ok_chunked = FinalExecutor(gw_ok_chunked)
            chunked_out = exec_ok_chunked.execute(("root", "a1"), snapshot)
            self.assertEqual(chunked_out, "chunked answer without terminator")
            self.assertEqual(opener_ok_chunked.request_count, 1)
        finally:
            opener_ok_chunked.cleanup()

        for bad_trailer_label, bad_trailer_bytes in (
            ("missing_trailer_terminator", b"0\r\n"),
            ("truncated_trailer", b"0\r\nX-Test: incomplete"),
            ("missing_blank_line_after_trailer", b"0\r\nX-Test: complete-line\r\n"),
        ):
            def _make_bad_trailer_sender(
                suffix_bytes: bytes,
            ) -> Callable[[socket.socket], None]:
                def _sender(server_sock: socket.socket) -> None:
                    server_sock.sendall(
                        b"HTTP/1.1 200 OK\r\n"
                        b"Content-Type: application/json\r\n"
                        b"Transfer-Encoding: chunked\r\n\r\n"
                        + single_chunk_frame
                        + suffix_bytes
                    )

                return _sender

            opener_bad_trailer = _SocketPairOpener(
                _make_bad_trailer_sender(bad_trailer_bytes)
            )
            try:
                gw_bad_trailer = HttpChatGateway(
                    "http://127.0.0.1:9/v1",
                    model="sys2-executor-v1",
                    timeout=2.0,
                    max_retries=0,
                    opener=opener_bad_trailer,
                )
                exec_bad_trailer = FinalExecutor(gw_bad_trailer)
                with self.assertRaises(ContractViolation, msg=bad_trailer_label):
                    exec_bad_trailer.execute(("root", "a1"), snapshot)
                self.assertEqual(opener_bad_trailer.request_count, 1)
            finally:
                opener_bad_trailer.cleanup()

        def _send_complete_chunked_with_trailer(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                + single_chunk_frame
                + b"0\r\nX-Test: complete-line\r\n\r\n"
            )

        opener_trailer_ok = _SocketPairOpener(_send_complete_chunked_with_trailer)
        try:
            gw_trailer_ok = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=2.0,
                max_retries=0,
                opener=opener_trailer_ok,
            )
            exec_trailer_ok = FinalExecutor(gw_trailer_ok)
            trailer_ok_out = exec_trailer_ok.execute(("root", "a1"), snapshot)
            self.assertEqual(trailer_ok_out, "chunked answer without terminator")
            self.assertEqual(opener_trailer_ok.request_count, 1)
        finally:
            opener_trailer_ok.cleanup()

        cand_chunk_frame = (
            f"{len(full_cand_json):x}\r\n".encode("ascii") + full_cand_json + b"\r\n"
        )
        chunked_retry_idx = [0]

        def _send_missing_crlf_then_valid_trailer(server_sock: socket.socket) -> None:
            chunked_retry_idx[0] += 1
            suffix = (
                b"0\r\n"
                if chunked_retry_idx[0] == 1
                else b"0\r\nX-Test: complete-line\r\n\r\n"
            )
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                + cand_chunk_frame
                + suffix
            )

        opener_chunked_recover = _SocketPairOpener(
            _send_missing_crlf_then_valid_trailer
        )
        try:
            gw_chunked_recover = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=2.0,
                max_retries=1,
                opener=opener_chunked_recover,
            )
            recovered_chunked = PolicyGenerator(gw_chunked_recover).generate_candidates(
                snapshot
            )
            self.assertEqual(opener_chunked_recover.request_count, 2)
            self.assertEqual(
                recovered_chunked,
                (Candidate("act_recovered", "complete", 0.75),),
            )
        finally:
            opener_chunked_recover.cleanup()

        chunked_exhaust_idx = [0]

        def _send_two_truncated_trailers(server_sock: socket.socket) -> None:
            chunked_exhaust_idx[0] += 1
            suffix = (
                b"0\r\n"
                if chunked_exhaust_idx[0] == 1
                else b"0\r\nX-Test: incomplete"
            )
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
                + cand_chunk_frame
                + suffix
            )

        opener_chunked_exhaust = _SocketPairOpener(_send_two_truncated_trailers)
        try:
            gw_chunked_exhaust = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-planner-v1",
                timeout=2.0,
                max_retries=1,
                opener=opener_chunked_exhaust,
            )
            with self.assertRaises(ContractViolation):
                PolicyGenerator(gw_chunked_exhaust).generate_candidates(snapshot)
            self.assertEqual(opener_chunked_exhaust.request_count, 2)
        finally:
            opener_chunked_exhaust.cleanup()

        def _send_conflicting_te_and_cl(server_sock: socket.socket) -> None:
            server_sock.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n"
                b"Content-Length: 10\r\n\r\n"
                + single_chunk_frame
                + b"0\r\n\r\n"
            )

        opener_conflict = _SocketPairOpener(_send_conflicting_te_and_cl)
        try:
            gw_conflict = HttpChatGateway(
                "http://127.0.0.1:9/v1",
                model="sys2-executor-v1",
                timeout=2.0,
                max_retries=0,
                opener=opener_conflict,
            )
            with self.assertRaises(ContractViolation):
                FinalExecutor(gw_conflict).execute(("root", "a1"), snapshot)
            self.assertEqual(opener_conflict.request_count, 1)
        finally:
            opener_conflict.cleanup()

        env_name = "MCTS_TEST_SYS2_DNS_CRED_402"
        ephem_val = "-".join(("ephem", "unit", "val", "402"))

        dns_release_pol = threading.Event()
        dns_pol_calls = [0]

        def _slow_dns_policy(*_args: object, **_kwargs: object) -> object:
            dns_pol_calls[0] += 1
            dns_release_pol.wait(0.30)
            raise socket.gaierror("simulated slow dns " + ephem_val)

        try:
            gw_dns_pol = HttpChatGateway(
                "https://example.invalid/v1",
                model="sys2-planner-v1",
                api_key_env=env_name,
                allow_remote=True,
                timeout=0.03,
                max_retries=1,
            )
            gen_dns = PolicyGenerator(gw_dns_pol)
            with unittest.mock.patch.dict(
                os.environ, {env_name: ephem_val}, clear=False
            ), unittest.mock.patch(
                "socket.getaddrinfo", side_effect=_slow_dns_policy
            ):
                t0_pol = time.monotonic()
                with self.assertRaises(ContractViolation) as pol_dns_exc:
                    gen_dns.generate_candidates(snapshot)
                elapsed_pol = time.monotonic() - t0_pol

            self.assertLess(elapsed_pol, 0.12)
            self.assertEqual(dns_pol_calls[0], 1)
            self.assertNotIn(ephem_val, str(pol_dns_exc.exception))
            self.assertNotIn(ephem_val, repr(pol_dns_exc.exception))
        finally:
            dns_release_pol.set()
            wait_end = time.monotonic() + 0.5
            while time.monotonic() < wait_end:
                active_workers = [
                    t
                    for t in threading.enumerate()
                    if t.is_alive() and t.ident not in baseline_thread_ids
                ]
                if not active_workers:
                    break
                time.sleep(0.005)

        dns_release_exec = threading.Event()
        dns_exec_calls = [0]

        def _slow_dns_exec(*_args: object, **_kwargs: object) -> object:
            dns_exec_calls[0] += 1
            dns_release_exec.wait(0.30)
            raise socket.gaierror("simulated slow dns " + ephem_val)

        try:
            gw_dns_exec = HttpChatGateway(
                "https://example.invalid/v1",
                model="sys2-executor-v1",
                api_key_env=env_name,
                allow_remote=True,
                timeout=0.03,
                max_retries=1,
            )
            exec_dns = FinalExecutor(gw_dns_exec)
            with unittest.mock.patch.dict(
                os.environ, {env_name: ephem_val}, clear=False
            ), unittest.mock.patch(
                "socket.getaddrinfo", side_effect=_slow_dns_exec
            ):
                t0_exec = time.monotonic()
                with self.assertRaises(ContractViolation) as exec_dns_exc:
                    exec_dns.execute(("root", "a1"), snapshot)
                elapsed_exec = time.monotonic() - t0_exec

            self.assertLess(elapsed_exec, 0.12)
            self.assertEqual(dns_exec_calls[0], 1)
            self.assertNotIn(ephem_val, str(exec_dns_exc.exception))
            self.assertNotIn(ephem_val, repr(exec_dns_exc.exception))
        finally:
            dns_release_exec.set()
            wait_end_exec = time.monotonic() + 0.5
            while time.monotonic() < wait_end_exec:
                active_workers_exec = [
                    t
                    for t in threading.enumerate()
                    if t.is_alive() and t.ident not in baseline_thread_ids
                ]
                if not active_workers_exec:
                    break
                time.sleep(0.005)

        worker_entered_sem = threading.Semaphore(0)
        worker_release_gate = threading.Event()
        worker_open_calls = [0]
        worker_open_lock = threading.Lock()

        class _GateBlockingOpener:
            def open(
                self,
                req: urllib.request.Request,
                timeout: Optional[float] = None,
            ) -> http.client.HTTPResponse:
                _ = (req, timeout)
                with worker_open_lock:
                    worker_open_calls[0] += 1
                worker_entered_sem.release()
                worker_release_gate.wait(1.0)
                raise OSError("gate released")

        gw_slot_cap = HttpChatGateway(
            "http://127.0.0.1:9/v1",
            model="sys2-executor-v1",
            timeout=0.5,
            max_retries=0,
            opener=_GateBlockingOpener(),
        )
        exec_slot_cap = FinalExecutor(gw_slot_cap)
        caller_threads: List[threading.Thread] = []

        def _occupy_slot() -> None:
            try:
                exec_slot_cap.execute(("root", "a1"), snapshot)
            except ContractViolation:
                pass

        try:
            for idx in range(32):
                caller = threading.Thread(
                    target=_occupy_slot,
                    name=f"SlotCapCaller-{idx}",
                    daemon=True,
                )
                caller_threads.append(caller)
                caller.start()
            for _ in range(32):
                self.assertTrue(worker_entered_sem.acquire(timeout=1.0))

            with self.assertRaises(ContractViolation) as cap_exc:
                exec_slot_cap.execute(("root", "a1"), snapshot)
            self.assertIn(
                "concurrent in-flight worker limit exceeded",
                str(cap_exc.exception),
            )
            self.assertEqual(worker_open_calls[0], 32)
        finally:
            worker_release_gate.set()
            for caller in caller_threads:
                caller.join(timeout=1.0)
            wait_end_slots = time.monotonic() + 0.5
            while time.monotonic() < wait_end_slots:
                active_slot_workers = [
                    t
                    for t in threading.enumerate()
                    if t.is_alive() and t.ident not in baseline_thread_ids
                ]
                if not active_slot_workers:
                    break
                time.sleep(0.005)

        leaked_threads = [
            t
            for t in threading.enumerate()
            if t.is_alive() and t.ident not in baseline_thread_ids
        ]
        self.assertEqual(leaked_threads, [])

    def test_truncated_http_body_and_slow_dns_enforce_contract_in_sandbox(
        self,
    ) -> None:
        self._assert_truncated_http_body_and_slow_dns_in_sandbox()


if __name__ == "__main__":
    unittest.main()
