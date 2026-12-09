"""Build the coursework DOCX: cover page + generated table of contents + body.

The repository has no LaTeX/weasyprint/soffice, so the deliverable is DOCX produced
by pandoc. The table of contents is generated from the body headings because pandoc
places its own TOC at the very start of the document, before the cover page.

Usage:
    python build_docx.py            # write build/course-report-zh.docx
    python build_docx.py --check    # verify inputs and fail on unfilled cover fields
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPORT_DIR = Path(__file__).resolve().parent
COVER = REPORT_DIR / "cover-zh.md"
BODY = REPORT_DIR / "course-report-zh.md"
BUILD_DIR = REPORT_DIR / "build"
OUTPUT = BUILD_DIR / "course-report-zh.docx"
MERGED = BUILD_DIR / "course-report-zh.md"

PLACEHOLDER = re.compile(r"<<[^>]+>>")
HEADING = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
# Appendix headings are not numbered, so they are excluded from the numbered TOC.
NUMBERED = re.compile(r"^\d+(\.\d+)*\s")

PAGE_BREAK = (
    "```{=openxml}\n"
    "<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>\n"
    "```"
)


@dataclass(frozen=True, slots=True)
class Problem:
    """One blocking issue found by ``--check``."""

    where: str
    detail: str

    def __str__(self) -> str:
        return f"{self.where}: {self.detail}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate only, write nothing")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--cover",
        type=Path,
        default=COVER,
        help="cover file to use instead of the tracked cover-zh.md",
    )
    args = parser.parse_args(argv)

    problems = collect_problems(args.cover)
    if args.check:
        for problem in problems:
            print(f"error: {problem}")
        if problems:
            return 1
        print("cover filled, images present, headings parseable")
        return 0

    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    return build(args.output, args.cover)


def collect_problems(cover: Path = COVER) -> list[Problem]:
    problems: list[Problem] = []
    if not cover.is_file():
        return [Problem(str(cover), "cover file is missing")]
    if not BODY.is_file():
        return [Problem(str(BODY), "report body is missing")]

    cover_text = cover.read_text(encoding="utf-8")
    for match in PLACEHOLDER.findall(cover_text):
        problems.append(Problem(cover.name, f"unfilled field {match}"))

    body_text = BODY.read_text(encoding="utf-8")
    for relative in IMAGE.findall(body_text):
        if re.match(r"^[a-z]+://", relative):
            continue
        target = (REPORT_DIR / relative).resolve()
        if not target.is_file():
            problems.append(Problem("course-report-zh.md", f"missing figure {relative}"))

    headings = [HEADING.match(line) for line in body_text.splitlines() if HEADING.match(line)]
    if not headings:
        problems.append(Problem("course-report-zh.md", "no level-2 headings found"))
    numbers = [
        match.group(2).split(" ")[0]
        for match in headings
        if match and NUMBERED.match(match.group(2))
    ]
    if len(numbers) != len(set(numbers)):
        problems.append(Problem("course-report-zh.md", "duplicate chapter numbers"))
    return problems


def build(output: Path, cover_path: Path = COVER) -> int:
    body = BODY.read_text(encoding="utf-8")
    cover = cover_path.read_text(encoding="utf-8")
    toc = render_toc(body)
    merged = f"{cover}\n\n{PAGE_BREAK}\n\n{toc}\n\n{PAGE_BREAK}\n\n{body}"
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    MERGED.write_text(merged, encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)

    command = [
        "pandoc",
        str(MERGED),
        "--from",
        "markdown+pipe_tables+raw_attribute",
        "--to",
        "docx",
        "--resource-path",
        str(REPORT_DIR),
        "--output",
        str(output),
    ]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        print(completed.stderr.strip(), file=sys.stderr)
        return completed.returncode
    print(f"written: {output}")
    return 0


def render_toc(body: str) -> str:
    lines = ["## 目录", ""]
    for raw in body.splitlines():
        match = HEADING.match(raw)
        if match is None:
            continue
        level = len(match.group(1))
        title = match.group(2).strip()
        if title in {"摘要", "Abstract"} or title.startswith("附录"):
            continue
        indent = "" if level == 2 else "    "
        lines.append(f"{indent}- {title}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
