from __future__ import annotations

import ast
import textwrap
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from app.schemas import FileDiff, FindingSource, SuggestedTest


def _sample_value_for_annotation(annotation: Optional[ast.AST], arg_name: str) -> str:
    ann_str = ast.unparse(annotation).lower() if annotation is not None and hasattr(ast, "unparse") else ""
    if ann_str:
        if "bool" in ann_str:
            return "True"
        if "int" in ann_str:
            return "1"
        if "float" in ann_str:
            return "10.0"
        if "str" in ann_str:
            return '"sample"'
        if "list" in ann_str or "sequence" in ann_str:
            return '["sample"]'
        if "dict" in ann_str or "mapping" in ann_str:
            return '{"key": "value"}'

    name_low = arg_name.lower()
    if any(k in name_low for k in ("count", "limit", "age", "port", "qty")):
        return "1"
    if any(k in name_low for k in ("price", "rate", "amount", "score")):
        return "10.0"
    if name_low.startswith(("is_", "has_", "allow")):
        return "True"
    if name_low.endswith("s") and not name_low.endswith("ss"):
        return '["sample"]'
    return '"sample"'


def _edge_value_for_annotation(annotation: Optional[ast.AST], arg_name: str) -> str:
    ann_str = ast.unparse(annotation).lower() if annotation is not None and hasattr(ast, "unparse") else ""
    if ann_str:
        if "bool" in ann_str:
            return "False"
        if "int" in ann_str:
            return "0"
        if "float" in ann_str:
            return "0.0"
        if "str" in ann_str:
            return '""'
        if "list" in ann_str or "sequence" in ann_str:
            return "[]"
        if "dict" in ann_str or "mapping" in ann_str:
            return "{}"

    name_low = arg_name.lower()
    if any(k in name_low for k in ("count", "limit", "age", "port", "qty")):
        return "0"
    if any(k in name_low for k in ("price", "rate", "amount", "score")):
        return "0.0"
    if name_low.startswith(("is_", "has_", "allow")):
        return "False"
    if name_low.endswith("s") and not name_low.endswith("ss"):
        return "[]"
    return '""'


def _detect_raised_exceptions(func_node: ast.AST) -> List[str]:
    exceptions: List[str] = []
    for node in ast.walk(func_node):
        if isinstance(node, ast.Raise) and node.exc is not None:
            if isinstance(node.exc, ast.Call) and isinstance(node.exc.func, ast.Name):
                exceptions.append(node.exc.func.id)
            elif isinstance(node.exc, ast.Name):
                exceptions.append(node.exc.id)
    return sorted(set(exceptions))


def _module_import_path(file_path: str) -> str:
    p = Path(file_path)
    parts = list(p.with_suffix("").parts)
    cleaned = [part for part in parts if part not in {".", ""}]
    return ".".join(cleaned) if cleaned else "module"


def _build_pytest_for_function(file_path: str, func: ast.FunctionDef | ast.AsyncFunctionDef) -> SuggestedTest:
    module_path = _module_import_path(file_path)
    params = [a for a in func.args.args if a.arg not in {"self", "cls"}]
    happy_args = ", ".join(
        f"{p.arg}={_sample_value_for_annotation(p.annotation, p.arg)}" for p in params
    )
    edge_args = ", ".join(
        f"{p.arg}={_edge_value_for_annotation(p.annotation, p.arg)}" for p in params
    )
    is_async = isinstance(func, ast.AsyncFunctionDef)
    call_prefix = "await " if is_async else ""
    def_prefix = "async def " if is_async else "def "
    async_mark = "@pytest.mark.asyncio\n" if is_async else ""

    lines: List[str] = [
        "import pytest",
        f"from {module_path} import {func.name}",
        "",
        "",
        f"{async_mark}{def_prefix}test_{func.name}_happy_path():",
        f"    result = {call_prefix}{func.name}({happy_args})",
        "    assert result is not None",
    ]

    if params:
        lines.extend(
            [
                "",
                "",
                f"{async_mark}{def_prefix}test_{func.name}_boundary_inputs():",
                f"    result = {call_prefix}{func.name}({edge_args})",
                "    assert result is not None",
            ]
        )

    raised = _detect_raised_exceptions(func)
    if raised and params:
        exc_name = raised[0]
        none_args = ", ".join(f"{p.arg}=None" for p in params)
        lines.extend(
            [
                "",
                "",
                f"{async_mark}{def_prefix}test_{func.name}_raises_{exc_name.lower()}():",
                f"    with pytest.raises({exc_name}):",
                f"        {call_prefix}{func.name}({none_args})",
            ]
        )

    return SuggestedTest(
        file=file_path,
        function_name=func.name,
        test_code="\n".join(lines),
        generated_by=FindingSource.STATIC,
    )


def _extract_changed_functions(
    file_diff: FileDiff,
    full_source: Optional[str] = None,
) -> List[ast.FunctionDef | ast.AsyncFunctionDef]:
    added_lines = set(file_diff.added_lines.keys())
    candidates: List[Tuple[ast.AST, Dict[int, int]]] = []

    if full_source is not None:
        try:
            tree = ast.parse(full_source)
            line_map = {i: i for i in range(1, len(full_source.splitlines()) + 2)}
            candidates.append((tree, line_map))
        except SyntaxError:
            pass

    if not candidates:
        for hunk in file_diff.hunks:
            ordered = sorted(hunk.new_lines.items(), key=lambda kv: kv[0])
            if not ordered:
                continue
            dedented = textwrap.dedent("\n".join(t for _, t in ordered))
            line_map = {idx: orig for idx, (orig, _) in enumerate(ordered, start=1)}
            try:
                candidates.append((ast.parse(dedented), line_map))
            except SyntaxError:
                continue

    found: List[ast.FunctionDef | ast.AsyncFunctionDef] = []
    seen_names: Set[str] = set()

    for tree, line_map in candidates:
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("test_") or (node.name.startswith("__") and node.name.endswith("__")):
                continue
            start_ln = line_map.get(node.lineno, node.lineno)
            end_ln = line_map.get(getattr(node, "end_lineno", node.lineno), start_ln)
            overlaps = any(start_ln <= ln <= end_ln for ln in added_lines)
            if overlaps and node.name not in seen_names:
                seen_names.add(node.name)
                found.append(node)

    return found


def generate_tests_for_diff(
    file_diff: FileDiff,
    full_source: Optional[str] = None,
) -> List[SuggestedTest]:
    if not file_diff.path.endswith(".py") or file_diff.path.startswith("tests/"):
        return []
    funcs = _extract_changed_functions(file_diff, full_source=full_source)
    return [_build_pytest_for_function(file_diff.path, fn) for fn in funcs]
