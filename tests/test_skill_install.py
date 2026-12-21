"""The skill folder works when copied out of the repository, e.g. to ~/.claude/skills/.

These tests run `uv`, which downloads the locked packages if they are not cached.
"""

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from build_ts import main as build_in_repo
from pypdf import PdfWriter

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill/ts-domain"
STUDY = ROOT / "tests/fixtures/skill/study-synthetic"
USER_SCRIPTS = ["protocol_text.py", "build_ts.py"]


@pytest.fixture
def installed(tmp_path):
    """A copy of the skill under a path with a space, with no repository around it."""
    target = tmp_path / "my skills/ts-domain"
    shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns("__pycache__"))
    return target


def run_script(installed: Path, script: str, *args, cwd: Path):
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH")}
    command = ["uv", "run", "--locked", "--script", installed / "scripts" / script, *args]
    return subprocess.run(
        [str(part) for part in command], cwd=cwd, env=env, capture_output=True, text=True
    )


def test_installed_build_matches_the_repository_build(installed, tmp_path):
    inputs = ["--params", str(STUDY / "params.json"), "--config", str(STUDY / "study_config.yaml")]
    inputs += ["--text", str(STUDY / "protocol.txt")]
    result = run_script(
        installed, "build_ts.py", *inputs, "--output", "out/ts.xlsx", "--xpt", cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert build_in_repo([*inputs, "--output", str(tmp_path / "repo/ts.xlsx"), "--xpt"]) == 0
    for name in ("ts.xlsx", "ts.xpt"):
        assert (tmp_path / "out" / name).read_bytes() == (tmp_path / "repo" / name).read_bytes()


def test_installed_protocol_text_reads_a_pdf(installed, tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(tmp_path / "protocol.pdf")
    result = run_script(
        installed,
        "protocol_text.py",
        *["--pdf", "protocol.pdf", "--output", "out/protocol.txt"],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert "=== PDF page 1 (printed n/a) ===" in (tmp_path / "out/protocol.txt").read_text()


@pytest.mark.parametrize("script", USER_SCRIPTS)
def test_script_lock_agrees_with_the_repository_lock(script):
    def versions(path):
        return {p["name"]: p["version"] for p in tomllib.loads(path.read_text())["package"]}

    repo = versions(ROOT / "uv.lock")
    locked = versions(SKILL / "scripts" / f"{script}.lock")
    assert locked and locked == {name: repo.get(name) for name in locked}


def test_protocol_text_locks_fonttools_so_pypdf_can_decode_cff_fonts():
    lock = tomllib.loads((SKILL / "scripts/protocol_text.py.lock").read_text())
    assert "fonttools" in {p["name"] for p in lock["package"]}


def test_build_command_passes_the_protocol_text():
    text = (SKILL / "SKILL.md").read_text()
    assert re.search(r'build_ts\.py" [^`]*--text "<out>/protocol\.txt"', text)


def test_skill_instructions_do_not_depend_on_the_repository():
    text = (SKILL / "SKILL.md").read_text()
    assert "skill/ts-domain" not in text
    commands = re.findall(
        r'uv run --locked --script "\$\{CLAUDE_SKILL_DIR\}/scripts/(\w+\.py)"', text
    )
    assert sorted(commands) == sorted(USER_SCRIPTS)
