from app.diff_parser import parse_unified_diff


def test_parse_unified_diff_tracks_added_lines_and_ignores_deleted_files():
    diff = "\n".join([
        "diff --git a/app/calc.py b/app/calc.py",
        "--- a/app/calc.py",
        "+++ b/app/calc.py",
        "@@ -10,3 +10,4 @@ def add(a, b):",
        "     total = a + b",
        "-    return total",
        "+    if total < 0:",
        "+        return 0",
        "+    return total",
        "diff --git a/old.py b/old.py",
        "--- a/old.py",
        "+++ /dev/null",
        "@@ -1,2 +0,0 @@",
        "-x = 1",
    ])
    parsed = parse_unified_diff(diff)
    assert len(parsed) == 1
    assert parsed[0].path == "app/calc.py"
    assert sorted(parsed[0].added_lines.keys()) == [11, 12, 13]
    assert parsed[0].added_lines[11].strip() == "if total < 0:"
