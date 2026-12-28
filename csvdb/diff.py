"""Line-based side-by-side diff rendering."""

from __future__ import annotations

import difflib


def build_side_by_side_diff(original: str, edited: str) -> tuple[list[str], list[str], int, int]:
    """Return aligned left/right diff rows plus added/deleted line counts."""
    old_lines = original.split("\n")
    new_lines = edited.split("\n")
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    left: list[str] = []
    right: list[str] = []
    added = 0
    deleted = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for line in old_lines[i1:i2]:
                left.append("  " + line)
                right.append("  " + line)
        elif tag == "replace":
            old_chunk = old_lines[i1:i2]
            new_chunk = new_lines[j1:j2]
            for offset in range(max(len(old_chunk), len(new_chunk))):
                if offset < len(old_chunk):
                    left.append("- " + old_chunk[offset])
                    deleted += 1
                else:
                    left.append("  ")
                if offset < len(new_chunk):
                    right.append("+ " + new_chunk[offset])
                    added += 1
                else:
                    right.append("  ")
        elif tag == "delete":
            for line in old_lines[i1:i2]:
                left.append("- " + line)
                deleted += 1
                right.append("  ")
        elif tag == "insert":
            for line in new_lines[j1:j2]:
                left.append("  ")
                right.append("+ " + line)
                added += 1
    return left, right, added, deleted
