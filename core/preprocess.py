"""Log preprocessing: internal line numbering and trimming of long logs.

Line numbers are an internal mechanism only. The model sees `L<n>: ...`
prefixes so it can point at lines precisely; the code then verifies each
cited line against the original log and shows the user the original text.
"""

from __future__ import annotations

import re

MAX_LINE_CHARS = 500
DEFAULT_MAX_LINES = 400
CONTEXT_RADIUS = 5
HEAD_LINES = 15
TAIL_LINES = 25

ERROR_PATTERN = re.compile(
    r"error|exception|traceback|fatal|fail|panic|critical|denied|refused|"
    r"timed? ?out|killed|exit(ed)? (code|status)|segfault|oom|caused by|\bat \S+\(",
    re.IGNORECASE,
)


def split_lines(log_text: str) -> list[str]:
    return log_text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n").split("\n")


def _clip(line: str) -> str:
    if len(line) <= MAX_LINE_CHARS:
        return line
    return line[:MAX_LINE_CHARS] + f" [... {len(line) - MAX_LINE_CHARS} chars clipped]"


def select_lines(lines: list[str], max_lines: int = DEFAULT_MAX_LINES) -> list[int]:
    """Return 0-based indices of lines to send to the model."""
    n = len(lines)
    if n <= max_lines:
        return list(range(n))

    keep: set[int] = set(range(min(HEAD_LINES, n))) | set(range(max(0, n - TAIL_LINES), n))
    for i, line in enumerate(lines):
        if ERROR_PATTERN.search(line):
            keep.update(range(max(0, i - CONTEXT_RADIUS), min(n, i + CONTEXT_RADIUS + 1)))

    selected = sorted(keep)
    if len(selected) > max_lines:
        # Too many matches: prefer the end of the log, where failures usually surface.
        head = [i for i in selected if i < HEAD_LINES]
        selected = head + selected[-(max_lines - len(head)):]
    return selected


def render_numbered(lines: list[str], max_lines: int = DEFAULT_MAX_LINES) -> str:
    """Render the log with 1-based `L<n>:` prefixes, collapsing skipped ranges."""
    out: list[str] = []
    prev = -1
    for i in select_lines(lines, max_lines):
        gap = i - prev - 1
        if gap > 0:
            out.append(f"[... {gap} lines omitted ...]")
        out.append(f"L{i + 1}: {_clip(lines[i])}")
        prev = i
    tail_gap = len(lines) - prev - 1
    if tail_gap > 0:
        out.append(f"[... {tail_gap} lines omitted ...]")
    return "\n".join(out)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()
