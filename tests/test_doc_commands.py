"""The commands and links in the READMEs and docs name things that exist.

The real ``cli.main`` parses each command with its work replaced, so nothing runs for real.
"""

import ast
import contextlib
import importlib.util
import io
import os
import re
import shlex
import socket
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import unquote, urlsplit

import pytest

from airline_research import cli
from airline_research.util import paths

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", *ROOT.glob("src/airline_research/**/README.md")]
DOCS = sorted([*DOCS, *ROOT.glob("docs/*.md")])
# These topic modules refuse some option mixes inside ``run``: keep it and replace its work.
KEPT_RUNS = {
    "ingest": "ingestion.run_all",
    "robustness": "robustness.run_all",
    "model_ulcc_matching": "run_ulcc_matching",
}
CODE_SPAN = re.compile(r"`((?:[^`\n]|\n(?![ \t]*\n))+)`")


class _WorkReached(BaseException):
    """A command got as far as its work. Not an ``Exception``, so ``main`` lets it through."""


def _reached(*args: object, **kwargs: object) -> None:
    raise _WorkReached


@pytest.fixture(autouse=True)
def stand_in_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stages = {name: replace(stage, run_all=_reached) for name, stage in cli._STAGES.items()}
    monkeypatch.setattr(cli, "_STAGES", stages)
    # ``clean --local-only`` calls the cleaners directly, not through the stage.
    monkeypatch.setattr(cli.cleaning, "run_all", _reached)
    find = cli._find_module

    def find_without_work(name: str) -> object:
        module = find(name)
        short = name.replace("-", "_")
        if module is None:
            return None
        if short not in KEPT_RUNS:
            return SimpleNamespace(add_arguments=module.add_arguments, run=_reached)
        owner, _, work = KEPT_RUNS[short].rpartition(".")
        monkeypatch.setattr(getattr(module, owner) if owner else module, work, _reached)
        return module

    monkeypatch.setattr(cli, "_find_module", find_without_work)
    # ``ingest`` signs in to the workspace before its work.
    monkeypatch.setattr("databricks.sdk.WorkspaceClient", MagicMock)
    # Real work that slipped through anyway would find no data and no network.
    monkeypatch.setattr(paths, "default_project_root", lambda: tmp_path)
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("network used"))


def _split_fences(text: str) -> tuple[str, list[tuple[int, str]]]:
    """The text with fenced blocks blanked, and the shell blocks' lines with ``\\`` joined."""
    prose, blocks, fenced, shell, pending = [], [], False, False, ""
    for number, line in enumerate(text.splitlines(), 1):
        marker = line.lstrip().startswith("```")
        if marker:
            language = line.strip()[3:].strip()
            fenced, shell = not fenced, language in ("", "bash", "sh", "shell", "console")
        elif fenced and shell:
            if line.endswith("\\"):
                pending += line[:-1]
            else:
                blocks.append((number, pending + line))
                pending = ""
        prose.append("" if fenced or marker else line)
    return "\n".join(prose), blocks


def _invocations(source: str, line: int) -> list[tuple[int, list[str]]]:
    """Each airline-research argv, and each ``python -m module`` as ``["-m", module]``."""
    lexer = shlex.shlex(source, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    for word in lexer:
        if set(word) <= set("();<>|&"):
            segments.append([])
        else:
            segments[-1].append(word)
    found = []
    for words in segments:
        if "airline-research" in words:
            found.append((line, words[words.index("airline-research") + 1 :]))
        elif "-m" in words[1:] and words[words.index("-m") - 1].startswith("python"):
            found.append((line, words[words.index("-m") :][:2]))
    return found


def commands(text: str) -> list[tuple[int, list[str]]]:
    """Commands in code blocks, in ``uv run`` inline code and in option tables."""
    prose, blocks = _split_fences(text)
    found = [command for line, source in blocks for command in _invocations(source, line)]
    for span in CODE_SPAN.finditer(prose):
        if span[1].split()[:2] == ["uv", "run"]:
            line = prose.count("\n", 0, span.start()) + 1
            # A bare ``uv run airline-research`` mentions the command rather than giving one.
            found += [c for c in _invocations(" ".join(span[1].split()), line) if c[1]]
    template: list[str] = []
    in_table = False
    for number, row in enumerate(prose.splitlines(), 1):
        cells = [cell.strip(" `") for cell in row.strip("| ").split("|")]
        if not row.startswith("|"):
            in_table = False
        elif cells[1:3] == ["TOPIC", "Options"]:
            template = [argv for line, argv in found if line < number and "TOPIC" in argv][-1]
            in_table = True
        elif in_table and cells[1].strip(":-"):
            argv = [cells[1] if word == "TOPIC" else word for word in template]
            options = [] if cells[2] == "none" else shlex.split(cells[2])
            found.append((number, argv + options))
    return found


def _rejection(argv: list[str]) -> str | None:
    """Why ``main`` refuses ``argv``, or None when it gets as far as the work."""
    # --help exits before unknown options are refused, so judge the command without it.
    judged = [word for word in argv if word not in ("--help", "-h")]
    if argv and not judged:
        return None
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stderr(stderr):
            cli.main(judged)
    except _WorkReached:
        return None
    except SystemExit as stop:
        if isinstance(stop.code, str):
            return stop.code
        return stderr.getvalue().strip().splitlines()[-1]
    return "returned without reaching any work"


def _command_problem(argv: list[str]) -> str | None:
    if argv[:1] == ["-m"]:
        return _module_problem(argv[1])
    stage = next((cli._STAGES[word] for word in argv if word in cli._STAGES), None)
    if stage is None or {"TOPIC", "NAME"}.isdisjoint(argv):
        return _rejection(argv)
    # A placeholder stands for whichever topic of the stage takes the command.
    why = [
        _rejection([topic if word in ("TOPIC", "NAME") else word for word in argv])
        for topic in stage.topics
    ]
    return None if None in why else f"no topic of the stage takes it: {why[0]}"


def _module_problem(name: str) -> str | None:
    """Why ``python -m name`` would do nothing or fail. Reads the source; does not run it."""
    try:
        spec = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        spec = None
    if spec is None or spec.origin is None:
        return f"no module named {name}"
    if spec.submodule_search_locations is not None:
        main = Path(spec.origin).with_name("__main__.py")
        return None if main.is_file() else f"package {name} has no __main__.py"
    for node in ast.parse(Path(spec.origin).read_text(encoding="utf-8")).body:
        if isinstance(node, ast.If) and "__name__" in ast.dump(node.test):
            return None
    return f"module {name} has no __main__ guard"


def links(text: str) -> list[tuple[int, str]]:
    prose = CODE_SPAN.sub(lambda span: "\n" * span[0].count("\n"), _split_fences(text)[0])
    found = re.finditer(r"\]\(([^)\s]+)", prose)
    return [(prose.count("\n", 0, m.start()) + 1, m[1]) for m in found]


def _link_problem(doc: Path, target: str) -> str | None:
    parts = urlsplit(target)
    if parts.scheme:
        return None
    file = doc.parent / unquote(parts.path) if parts.path else doc
    if not file.exists():
        return f"link to a missing file: {target}"
    if not parts.fragment or file.suffix != ".md":
        return None
    prose = _split_fences(file.read_text(encoding="utf-8"))[0]
    # GitHub's anchor of a heading: lower case, punctuation dropped, spaces to hyphens.
    headings = re.findall(r"(?m)^#{1,6} +(.+?) *$", prose)
    anchors = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}
    return None if parts.fragment in anchors else f"no heading for the anchor: {target}"


def problems(doc: Path) -> list[str]:
    text = doc.read_text(encoding="utf-8")
    found = [
        (
            line,
            f"`{'python' if argv[:1] == ['-m'] else 'airline-research'} {shlex.join(argv)}`: {why}",
        )
        for line, argv in commands(text)
        if (why := _command_problem(argv))
    ]
    found += [(line, why) for line, to in links(text) if (why := _link_problem(doc, to))]
    return [f"{doc.name}:{line}: {message}" for line, message in found]


@pytest.mark.parametrize("doc", DOCS, ids=lambda doc: doc.relative_to(ROOT).as_posix())
def test_doc_names_only_what_exists(doc: Path) -> None:
    assert problems(doc) == []


def test_extraction_finds_the_known_hard_cases() -> None:
    texts = [doc.read_text(encoding="utf-8") for doc in DOCS]
    found = {" ".join(argv) for text in texts for _, argv in commands(text)}
    assert any(links(text) for text in texts), "no link found in any doc"
    assert found >= {
        # The middle of an && chain.
        "robustness --only parallel-trends --outcomes"
        " log_average_fare log1p_t100_passengers log1p_departures",
        # Option table rows: with options, and with "none".
        "model --only ulcc_matching --no-prospective-controls"
        " --max-control-reuse 2 --balance-tolerance 0.1",
        "model --only ulcc_followup",
        # A placeholder, a comment to strip and a named-only topic.
        "model --only TOPIC --help",
        "ingest --only on_time",
        "model --only thesis_construction",
    }


RUN = "`uv run airline-research "
TABLE = f"{RUN}model --only TOPIC`\n\n| D | `TOPIC` | Options |\n| - | - | - |\n"
BROKEN = {
    "unknown-stage": (f"{RUN}train`", "invalid choice: 'train'"),
    "unknown-topic": (f"{RUN}model --only nope`", "invalid choice: 'nope'"),
    "unknown-option": (f"{RUN}clean --bogus`", "unrecognized arguments: --bogus"),
    "other-topics-option": (
        f"{RUN}model --only ulcc_exits --distance-penalty 0.5`",
        "needs --only ulcc_followup",
    ),
    "option-without-only": (f"{RUN}ingest --start-year 2023`", "--start-year needs --only"),
    "check-option-without-only": (f"{RUN}robustness --outcomes x`", "--outcomes needs --only"),
    "refused-by-run": (
        f"{RUN}model --only ulcc_matching --balance-tolerance 0.1`",
        "applies only with --no-prospective-controls",
    ),
    "help-hides-nothing": (f"{RUN}clean --bogus --help`", "unrecognized arguments: --bogus"),
    "no-topic-takes-it": (f"{RUN}model --only TOPIC --bogus`", "no topic of the stage"),
    "wrapped-inline": (f"{RUN}model\n--only nope`", "'nope'"),
    "after-and-and": ("```\nairline-research clean &&\n  airline-research train\n```", "'train'"),
    "continued-line": ("```bash\nairline-research clean \\\n  --bogus\n```", "--bogus"),
    "table-row": (f"{TABLE}| d | `ulcc_exits` | `--censor-mode x` |", "needs --only"),
    "no-main-guard": ("`uv run python -m airline_research.models.run_all`", "no __main__ guard"),
    "package-without-main": ("`uv run python -m airline_research.models`", "no __main__.py"),
    "missing-module": ("`uv run python -m airline_research.nope.run`", "no module named"),
    "missing-file": ("[x](nope.md)", "link to a missing file: nope.md"),
    "missing-own-anchor": ("# Title\n\n[x](#nope)", "no heading for the anchor: #nope"),
    "missing-repo-anchor": ("[x]({root}/README.md#nope)", "no heading for the anchor"),
}


@pytest.mark.parametrize(("text", "why"), BROKEN.values(), ids=BROKEN)
def test_broken_doc_is_reported(tmp_path: Path, text: str, why: str) -> None:
    doc = tmp_path / "doc.md"
    doc.write_text(text.replace("{root}", os.path.relpath(ROOT, tmp_path)), encoding="utf-8")
    (problem,) = problems(doc)
    assert why in problem


def test_working_forms_are_accepted(tmp_path: Path) -> None:
    repo = os.path.relpath(ROOT, tmp_path)
    doc = tmp_path / "doc.md"
    doc.write_text(
        f"""## A `b` heading
```bash
uv run airline-research ingest --only t100 --force   # don't skip
uv run airline-research model --only ulcc_exits \\
  --start-quarter 2021Q1 && mkdir -p out
uv run python -m pytest
uv run python -m json.tool
```
Any {RUN.strip()}` stage, {RUN}--help`, {RUN}robustness --only NAME --help`.
[a](#a-b-heading) [b]({repo}/README.md#quick-start) [c](https://x.invalid/#y)
""",
        encoding="utf-8",
    )
    assert problems(doc) == []


@pytest.mark.parametrize(
    "command",
    [
        "all",
        "all --local-only",
        "ingest",
        "clean",
        "clean --local-only",
        "model --only ulcc_exits",
        "model --only ulcc_matching",
    ],
)
def test_accepted_command_stops_before_its_work(command: str) -> None:
    with pytest.raises(_WorkReached):
        cli.main(command.split())
