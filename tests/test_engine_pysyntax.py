from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from mcts_engine.config import check_py39_source_compatibility


def _record_source(test_case: unittest.TestCase, case_id: str, detail: str) -> None:
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    tid = "::".join(test_case.id().rsplit(".", 1))
    row = {"case": case_id, "test": tid, "mode": "fake", "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


class Py39SyntaxTests(unittest.TestCase):
    """Acceptance tests for MCTS_S01_5 Python 3.9 AST and future annotations check."""

    def test_MCTS_S01_5_enforces_py39_ast_and_future_annotations(self) -> None:
        _record_source(self, "MCTS_S01_5", "scan src/**/*.py, tests/*.py, scripts/**/*.py and negative samples")
        target_files: List[Path] = []
        target_files.extend(sorted((REPO_ROOT / "src").rglob("*.py")))
        target_files.extend(sorted((REPO_ROOT / "tests").rglob("*.py")))
        target_files.extend(sorted((REPO_ROOT / "scripts").rglob("*.py")))

        self.assertGreater(len(target_files), 0)

        # AC-ASSERT: MCTS_S01_5 all src and test files pass Python 3.9 AST and future annotations check while 3.10+ syntax fails
        for py_path in target_files:
            rel_path = py_path.relative_to(REPO_ROOT).as_posix()
            text = py_path.read_text(encoding="utf-8")
            with self.subTest(file=rel_path):
                violations = check_py39_source_compatibility(text, rel_path)
                self.assertEqual(violations, [])

        missing_future = "import os\n\nx = 1\n"
        self.assertTrue(check_py39_source_compatibility(missing_future, "sample_missing_future.py"))

        py310_match = (
            "from __future__ import annotations\n\n"
            "def f(x: int) -> int:\n"
            "    match x:\n"
            "        case 1:\n"
            "            return 10\n"
            "        case _:\n"
            "            return 0\n"
        )
        self.assertTrue(check_py39_source_compatibility(py310_match, "sample_match.py"))

        runtime_union_samples = [
            (
                "runtime_alias_union",
                "from __future__ import annotations\n\nAlias = int | str\n",
            ),
            (
                "runtime_opt_union",
                "from __future__ import annotations\n\nOpt = str | None\n",
            ),
            (
                "runtime_isinstance_union",
                "from __future__ import annotations\n\n"
                "def check(x: object) -> bool:\n"
                "    return isinstance(x, int | str)\n",
            ),
            (
                "runtime_custom_class_union",
                "from __future__ import annotations\n\n"
                "class A:\n    pass\n\n"
                "class B:\n    pass\n\n"
                "U = A | B\n",
            ),
            (
                "parenthesized_with_single_line",
                "from __future__ import annotations\n\n"
                'with (open("a") as a, open("b") as b):\n'
                "    pass\n",
            ),
            (
                "parenthesized_with_multiline",
                "from __future__ import annotations\n\n"
                "with (\n"
                '    open("a") as a,\n'
                '    open("b") as b,\n'
                "):\n"
                "    pass\n",
            ),
            (
                "dataclass_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n\n"
                "@dataclass(slots=True)\n"
                "class Box:\n"
                "    x: int\n",
            ),
            (
                "zip_strict",
                "from __future__ import annotations\n\n"
                "def pair(a: list[int], b: list[int]) -> list[tuple[int, int]]:\n"
                "    return list(zip(a, b, strict=True))\n",
            ),
            (
                "datetime_from_import_union",
                "from __future__ import annotations\n\n"
                "from datetime import date, time\n"
                "Alias = date | time\n",
            ),
            (
                "datetime_module_attr_union",
                "from __future__ import annotations\n\n"
                "import datetime\n"
                "Alias = datetime.date | datetime.time\n",
            ),
            (
                "datetime_module_alias_union",
                "from __future__ import annotations\n\n"
                "import datetime as dt\n"
                "Alias = dt.date | dt.timedelta\n",
            ),
            (
                "collections_deque_union",
                "from __future__ import annotations\n\n"
                "from collections import deque\n"
                "Alias = deque | list\n",
            ),
            (
                "array_and_types_namespace_union",
                "from __future__ import annotations\n\n"
                "import array\n"
                "import types\n"
                "Alias = array.array | types.SimpleNamespace\n",
            ),
            (
                "nested_class_union",
                "from __future__ import annotations\n\n"
                "class Outer:\n"
                "    class Inner:\n"
                "        pass\n\n"
                "Alias = Outer.Inner | int\n",
            ),
            (
                "dataclass_import_alias_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass as dc\n"
                "@dc(slots=True)\n"
                "class Box:\n"
                "    x: int = 1\n",
            ),
            (
                "dataclasses_module_alias_slots",
                "from __future__ import annotations\n\n"
                "import dataclasses as dcs\n"
                "@dcs.dataclass(slots=True)\n"
                "class Box:\n"
                "    x: int = 1\n",
            ),
            (
                "make_dataclass_alias_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import make_dataclass as mk\n"
                'Box = mk("Box", [("x", int)], slots=True)\n',
            ),
            (
                "builtins_zip_alias_strict",
                "from __future__ import annotations\n\n"
                "from builtins import zip as bzip\n"
                "x = list(bzip([1], [2], strict=True))\n",
            ),
            (
                "var_alias_zip_strict",
                "from __future__ import annotations\n\n"
                "z = zip\n"
                "x = list(z([1], [2], strict=True))\n",
            ),
            (
                "var_alias_isinstance_union",
                "from __future__ import annotations\n\n"
                "ic = isinstance\n"
                "x = ic(1, int | str)\n",
            ),
            (
                "var_alias_isinstance_param_union",
                "from __future__ import annotations\n\n"
                "def check_alias(x: object, a: type, b: type) -> bool:\n"
                "    ic = isinstance\n"
                "    return ic(x, a | b)\n",
            ),
            (
                "var_alias_issubclass_param_union",
                "from __future__ import annotations\n\n"
                "def check_sub(c: type, a: type, b: type) -> bool:\n"
                "    iss = issubclass\n"
                "    return iss(c, a | b)\n",
            ),
            (
                "import_alias_cast_union",
                "from __future__ import annotations\n\n"
                "from typing import cast as c\n"
                "def conv(a: type, b: type, x: object) -> object:\n"
                "    return c(a | b, x)\n",
            ),
            (
                "zip_partial_type_union",
                "from __future__ import annotations\n\n"
                "from functools import partial\n"
                "Alias = zip | partial\n",
            ),
            (
                "typed_type_param_union",
                "from __future__ import annotations\n\n"
                "def combine(a: type, b: type):\n"
                "    return a | b\n"
                "Alias = combine(int, str)\n",
            ),
            (
                "typing_type_subscript_param_union",
                "from __future__ import annotations\n\n"
                "from typing import Type\n"
                "def combine_typing(a: Type[int], b: Type[str]):\n"
                "    return a | b\n",
            ),
            (
                "untyped_helper_call_union",
                "from __future__ import annotations\n\n"
                "def combine_untyped(a, b):\n"
                "    return a | b\n"
                "Alias = combine_untyped(int, str)\n",
            ),
            (
                "namedtuple_factory_union",
                "from __future__ import annotations\n\n"
                "from collections import namedtuple\n"
                'A = namedtuple("A", "x")\n'
                'B = namedtuple("B", "y")\n'
                "Alias = A | B\n",
            ),
            (
                "types_new_class_factory_union",
                "from __future__ import annotations\n\n"
                "import types\n"
                'A = types.new_class("A")\n'
                'B = types.new_class("B")\n'
                "Alias = A | B\n",
            ),
            (
                "functional_enum_factory_union",
                "from __future__ import annotations\n\n"
                "from enum import Enum\n"
                'A = Enum("A", "X Y")\n'
                'B = Enum("B", names="P Q")\n'
                "Alias = A | B\n",
            ),
            (
                "zip_dict_var_strict",
                "from __future__ import annotations\n\n"
                'options = {"strict": True}\n'
                "x = list(zip([1], [2], **options))\n",
            ),
            (
                "dataclass_dict_var_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                'opts = {"slots": True}\n'
                "@dataclass(**opts)\n"
                "class C:\n"
                "    pass\n",
            ),
            (
                "dataclass_dict_mutated_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                "opts = {}\n"
                'opts["slots"] = True\n'
                "@dataclass(**opts)\n"
                "class C:\n"
                "    pass\n",
            ),
            (
                "cast_outer_literal_union",
                "from __future__ import annotations\n\n"
                "from typing import Literal, cast\n"
                "x = cast(Literal[1] | Literal[2], 1)\n",
            ),
            (
                "dict_key_from_str_const_zip_strict",
                "from __future__ import annotations\n\n"
                'key = "strict"\n'
                "options = {key: True}\n"
                "list(zip([1], [2], **options))\n",
            ),
            (
                "dict_alias_update_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "alias = opts\n"
                "alias.update(strict=True)\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "for_tuple_unpack_type_union",
                "from __future__ import annotations\n\n"
                "for A, B in [(int, str)]:\n"
                "    Alias = A | B\n",
            ),
            (
                "for_single_var_type_union",
                "from __future__ import annotations\n\n"
                "for T in (int, str):\n"
                "    Alias = T | None\n",
            ),
            (
                "listcomp_tuple_unpack_type_union",
                "from __future__ import annotations\n\n"
                "aliases = [A | B for A, B in [(int, str)]]\n",
            ),
            (
                "ifexp_const_type_union",
                "from __future__ import annotations\n\n"
                "Alias = (int if True else str) | (bytes if True else float)\n",
            ),
            (
                "ifexp_dynamic_cond_type_union",
                "from __future__ import annotations\n\n"
                "def pick(cond: bool) -> object:\n"
                "    return (int if True else str) | (bytes if cond else float)\n",
            ),
            (
                "dataclass_concat_str_key_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                '@dataclass(**{"sl" + "ots": True})\n'
                "class C:\n"
                "    pass\n",
            ),
            (
                "zip_fstring_key_strict",
                "from __future__ import annotations\n\n"
                'p = "str"\n'
                'opts = {f"{p}ict": True}\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "unused_def_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "def unused():\n"
                "    opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "unused_def_del_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "def unused():\n"
                '    del opts["strict"]\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "unused_def_pop_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "def unused():\n"
                '    opts.pop("strict")\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "unused_def_clear_dataclass_slots",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                'opts = {"slots": True}\n'
                "def unused():\n"
                "    opts.clear()\n"
                "@dataclass(**opts)\n"
                "class C:\n"
                "    x: int = 1\n",
            ),
            (
                "unused_lambda_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "f = lambda: opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "short_circuit_and_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "False and opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "short_circuit_or_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "True or opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "ifexp_dead_else_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "1 if True else opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "empty_for_loop_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "for i in []:\n"
                "    opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "while_false_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "while False:\n"
                "    opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "untriggered_except_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "try:\n"
                "    pass\n"
                "except Exception:\n"
                "    opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "unconsumed_genexp_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "g = (opts.clear() for _ in [1])\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "dead_code_after_break_clear_zip_strict",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "for _ in [1]:\n"
                "    break\n"
                "    opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "b4_false_flag_branch_alias_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "alias = opts\n"
                "flag = False\n"
                "if flag:\n"
                "    alias = {}\n"
                'opts["strict"] = True\n'
                "list(zip([1], [2], **alias))\n",
            ),
            (
                "b4_dynamic_flag_may_alias_zip_strict",
                "from __future__ import annotations\n\n"
                "def f(flag):\n"
                "    opts = {}\n"
                "    alias = opts\n"
                "    if flag:\n"
                "        alias = {}\n"
                '    opts["strict"] = True\n'
                "    list(zip([1], [2], **alias))\n",
            ),
            (
                "b4_may_alias_single_side_pop_zip_strict",
                "from __future__ import annotations\n\n"
                "def f(flag):\n"
                '    opts = {"strict": True}\n'
                "    alias = opts\n"
                "    if flag:\n"
                '        alias = {"strict": True}\n'
                '    opts.pop("strict", None)\n'
                "    list(zip([1], [2], **alias))\n",
            ),
            (
                "b5_comp_first_if_update_before_false_if_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "[0 for x in [1] if (opts.update(strict=True) or True) if False]\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "b5_comp_multi_gen_update_empty_iter_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "[0 for x in [1] for y in (opts.update(strict=True) or [])]\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "loop_conditional_break_preserves_write_zip_strict",
                "from __future__ import annotations\n\n"
                "def f(cond):\n"
                "    opts = {}\n"
                "    for _ in [1]:\n"
                '        opts["strict"] = True\n'
                "        if cond:\n"
                "            break\n"
                "        opts.clear()\n"
                "    list(zip([1], [2], **opts))\n",
            ),
            (
                "try_write_before_raise_in_except_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "try:\n"
                '    opts["strict"] = True\n'
                "    raise ValueError()\n"
                "except ValueError:\n"
                "    list(zip([1], [2], **opts))\n",
            ),
            (
                "b6_arg_eval_update_before_unpack_zip_strict",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "list(zip(opts.update(strict=True) or [1], **opts))\n",
            ),
            (
                "b6_try_break_finally_sets_strict_zip",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "for _ in [1]:\n"
                "    try:\n"
                "        break\n"
                "    finally:\n"
                '        opts["strict"] = True\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "b6_try_continue_finally_sets_strict_zip",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "for _ in [1]:\n"
                "    try:\n"
                "        continue\n"
                "    finally:\n"
                '        opts["strict"] = True\n'
                "list(zip([1], [2], **opts))\n",
            ),
        ]
        for label, sample_src in runtime_union_samples:
            with self.subTest(negative_sample=label):
                self.assertTrue(check_py39_source_compatibility(sample_src, f"{label}.py"))

        valid_samples = [
            (
                "bitwise_or_int",
                "from __future__ import annotations\n\nflags = 1 | 2\n",
            ),
            (
                "bitwise_or_constants",
                "from __future__ import annotations\n\n"
                "FLAG_A = 1\nFLAG_B = 2\nMASK = FLAG_A | FLAG_B\n",
            ),
            (
                "set_union_call",
                "from __future__ import annotations\n\n"
                "def merge(a: list[int], b: list[int]) -> set[int]:\n"
                "    merged = set(a) | set(b)\n"
                "    return merged\n",
            ),
            (
                "set_union_var",
                "from __future__ import annotations\n\n"
                "seen = set()\n"
                "s = seen | {1}\n",
            ),
            (
                "single_parenthesized_path_with",
                "from __future__ import annotations\n\n"
                "from pathlib import Path\n\n"
                'with (Path("a") / "b").open("r") as fh:\n'
                "    pass\n",
            ),
            (
                "deferred_annotations_union",
                "from __future__ import annotations\n\n"
                "def f(x: int | str) -> int | None:\n"
                "    return 1\n",
            ),
            (
                "pascal_case_set_union",
                "from __future__ import annotations\n\n"
                "Left = {1}\n"
                "Right = {2}\n"
                "merged = Left | Right\n",
            ),
            (
                "intflag_member_bitwise_or",
                "from __future__ import annotations\n\n"
                "from enum import IntFlag\n"
                "class Mask(IntFlag):\n"
                "    Read = 1\n"
                "    Write = 2\n"
                "x = Mask.Read | Mask.Write\n",
            ),
            (
                "re_module_flags_bitwise_or",
                "from __future__ import annotations\n\n"
                "import re\n"
                "flags = re.IGNORECASE | re.MULTILINE\n",
            ),
            (
                "re_aliased_flags_bitwise_or",
                "from __future__ import annotations\n\n"
                "from re import IGNORECASE as Ign, MULTILINE as Mul\n"
                "flags = Ign | Mul\n",
            ),
            (
                "deferred_annotations_datetime_union",
                "from __future__ import annotations\n\n"
                "import datetime\n"
                "def f(x: datetime.date | datetime.time) -> datetime.timedelta | None:\n"
                "    return None\n",
            ),
            (
                "cast_literal_inner_bitwise_or",
                "from __future__ import annotations\n\n"
                "from typing import Literal, cast\n"
                "x = cast(Literal[1 | 2], 3)\n",
            ),
            (
                "typed_int_params_bitwise_or",
                "from __future__ import annotations\n\n"
                "def bit_or_ints(x: int, y: int) -> int:\n"
                "    return x | y\n",
            ),
            (
                "intflag_value_lookup_bitwise_or",
                "from __future__ import annotations\n\n"
                "from enum import IntFlag\n"
                "class Mask(IntFlag):\n"
                "    A = 1\n"
                "    B = 2\n"
                "z = Mask(1) | Mask(2)\n",
            ),
            (
                "dataclass_dict_var_frozen_valid",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                'opts = {"frozen": True}\n'
                "@dataclass(**opts)\n"
                "class C:\n"
                "    x: int = 1\n",
            ),
            (
                "zip_dict_del_strict_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                'del opts["strict"]\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "zip_dict_pop_strict_valid",
                "from __future__ import annotations\n\n"
                "options = dict(strict=True)\n"
                'options.pop("strict")\n'
                "x = list(zip([1], [2], **options))\n",
            ),
            (
                "zip_dict_alias_del_strict_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "alias = opts\n"
                'del alias["strict"]\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "dataclass_dict_clear_slots_valid",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                'opts = {"slots": True}\n'
                "opts.clear()\n"
                "@dataclass(**opts)\n"
                "class C:\n"
                "    x: int = 1\n",
            ),
            (
                "zip_dict_copy_isolation_valid",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "copied = opts.copy()\n"
                'copied["strict"] = True\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "zip_dict_tuple_del_strict_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                'del (opts["strict"],)\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "dataclass_dict_list_del_slots_valid",
                "from __future__ import annotations\n\n"
                "from dataclasses import dataclass\n"
                'opts = {"slots": True}\n'
                'del [opts["slots"]]\n'
                "@dataclass(**opts)\n"
                "class C:\n"
                "    x: int = 1\n",
            ),
            (
                "zip_unused_def_adds_strict_valid",
                "from __future__ import annotations\n\n"
                "opts = {}\n"
                "def unused():\n"
                '    opts["strict"] = True\n'
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "branch_unrebound_must_alias_del_valid",
                "from __future__ import annotations\n\n"
                "def f(flag):\n"
                '    opts = {"strict": True}\n'
                "    alias = opts\n"
                "    if flag:\n"
                "        x = 1\n"
                '    del alias["strict"]\n'
                "    list(zip([1], [2], **opts))\n",
            ),
            (
                "try_finally_del_strict_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "try:\n"
                '    del opts["strict"]\n'
                "finally:\n"
                "    pass\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "if_early_return_write_isolated_valid",
                "from __future__ import annotations\n\n"
                "def f(cond):\n"
                "    opts = {}\n"
                "    if cond:\n"
                '        opts["strict"] = True\n'
                "        return\n"
                "    list(zip([1], [2], **opts))\n",
            ),
            (
                "b6_arg_eval_pop_before_unpack_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": [1]}\n'
                'list(zip(opts.pop("strict"), **opts))\n',
            ),
            (
                "b6_arg_eval_clear_before_unpack_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "list(zip(opts.clear() or [1], **opts))\n",
            ),
            (
                "b6_try_break_finally_clear_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "for _ in [1]:\n"
                "    try:\n"
                "        break\n"
                "    finally:\n"
                "        opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
            (
                "b6_try_continue_finally_clear_valid",
                "from __future__ import annotations\n\n"
                'opts = {"strict": True}\n'
                "for _ in [1]:\n"
                "    try:\n"
                "        continue\n"
                "    finally:\n"
                "        opts.clear()\n"
                "list(zip([1], [2], **opts))\n",
            ),
        ]
        for label, sample_src in valid_samples:
            with self.subTest(positive_sample=label):
                self.assertEqual(
                    check_py39_source_compatibility(sample_src, f"{label}.py"),
                    [],
                )


if __name__ == "__main__":
    unittest.main()
