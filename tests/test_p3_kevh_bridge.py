from __future__ import annotations

import importlib
import json
import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.errors import ContractViolation
from mcts_engine.kevh_bridge import (
    KevhRedlineGuard,
    RedlineCheckResult,
    run_with_redline_guard,
)
from tests import helpers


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


class _KevhImportEnvironment:
    """Deterministic guard restoring sys.path, sys.meta_path, and sys.modules['kevh*']."""

    def __init__(
        self,
        *,
        prepend_sys_path: Optional[Path] = None,
        block_top_level_kevh: bool = False,
        inject_modules: Optional[Dict[str, types.ModuleType]] = None,
    ) -> None:
        self._prepend_sys_path = prepend_sys_path
        self._block_top_level_kevh = block_top_level_kevh
        self._inject_modules = inject_modules
        self._orig_sys_path: List[str] = []
        self._orig_meta_path: List[Any] = []
        self._saved_kevh_modules: Dict[str, Any] = {}

    def __enter__(self) -> _KevhImportEnvironment:
        self._orig_sys_path = list(sys.path)
        self._orig_meta_path = list(sys.meta_path)
        self._saved_kevh_modules = {
            name: mod
            for name, mod in sys.modules.items()
            if name == "kevh" or name.startswith("kevh.")
        }
        for name in list(self._saved_kevh_modules.keys()):
            del sys.modules[name]

        if self._prepend_sys_path is not None:
            sys.path.insert(0, str(self._prepend_sys_path))

        if self._block_top_level_kevh:
            delegated_finders = list(self._orig_meta_path)

            class _TopLevelKevhBlocker:
                def find_spec(
                    self,
                    fullname: str,
                    path: Optional[Sequence[str]] = None,
                    target: Optional[types.ModuleType] = None,
                ) -> Any:
                    if fullname == "kevh" or fullname.startswith("kevh."):
                        return None
                    for finder in delegated_finders:
                        find_spec = getattr(finder, "find_spec", None)
                        if callable(find_spec):
                            spec = find_spec(fullname, path, target)
                            if spec is not None:
                                return spec
                    return None

            sys.meta_path[:] = [_TopLevelKevhBlocker()]

        if self._inject_modules is not None:
            for name, mod in self._inject_modules.items():
                sys.modules[name] = mod

        importlib.invalidate_caches()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        for name in list(sys.modules.keys()):
            if name == "kevh" or name.startswith("kevh."):
                del sys.modules[name]
        for name, mod in self._saved_kevh_modules.items():
            sys.modules[name] = mod
        sys.path[:] = self._orig_sys_path
        sys.meta_path[:] = self._orig_meta_path
        importlib.invalidate_caches()


def _write_fake_kevh_registry(
    root_dir: Path,
    entries: Dict[str, Dict[str, Any]],
    filename: str = "nodes.json",
) -> Path:
    root_dir.mkdir(parents=True, exist_ok=True)
    reg_file = root_dir / filename
    reg_file.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return reg_file


def _write_valid_fake_kevh_package(site_dir: Path) -> Path:
    pkg_dir = site_dir / "kevh"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text(
        "from __future__ import annotations\n",
        encoding="utf-8",
    )
    redline_code = "\n".join(
        [
            "from __future__ import annotations",
            "",
            "import json",
            "from pathlib import Path",
            "from typing import Any, Dict, List, Optional, Tuple, Union",
            "",
            "CALL_LOG: List[Tuple[str, Optional[Path], Optional[Path]]] = []",
            "",
            "",
            "class RedlineViolation(ValueError):",
            '    """Fake redline violation mirroring kevh.redline.RedlineViolation."""',
            "",
            "",
            "def assert_l1(",
            "    node_id: str,",
            "    path: Optional[Union[Path, str]] = None,",
            "    *,",
            "    repo_root: Optional[Union[Path, str]] = None,",
            ") -> Dict[str, Any]:",
            "    resolved_path = Path(path).resolve() if path is not None else None",
            "    resolved_root = Path(repo_root).resolve() if repo_root is not None else None",
            "    CALL_LOG.append((node_id, resolved_path, resolved_root))",
            "    if resolved_root is None:",
            '        raise RedlineViolation("explicit repo_root is required")',
            '    if (resolved_root / "pyproject.toml").exists():',
            '        raise RedlineViolation("misidentified host repository as kevh root")',
            '    target_file = resolved_path if resolved_path is not None else (resolved_root / "nodes.json")',
            "    if not target_file.is_file():",
            '        raise RedlineViolation(f"missing node registry: {target_file}")',
            '    data = json.loads(target_file.read_text(encoding="utf-8"))',
            "    if node_id not in data:",
            '        raise RedlineViolation(f"unknown node_id: {node_id}")',
            "    entry = dict(data[node_id])",
            '    if entry.get("tier") != "L1":',
            '        raise RedlineViolation(f"node {node_id} tier {entry.get(\'tier\')!r} is not L1")',
            "    return entry",
            "",
        ]
    )
    (pkg_dir / "redline.py").write_text(redline_code, encoding="utf-8")
    return pkg_dir


class KevhBridgeTests(unittest.TestCase):
    """Acceptance and sandbox tests for MCTSP3_S14_1 and MCTSP3_S14_2."""

    def test_MCTSP3_S14_1_guard_loads_kevh_redline_with_explicit_repo_root_and_maps_violations(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S14_1",
            "fake kevh package in .scratch/ injected via sys.path with L0, L1, L2 WF-09 node registry",
        )
        scratch = helpers.make_scratch_dir(prefix="kevh-s14-1-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        site_dir = scratch / "site"
        kevh_root = scratch / "kevh_repo"
        _write_valid_fake_kevh_package(site_dir)
        _write_fake_kevh_registry(
            kevh_root,
            {
                "L1-MCTS-01": {"node_id": "L1-MCTS-01", "tier": "L1", "owner": "mcts"},
                "L0-AUTH-01": {"node_id": "L0-AUTH-01", "tier": "L0", "owner": "core"},
                "WF-09": {"node_id": "WF-09", "tier": "L2", "owner": "workflow"},
            },
        )
        alt_registry = _write_fake_kevh_registry(
            scratch / "alt_reg",
            {
                "L1-ALT-01": {"node_id": "L1-ALT-01", "tier": "L1", "owner": "alt"},
                "L1-MCTS-01": {"node_id": "L1-MCTS-01", "tier": "L0", "owner": "override"},
            },
            filename="custom_nodes.json",
        )

        with self.assertRaises(ContractViolation):
            KevhRedlineGuard(allow_unavailable="yes")  # type: ignore[arg-type]
        with self.assertRaises(ContractViolation):
            KevhRedlineGuard(repo_root="")
        with self.assertRaises(ContractViolation):
            KevhRedlineGuard(repo_root=scratch / "missing-repo-root")
        with self.assertRaises(ContractViolation):
            KevhRedlineGuard(repo_root=kevh_root, registry_path=kevh_root)

        with _KevhImportEnvironment(prepend_sys_path=site_dir):
            guard = KevhRedlineGuard(repo_root=kevh_root)
            result = guard.check_node("L1-MCTS-01")
            redline_mod = importlib.import_module("kevh.redline")

            # AC-ASSERT: MCTSP3_S14_1 KevhRedlineGuard passes L1 node with explicit repo_root and translates L0, L2 WF-09, unknown, and blank nodes to ContractViolation
            self.assertIsInstance(result, RedlineCheckResult)
            self.assertTrue(result.kevh_available)
            self.assertTrue(result.enforced)
            self.assertEqual(result.node_id, "L1-MCTS-01")
            self.assertEqual(
                result.node_entry,
                {"node_id": "L1-MCTS-01", "tier": "L1", "owner": "mcts"},
            )
            self.assertEqual(guard.assert_l1("L1-MCTS-01"), result)
            self.assertEqual(len(redline_mod.CALL_LOG), 2)
            self.assertEqual(redline_mod.CALL_LOG[-1][0], "L1-MCTS-01")
            self.assertIsNone(redline_mod.CALL_LOG[-1][1])
            self.assertEqual(redline_mod.CALL_LOG[-1][2], kevh_root.resolve())

            for blocked_node in ("L0-AUTH-01", "WF-09", "UNKNOWN-999", "", "   ", " L1-MCTS-01 "):
                with self.assertRaises(ContractViolation):
                    guard.check_node(blocked_node)

            alt_guard = KevhRedlineGuard(repo_root=kevh_root, registry_path=alt_registry)
            alt_res = alt_guard.check_node("L1-ALT-01")
            self.assertTrue(alt_res.enforced)
            self.assertEqual(redline_mod.CALL_LOG[-1][1], alt_registry.resolve())
            self.assertEqual(redline_mod.CALL_LOG[-1][2], kevh_root.resolve())
            with self.assertRaises(ContractViolation):
                alt_guard.check_node("L1-MCTS-01")

            ambiguous_guard = KevhRedlineGuard(repo_root=None, allow_unavailable=True)
            with self.assertRaises(ContractViolation):
                ambiguous_guard.check_node("L1-MCTS-01")

    def test_MCTSP3_S14_2_distinguishes_missing_top_level_kevh_from_broken_internal_imports(
        self,
    ) -> None:
        _record_source(
            self,
            "MCTSP3_S14_2",
            "meta_path blocker for missing top-level kevh and four broken fake kevh packages in .scratch/",
        )
        scratch = helpers.make_scratch_dir(prefix="kevh-s14-2-")
        self.addCleanup(helpers.cleanup_scratch_dir, scratch)

        with _KevhImportEnvironment(block_top_level_kevh=True):
            offline_guard = KevhRedlineGuard()
            offline_result = offline_guard.check_node("L1-MCTS-01")
            # AC-ASSERT: MCTSP3_S14_2 missing top-level kevh honors allow_unavailable while any broken internal kevh import fails closed with ContractViolation
            self.assertEqual(
                offline_result,
                RedlineCheckResult(
                    node_id="L1-MCTS-01",
                    kevh_available=False,
                    enforced=False,
                    node_entry=None,
                ),
            )
            with self.assertRaises(ContractViolation):
                offline_guard.check_node("   ")
            self.assertEqual(
                offline_guard.run_guarded("L1-MCTS-01", lambda val: val + 1, 41),
                42,
            )

            required_guard = KevhRedlineGuard(allow_unavailable=False)
            with self.assertRaises(ContractViolation):
                required_guard.check_node("L1-MCTS-01")

        broken_variants: List[Tuple[str, str, Optional[str]]] = [
            (
                "redline-import-error",
                "from __future__ import annotations\n",
                'from __future__ import annotations\nraise ImportError("broken redline")\n',
            ),
            (
                "redline-missing-dep",
                "from __future__ import annotations\n",
                "from __future__ import annotations\nimport nonexistent_kevh_dep_xyz\n",
            ),
            (
                "init-import-error",
                'from __future__ import annotations\nraise ImportError("broken kevh init")\n',
                "from __future__ import annotations\n",
            ),
            (
                "init-missing-dep",
                "from __future__ import annotations\nimport nonexistent_kevh_init_dep_xyz\n",
                "from __future__ import annotations\n",
            ),
            (
                "missing-redline-submodule",
                "from __future__ import annotations\n",
                None,
            ),
            (
                "missing-assert-l1-symbol",
                "from __future__ import annotations\n",
                "from __future__ import annotations\nPLACEHOLDER = 1\n",
            ),
        ]

        repo_dir = scratch / "dummy_kevh_root"
        repo_dir.mkdir(parents=True, exist_ok=True)

        for label, init_src, redline_src in broken_variants:
            site_dir = scratch / f"site-{label}"
            pkg_dir = site_dir / "kevh"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "__init__.py").write_text(init_src, encoding="utf-8")
            if redline_src is not None:
                (pkg_dir / "redline.py").write_text(redline_src, encoding="utf-8")

            with self.subTest(variant=label):
                with _KevhImportEnvironment(prepend_sys_path=site_dir):
                    for allow_flag in (True, False):
                        guard = KevhRedlineGuard(
                            repo_root=repo_dir,
                            allow_unavailable=allow_flag,
                        )
                        with self.assertRaises(ContractViolation):
                            guard.check_node("L1-MCTS-01")

    def test_in_memory_kevh_guard_without_disk_or_network(self) -> None:
        """Pure in-memory sandbox check without disk writes or TCP bind()."""
        seen_calls: List[Tuple[str, Any, Any]] = []

        class _FakeRedlineViolation(ValueError):
            pass

        def _fake_assert_l1(
            node_id: str,
            path: Any = None,
            *,
            repo_root: Any = None,
        ) -> Dict[str, Any]:
            seen_calls.append((node_id, path, repo_root))
            if repo_root is None:
                raise _FakeRedlineViolation("missing repo_root")
            if node_id == "L1-MEM-01":
                return {"node_id": node_id, "tier": "L1"}
            raise _FakeRedlineViolation(f"blocked {node_id}")

        kevh_mod = types.ModuleType("kevh")
        kevh_mod.__path__ = []  # type: ignore[attr-defined]
        redline_mod = types.ModuleType("kevh.redline")
        redline_mod.RedlineViolation = _FakeRedlineViolation  # type: ignore[attr-defined]
        redline_mod.assert_l1 = _fake_assert_l1  # type: ignore[attr-defined]
        kevh_mod.redline = redline_mod  # type: ignore[attr-defined]

        with _KevhImportEnvironment(
            inject_modules={"kevh": kevh_mod, "kevh.redline": redline_mod}
        ):
            guard = KevhRedlineGuard(repo_root=Path("."))
            res = guard.check_node("L1-MEM-01")
            self.assertTrue(res.kevh_available)
            self.assertTrue(res.enforced)
            self.assertEqual(seen_calls[-1], ("L1-MEM-01", None, Path(".").resolve()))

            with self.assertRaises(ContractViolation):
                guard.check_node("WF-09")

            class _CallableObj:
                def __init__(self) -> None:
                    self.ran = 0

                def run(self, text: str) -> str:
                    self.ran += 1
                    return f"ok:{text}"

            runner = _CallableObj()
            with self.assertRaises(ContractViolation):
                run_with_redline_guard(guard, "L0-MEM", runner, "blocked")
            self.assertEqual(runner.ran, 0)
            self.assertEqual(
                run_with_redline_guard(guard, "L1-MEM-01", runner, "allowed"),
                "ok:allowed",
            )
            self.assertEqual(runner.ran, 1)

        with _KevhImportEnvironment(block_top_level_kevh=True):
            self.assertFalse(KevhRedlineGuard().check_node("L1-MEM-01").kevh_available)
            with self.assertRaises(ContractViolation):
                KevhRedlineGuard(allow_unavailable=False).check_node("L1-MEM-01")

        broken_kevh = types.ModuleType("kevh")
        with _KevhImportEnvironment(inject_modules={"kevh": broken_kevh}):
            with self.assertRaises(ContractViolation):
                KevhRedlineGuard(repo_root=Path("."), allow_unavailable=True).check_node(
                    "L1-MEM-01"
                )


if __name__ == "__main__":
    unittest.main()
