from __future__ import annotations

import re
from typing import List, Optional

from app.schemas import DiffHunk, FileDiff

HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def _strip_prefix(raw_path: str) -> str:
    cleaned = raw_path.strip().split("\t")[0].strip()
    if cleaned.startswith("a/") or cleaned.startswith("b/"):
        return cleaned[2:]
    return cleaned


def parse_unified_diff(diff_text: str) -> List[FileDiff]:
    files: List[FileDiff] = []
    current_file: Optional[FileDiff] = None
    current_hunk: Optional[DiffHunk] = None
    old_line = 0
    new_line = 0
    pending_old_path: Optional[str] = None

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("diff --git "):
            current_hunk = None
            parts = raw_line.split()
            b_path = _strip_prefix(parts[3]) if len(parts) >= 4 else ""
            current_file = FileDiff(path=b_path)
            files.append(current_file)
            pending_old_path = None
            continue

        if raw_line.startswith("--- "):
            pending_old_path = raw_line[4:].strip()
            if current_file is not None and pending_old_path == "/dev/null":
                current_file.is_new = True
            continue

        if raw_line.startswith("+++ "):
            new_path_raw = raw_line[4:].strip()
            if new_path_raw == "/dev/null":
                if current_file is not None:
                    current_file.is_deleted = True
                continue
            resolved_path = _strip_prefix(new_path_raw)
            if current_file is None:
                current_file = FileDiff(
                    path=resolved_path,
                    is_new=(pending_old_path == "/dev/null"),
                )
                files.append(current_file)
            else:
                current_file.path = resolved_path
                if pending_old_path == "/dev/null":
                    current_file.is_new = True
            continue

        if raw_line.startswith("Binary files "):
            current_hunk = None
            continue

        hunk_match = HUNK_HEADER_RE.match(raw_line)
        if hunk_match and current_file is not None:
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            new_start = int(hunk_match.group(3))
            new_count = int(hunk_match.group(4)) if hunk_match.group(4) is not None else 1
            old_line = old_start
            new_line = new_start
            current_hunk = DiffHunk(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                header=raw_line,
                lines=[],
                added_lines={},
                new_lines={},
            )
            current_file.hunks.append(current_hunk)
            continue

        if current_hunk is None or current_file is None:
            continue

        if raw_line.startswith("\\ No newline at end of file"):
            continue

        if raw_line.startswith("+"):
            content = raw_line[1:]
            current_hunk.lines.append(raw_line)
            current_hunk.added_lines[new_line] = content
            current_hunk.new_lines[new_line] = content
            current_file.added_lines[new_line] = content
            new_line += 1
        elif raw_line.startswith("-"):
            current_hunk.lines.append(raw_line)
            old_line += 1
        elif raw_line.startswith(" ") or raw_line == "":
            content = raw_line[1:] if raw_line.startswith(" ") else ""
            current_hunk.lines.append(raw_line)
            current_hunk.new_lines[new_line] = content
            old_line += 1
            new_line += 1

    return [f for f in files if not f.is_deleted and f.path]
