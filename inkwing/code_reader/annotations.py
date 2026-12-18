"""Map generated explanations back onto original, unmodified source rows."""

from typing import NotRequired, TypedDict


class Explanation(TypedDict):
    """Validated notes keyed by the original one-based source line numbers."""

    language: str
    summary: str
    comments: dict[int, str]
    local: NotRequired[bool]


def comment_format(language: str) -> tuple[str, str]:
    """Return comment delimiters, or a display-only marker for unsupported formats."""
    lang = language.lower().strip()
    if lang in (
        "c",
        "c++",
        "c/c++",
        "cpp",
        "c#",
        "java",
        "javascript",
        "typescript",
        "go",
        "golang",
        "rust",
        "kotlin",
        "swift",
        "php",
        "dart",
        "jsx",
        "tsx",
        "verilog",
        "systemverilog",
        "scala",
        "objective-c",
        "js",
        "ts",
    ):
        return "// ", ""
    if lang in (
        "python",
        "python 3",
        "shell",
        "sh",
        "bash",
        "zsh",
        "powershell",
        "perl",
        "r",
        "ruby",
        "yaml",
        "toml",
        "makefile",
        "dockerfile",
    ):
        return "# ", ""
    if lang in ("sql", "lua", "haskell", "vhdl"):
        return "-- ", ""
    if lang in ("css", "scss"):
        return "/* ", " */"
    if lang in ("html", "xml"):
        return "<!-- ", " -->"
    return "▸ ", ""  # display-only notes for formats such as JSON


def annotate(source: str, result: Explanation) -> tuple[str, list[int | None]]:
    """Build a view and map visible rows back to source rows. None denotes a note."""
    start, end = comment_format(result["language"])
    rows, numbers = [], []
    for line_number, line in enumerate(source.split("\n"), 1):
        note = result["comments"].get(line_number)
        if note:
            indent = line[: len(line) - len(line.lstrip(" \t"))]
            if end:
                note = note.replace("*/", "* /").replace("--", "—")
            if note.endswith("\\"):
                note += "。"
            rows.append(indent + start + note + end)
            numbers.append(None)
        rows.append(line)
        numbers.append(line_number)
    return "\n".join(rows), numbers
