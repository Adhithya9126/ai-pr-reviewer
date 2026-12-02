from __future__ import annotations

import ast
import re
import textwrap
from typing import Dict, List, Optional, Set, Tuple

from app.schemas import DiffHunk, FileDiff, FindingSource, ReviewFinding, Severity

RULES_CATALOG: List[Dict[str, str]] = [
    {
        "rule_id": "SEC001",
        "severity": Severity.HIGH.value,
        "title": "Hardcoded secret or credential",
        "description": "Detects API keys, tokens, or passwords assigned as string literals.",
    },
    {
        "rule_id": "SEC002",
        "severity": Severity.CRITICAL.value,
        "title": "Potential SQL injection",
        "description": "Detects dynamically formatted SQL strings passed into .execute().",
    },
    {
        "rule_id": "SEC003",
        "severity": Severity.HIGH.value,
        "title": "Unsafe dynamic execution or shell invocation",
        "description": "Detects eval(), exec(), pickle.loads(), or subprocess calls with shell=True.",
    },
    {
        "rule_id": "SEC004",
        "severity": Severity.HIGH.value,
        "title": "Unsafe YAML deserialization",
        "description": "Detects yaml.load() without SafeLoader.",
    },
    {
        "rule_id": "BUG001",
        "severity": Severity.MEDIUM.value,
        "title": "Mutable default argument",
        "description": "Detects list, dict, or set literals used as default function parameter values.",
    },
    {
        "rule_id": "BUG002",
        "severity": Severity.MEDIUM.value,
        "title": "Bare except clause",
        "description": "Detects bare except: blocks that catch SystemExit and KeyboardInterrupt.",
    },
    {
        "rule_id": "BUG003",
        "severity": Severity.LOW.value,
        "title": "Silently swallowed exception",
        "description": "Detects exception handlers whose body is only pass.",
    },
    {
        "rule_id": "BUG004",
        "severity": Severity.LOW.value,
        "title": "Equality comparison with singleton literal",
        "description": "Detects == or != comparisons against None, True, or False instead of is / is not.",
    },
    {
        "rule_id": "PERF001",
        "severity": Severity.MEDIUM.value,
        "title": "File opened without context manager",
        "description": "Detects direct open() calls outside a with statement that can leak file descriptors.",
    },
]

SECRET_VAR_RE = re.compile(
    r"(?:api[_-]?key|secret(?:[_-]?key)?|password|passwd|pwd|access[_-]?token|auth[_-]?token|private[_-]?key)",
    re.IGNORECASE,
)
SECRET_VALUE_PREFIX_RE = re.compile(
    r"^(?:sk-[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z\-_]{20,})$"
)
PLACEHOLDER_VALUES = {
    "",
    "changeme",
    "replace_me",
    "your_api_key",
    "your-api-key",
    "example",
    "dummy",
    "placeholder",
    "test",
    "none",
    "null",
    "xxx",
    "****",
}
SQL_KEYWORD_RE = re.compile(
    r"\b(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|WHERE|FROM)\b",
    re.IGNORECASE,
)
SUBPROCESS_FUNCS = {"run", "Popen", "call", "check_call", "check_output"}


def _is_placeholder(val: str) -> bool:
    stripped = val.strip().lower()
    if stripped in PLACEHOLDER_VALUES or len(stripped) < 6:
        return True
    if stripped.startswith("<") and stripped.endswith(">"):
        return True
    if stripped.startswith("${") or stripped.startswith("$"):
        return True
    return False


def _call_name(node: ast.Call) -> Tuple[Optional[str], Optional[str]]:
    if isinstance(node.func, ast.Name):
        return None, node.func.id
    if isinstance(node.func, ast.Attribute):
        owner = node.func.value.id if isinstance(node.func.value, ast.Name) else None
        return owner, node.func.attr
    return None, None


def _contains_sql_literal(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            if SQL_KEYWORD_RE.search(sub.value):
                return True
    return False


def _is_dynamic_string_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return True
    return False


def _is_mutable_default(node: Optional[ast.AST]) -> bool:
    if node is None:
        return False
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"list", "dict", "set"}
    return False


class _ASTStaticVisitor(ast.NodeVisitor):
    def __init__(self, file_path: str, line_map: Dict[int, int], added_lines: Set[int]) -> None:
        self.file_path = file_path
        self.line_map = line_map
        self.added_lines = added_lines
        self.findings: List[ReviewFinding] = []
        self._with_open_calls: Set[int] = set()
        self._seen: Set[Tuple[int, str]] = set()

    def _real_line(self, ast_lineno: int) -> Optional[int]:
        mapped = self.line_map.get(ast_lineno, ast_lineno)
        return mapped if mapped in self.added_lines else None

    def _emit(
        self,
        ast_lineno: int,
        rule_id: str,
        severity: Severity,
        title: str,
        message: str,
        suggestion: str,
    ) -> None:
        real_line = self._real_line(ast_lineno)
        if real_line is None:
            return
        dedup_key = (real_line, rule_id)
        if dedup_key in self._seen:
            return
        self._seen.add(dedup_key)
        self.findings.append(
            ReviewFinding(
                file=self.file_path,
                line=real_line,
                rule_id=rule_id,
                severity=severity,
                source=FindingSource.STATIC,
                title=title,
                message=message,
                suggestion=suggestion,
            )
        )

    def _check_secret_assignment(self, target_name: str, value: Optional[ast.AST], lineno: int) -> None:
        if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
            return
        raw_val = value.value.strip()
        if SECRET_VALUE_PREFIX_RE.match(raw_val):
            self._emit(
                lineno,
                "SEC001",
                Severity.HIGH,
                "Hardcoded secret or credential",
                f"Variable '{target_name}' appears to hold a hardcoded provider secret/token.",
                "Load credentials from environment variables (os.getenv) or a secret manager.",
            )
        elif SECRET_VAR_RE.search(target_name) and not _is_placeholder(raw_val):
            self._emit(
                lineno,
                "SEC001",
                Severity.HIGH,
                "Hardcoded secret or credential",
                f"Sensitive variable '{target_name}' is assigned a hardcoded string literal.",
                "Move the secret to an environment variable and rotate the exposed credential.",
            )

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            if isinstance(target, ast.Name):
                self._check_secret_assignment(target.id, node.value, node.lineno)
            elif isinstance(target, ast.Attribute):
                self._check_secret_assignment(target.attr, node.value, node.lineno)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name):
            self._check_secret_assignment(node.target.id, node.value, node.lineno)
        self.generic_visit(node)

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            if isinstance(item.context_expr, ast.Call):
                _, name = _call_name(item.context_expr)
                if name == "open":
                    self._with_open_calls.add(id(item.context_expr))
        self.generic_visit(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        for item in node.items:
            if isinstance(item.context_expr, ast.Call):
                _, name = _call_name(item.context_expr)
                if name == "open":
                    self._with_open_calls.add(id(item.context_expr))
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        owner, name = _call_name(node)

        if name == "execute" and node.args:
            first_arg = node.args[0]
            if _is_dynamic_string_expr(first_arg) and _contains_sql_literal(first_arg):
                self._emit(
                    node.lineno,
                    "SEC002",
                    Severity.CRITICAL,
                    "Potential SQL injection",
                    "SQL query passed to .execute() is built using dynamic string formatting.",
                    "Use parameterized queries, e.g. cursor.execute('SELECT ... WHERE id = ?', (user_id,)).",
                )

        if name in {"eval", "exec"} and owner is None:
            self._emit(
                node.lineno,
                "SEC003",
                Severity.HIGH,
                "Unsafe dynamic execution",
                f"Calling {name}() executes arbitrary code and creates a critical injection surface.",
                "Replace eval()/exec() with ast.literal_eval() or explicit dispatch tables.",
            )

        if owner == "pickle" and name in {"load", "loads"}:
            self._emit(
                node.lineno,
                "SEC003",
                Severity.HIGH,
                "Unsafe pickle deserialization",
                f"pickle.{name}() can execute arbitrary code when fed untrusted input.",
                "Use JSON or a schema-validated serialization format instead of pickle.",
            )

        if owner == "subprocess" and name in SUBPROCESS_FUNCS:
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    self._emit(
                        node.lineno,
                        "SEC003",
                        Severity.HIGH,
                        "Subprocess call with shell=True",
                        f"subprocess.{name}(..., shell=True) is vulnerable to shell command injection.",
                        "Pass command arguments as a list with shell=False.",
                    )

        if owner == "yaml" and name == "load":
            has_safe_loader = False
            for kw in node.keywords:
                if kw.arg == "Loader":
                    loader_text = ast.unparse(kw.value) if hasattr(ast, "unparse") else ""
                    if "SafeLoader" in loader_text:
                        has_safe_loader = True
            if not has_safe_loader:
                self._emit(
                    node.lineno,
                    "SEC004",
                    Severity.HIGH,
                    "Unsafe YAML deserialization",
                    "yaml.load() without SafeLoader allows arbitrary Python object instantiation.",
                    "Replace with yaml.safe_load() or pass Loader=yaml.SafeLoader.",
                )

        if owner is None and name == "open" and id(node) not in self._with_open_calls:
            self._emit(
                node.lineno,
                "PERF001",
                Severity.MEDIUM,
                "File opened without context manager",
                "open() called outside a 'with' statement may leak file descriptors on exceptions.",
                "Use 'with open(...) as f:' so the file handle closes deterministically.",
            )

        self.generic_visit(node)

    def _check_function_defaults(self, node: ast.AST, args: ast.arguments) -> None:
        all_defaults = list(args.defaults) + [d for d in args.kw_defaults if d is not None]
        for default_node in all_defaults:
            if _is_mutable_default(default_node):
                self._emit(
                    getattr(default_node, "lineno", getattr(node, "lineno", 1)),
                    "BUG001",
                    Severity.MEDIUM,
                    "Mutable default argument",
                    "Mutable default arguments are shared across calls and cause state leakage.",
                    "Default to None and initialize inside the function: 'if items is None: items = []'.",
                )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._check_function_defaults(node, node.args)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_function_defaults(node, node.args)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:
            self._emit(
                node.lineno,
                "BUG002",
                Severity.MEDIUM,
                "Bare except clause",
                "Bare 'except:' catches SystemExit, KeyboardInterrupt, and masks unexpected errors.",
                "Catch a specific exception type (e.g., 'except ValueError as exc:').",
            )
        elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            self._emit(
                node.lineno,
                "BUG003",
                Severity.LOW,
                "Silently swallowed exception",
                "Exception handler suppresses failures with 'pass' without logging or recovery.",
                "Log the exception with context or re-raise it.",
            )
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Eq, ast.NotEq)):
                if isinstance(comparator, ast.Constant) and comparator.value in (None, True, False):
                    preferred = "is" if isinstance(op, ast.Eq) else "is not"
                    self._emit(
                        node.lineno,
                        "BUG004",
                        Severity.LOW,
                        "Equality comparison with singleton literal",
                        f"Use '{preferred} {comparator.value}' instead of equality comparison.",
                        f"Replace with '{preferred} {comparator.value}'.",
                    )
        self.generic_visit(node)


def _try_parse_hunk(hunk: DiffHunk) -> Tuple[Optional[ast.AST], Dict[int, int]]:
    ordered_lines = sorted(hunk.new_lines.items(), key=lambda kv: kv[0])
    if not ordered_lines:
        return None, {}
    raw_block = "\n".join(text for _, text in ordered_lines)
    dedented = textwrap.dedent(raw_block)
    line_map = {idx: orig_ln for idx, (orig_ln, _) in enumerate(ordered_lines, start=1)}
    try:
        return ast.parse(dedented), line_map
    except SyntaxError:
        pass

    wrapped_lines = ["def __diff_fragment__():"] + [f"    {line}" for line in dedented.splitlines()]
    wrapped_map = {idx + 1: orig_ln for idx, (orig_ln, _) in enumerate(ordered_lines, start=1)}
    try:
        return ast.parse("\n".join(wrapped_lines)), wrapped_map
    except SyntaxError:
        return None, {}


def _line_fallback_scan(file_diff: FileDiff) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []
    for lineno, line in sorted(file_diff.added_lines.items()):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if re.match(r"^except\s*:", stripped):
            findings.append(
                ReviewFinding(
                    file=file_diff.path,
                    line=lineno,
                    rule_id="BUG002",
                    severity=Severity.MEDIUM,
                    source=FindingSource.STATIC,
                    title="Bare except clause",
                    message="Bare 'except:' catches SystemExit and KeyboardInterrupt.",
                    suggestion="Catch a specific exception type.",
                )
            )
        if re.search(r"\b(?:eval|exec)\s*\(", stripped):
            findings.append(
                ReviewFinding(
                    file=file_diff.path,
                    line=lineno,
                    rule_id="SEC003",
                    severity=Severity.HIGH,
                    source=FindingSource.STATIC,
                    title="Unsafe dynamic execution",
                    message="Dynamic code execution detected on added line.",
                    suggestion="Avoid eval()/exec(); use safe parsing alternatives.",
                )
            )
    return findings


def analyze_file_diff(file_diff: FileDiff, full_source: Optional[str] = None) -> List[ReviewFinding]:
    if not file_diff.path.endswith(".py") or not file_diff.added_lines:
        return []

    added_set = set(file_diff.added_lines.keys())

    if full_source is not None:
        try:
            tree = ast.parse(full_source)
            line_map = {i: i for i in range(1, len(full_source.splitlines()) + 2)}
            visitor = _ASTStaticVisitor(file_diff.path, line_map, added_set)
            visitor.visit(tree)
            return sorted(visitor.findings, key=lambda f: (f.line, f.rule_id))
        except SyntaxError:
            pass

    all_findings: List[ReviewFinding] = []
    parsed_any = False
    seen_keys: Set[Tuple[int, str]] = set()

    for hunk in file_diff.hunks:
        tree, line_map = _try_parse_hunk(hunk)
        if tree is None:
            continue
        parsed_any = True
        visitor = _ASTStaticVisitor(file_diff.path, line_map, set(hunk.added_lines.keys()))
        visitor.visit(tree)
        for finding in visitor.findings:
            key = (finding.line, finding.rule_id)
            if key not in seen_keys:
                seen_keys.add(key)
                all_findings.append(finding)

    if not parsed_any:
        all_findings.extend(_line_fallback_scan(file_diff))

    return sorted(all_findings, key=lambda f: (f.line, f.rule_id))
