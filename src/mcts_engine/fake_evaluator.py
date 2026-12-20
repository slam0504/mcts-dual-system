from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Mapping, Optional, Tuple

from mcts_engine.errors import ContractViolation


@dataclass(frozen=True)
class _QueuedEntry:
    kind: str
    payload: Any
    model: Optional[str] = None
    latency_ms: float = 0.0


def _infer_primitive(questions: Mapping[str, Mapping[str, Any]]) -> str:
    qtypes = {
        str(qspec.get("type"))
        for qspec in questions.values()
        if isinstance(qspec, Mapping) and qspec.get("type") is not None
    }
    if len(qtypes) == 1:
        only_type = next(iter(qtypes))
        if only_type in ("choice", "noul", "score"):
            return only_type
    return "unknown"


class FakeFastEvaluator:
    """Thread-safe offline deterministic Fast Evaluator implementing KevClientProtocol."""

    def __init__(
        self,
        *,
        model: str = "kev-4b",
        one_question_per_request: bool = True,
    ) -> None:
        self.model = model
        self.one_question_per_request = bool(one_question_per_request)
        self._lock = threading.Lock()
        self._queue: Deque[_QueuedEntry] = deque()
        self._calls: List[Dict[str, Any]] = []

    @property
    def calls(self) -> List[Dict[str, Any]]:
        """Return a thread-safe shallow snapshot of recorded system_one calls."""
        with self._lock:
            return [dict(item) for item in self._calls]

    def clear_queue(self) -> None:
        """Clear all pending scripted responses or exceptions."""
        with self._lock:
            self._queue.clear()

    def queue_choice(
        self,
        probabilities: Mapping[str, Any],
        *,
        model: Optional[str] = None,
        latency_ms: float = 12.0,
    ) -> None:
        """Queue a scripted Choice probability map for the next choice call."""
        with self._lock:
            self._queue.append(
                _QueuedEntry(
                    kind="choice",
                    payload=dict(probabilities),
                    model=model,
                    latency_ms=float(latency_ms),
                )
            )

    def queue_noul(
        self,
        viability: Any,
        goal_completion: Any,
        *,
        model: Optional[str] = None,
        latency_ms: float = 15.0,
    ) -> None:
        """Queue scripted Noul (viability, goal_completion) values for the next noul call."""
        with self._lock:
            self._queue.append(
                _QueuedEntry(
                    kind="noul",
                    payload=(viability, goal_completion),
                    model=model,
                    latency_ms=float(latency_ms),
                )
            )

    def queue_score(
        self,
        score: Any,
        *,
        model: Optional[str] = None,
        latency_ms: float = 10.0,
    ) -> None:
        """Queue a scripted Score value for the next score call."""
        with self._lock:
            self._queue.append(
                _QueuedEntry(
                    kind="score",
                    payload=score,
                    model=model,
                    latency_ms=float(latency_ms),
                )
            )

    def queue_raw_response(self, raw_response: Any) -> None:
        """Queue a raw response object (including malformed payloads) for the next call."""
        with self._lock:
            self._queue.append(_QueuedEntry(kind="raw", payload=raw_response))

    def queue_exception(self, exc: BaseException) -> None:
        """Queue an exception to be raised on the next system_one call."""
        with self._lock:
            self._queue.append(_QueuedEntry(kind="exc", payload=exc))

    def _pop_matching_entry(self, primitive: str) -> Optional[_QueuedEntry]:
        for idx, entry in enumerate(self._queue):
            if entry.kind in ("raw", "exc", primitive):
                del self._queue[idx]
                return entry
        return None

    def system_one(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        *,
        model: Optional[str] = None,
        one_question_per_request: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Return scripted or deterministic offline System 1 answers."""
        if not isinstance(questions, Mapping) or not questions:
            raise ContractViolation("questions must be a non-empty mapping")

        used_model = self.model if model is None else model
        use_per_row = (
            self.one_question_per_request
            if one_question_per_request is None
            else bool(one_question_per_request)
        )
        primitive = _infer_primitive(questions)

        with self._lock:
            self._calls.append(
                {
                    "state": state,
                    "questions": {
                        qid: dict(qspec) for qid, qspec in questions.items()
                    },
                    "model": used_model,
                    "one_question_per_request": use_per_row,
                }
            )
            entry = self._pop_matching_entry(primitive)

        if entry is not None:
            if entry.kind == "exc":
                raise entry.payload
            if entry.kind == "raw":
                if isinstance(entry.payload, Mapping):
                    return dict(entry.payload)
                return entry.payload

        answers: Dict[str, Dict[str, Any]] = {}
        resp_model = (
            entry.model
            if entry is not None and entry.model is not None
            else used_model
        )
        latency_ms = self._build_answers(questions, entry, answers)

        return {
            "model": resp_model,
            "backend": "fake-fast-evaluator",
            "isolation_mode": (
                "one_question_per_request"
                if use_per_row
                else "server_packed_rows_batch"
            ),
            "request_count": len(questions) if use_per_row else 1,
            "answers": answers,
            "latency_ms": latency_ms,
        }

    def _build_answers(
        self,
        questions: Mapping[str, Mapping[str, Any]],
        entry: Optional[_QueuedEntry],
        answers: Dict[str, Dict[str, Any]],
    ) -> float:
        default_latencies: Dict[str, float] = {
            "choice": 12.0,
            "noul": 15.0,
            "score": 10.0,
        }
        latency_ms = 10.0

        for qid, qspec in questions.items():
            qtype = qspec.get("type")
            if qtype == "choice":
                if entry is not None and entry.kind == "choice":
                    probs_map: Dict[str, Any] = dict(entry.payload)
                    latency_ms = entry.latency_ms
                else:
                    criteria = qspec.get("criteria")
                    keys = (
                        list(criteria.keys())
                        if isinstance(criteria, Mapping)
                        else []
                    )
                    probs_map = _default_choice_probs(keys)
                    latency_ms = default_latencies["choice"]
                top_choice = next(iter(probs_map), "")
                answers[qid] = {
                    "question_id": qid,
                    "type": "choice",
                    "choice": top_choice,
                    "probabilities": probs_map,
                }
            elif qtype == "noul":
                if entry is not None and entry.kind == "noul":
                    v_val, g_val = entry.payload
                    latency_ms = entry.latency_ms
                else:
                    v_val, g_val = 0.90, 0.20
                    latency_ms = default_latencies["noul"]
                noul_val = g_val if qid == "goal_completion" else v_val
                answers[qid] = {
                    "question_id": qid,
                    "type": "noul",
                    "noul": noul_val,
                }
            elif qtype == "score":
                if entry is not None and entry.kind == "score":
                    score_val = entry.payload
                    latency_ms = entry.latency_ms
                else:
                    score_val = 6.5
                    latency_ms = default_latencies["score"]
                answers[qid] = {
                    "question_id": qid,
                    "type": "score",
                    "score": score_val,
                }
            else:
                raise ContractViolation(f"Unsupported question type: {qtype!r}")
        return latency_ms


def _default_choice_probs(candidate_ids: List[str]) -> Dict[str, float]:
    count = len(candidate_ids)
    if count == 0:
        return {}
    weights = [float(count - idx) for idx in range(count)]
    total = sum(weights)
    return {
        cid: round(weight / total, 6)
        for cid, weight in zip(candidate_ids, weights)
    }
