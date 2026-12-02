import ast

from app.diff_parser import parse_unified_diff
from app.test_generator import generate_tests_for_diff


def test_generates_valid_pytest_code_for_changed_function():
    diff = "\n".join([
        "diff --git a/services/pricing.py b/services/pricing.py",
        "--- /dev/null",
        "+++ b/services/pricing.py",
        "@@ -0,0 +1,6 @@",
        "+def apply_discount(price: float, rate: float) -> float:",
        "+    if price < 0:",
        "+        raise ValueError('price must be non-negative')",
        "+    return price * (1.0 - rate)",
    ])
    fd = parse_unified_diff(diff)[0]
    tests = generate_tests_for_diff(fd)
    assert len(tests) == 1
    assert tests[0].function_name == "apply_discount"
    assert "pytest.raises(ValueError)" in tests[0].test_code
    ast.parse(tests[0].test_code)
