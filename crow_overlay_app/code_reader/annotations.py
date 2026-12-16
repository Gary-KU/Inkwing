"""Map generated explanations back onto original, unmodified source rows."""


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


def annotate(source: str, result: dict) -> tuple[str, list[int | None]]:
    """Build a view and map visible rows back to source rows. None denotes a note."""
    start, end = comment_format(result["language"])
    rows, numbers = [], []
    for i, line in enumerate(source.split("\n"), 1):
        note = result["comments"].get(i)
        if note:
            indent = line[: len(line) - len(line.lstrip(" \t"))]
            if end:
                note = note.replace("*/", "* /").replace("--", "—")
            if note.endswith("\\"):
                note += "。"
            rows.append(indent + start + note + end)
            numbers.append(None)
        rows.append(line)
        numbers.append(i)
    return "\n".join(rows), numbers
