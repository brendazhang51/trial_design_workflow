"""The skill folder: SKILL.md contract, section map, config template, discovery link."""

import re
from pathlib import Path

import yaml
from protocol_text import printed_label
from ts_inputs import load_config
from ts_reference import REFERENCE, SECTIONS, load_cards

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill/ts-domain"


def front_matter():
    text = (SKILL / "SKILL.md").read_text()
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md needs YAML front matter"
    return yaml.safe_load(match[1]), text


def test_skill_front_matter_and_references():
    meta, text = front_matter()
    assert meta["name"] == "ts-domain"
    assert "Use when" in meta["description"] and len(meta["description"]) <= 1024
    for path in re.findall(r"`((?:reference|scripts|templates)/[^`\s]+)`", text):
        assert (SKILL / path).exists(), path


def test_claude_code_discovers_the_skill():
    link = ROOT / ".claude/skills/ts-domain"
    assert link.is_symlink() and link.resolve() == SKILL.resolve()


def test_section_map_covers_every_card_section_and_parameter():
    text = (REFERENCE / "sections.md").read_text()
    headings = re.findall(r"^## (\w+)$", text, re.M)
    assert headings == list(SECTIONS)
    for card in load_cards(REFERENCE / "parameters.yaml"):
        assert card.tsparmcd in text, card.tsparmcd


def test_config_template_loads_and_elects_tier3_cards():
    config = load_config(SKILL / "templates/study_config.yaml")
    cards = {c.tsparmcd: c for c in load_cards(REFERENCE / "parameters.yaml")}
    assert (config.sdtmver, config.sdtigver, config.ct_release) == ("2.0", "3.4", "2026-09-25")
    assert all(cards[code].tier == 3 for code in config.tier3)


def test_printed_page_labels():
    assert printed_label("Protocol\nPage: 6 of 88\nbody\n6 of 88") == "6"
    assert printed_label("Header\ntext\n12") == "12"
    assert printed_label("body\n- 3 -") == printed_label("body\n\u2013 3 \u2013") == "3"
    assert printed_label("\u00a9 2021 Sponsor, Inc.   Page 60\n2021-11-29\nbody") == "60"
    assert printed_label("body\nProtocol ABC-123 Page 7/90") == "7"
    assert printed_label("Sponsor   Page 28\nbody\n1\n2") == "28"  # not a table cell
    middle = ["text"] * 20
    assert printed_label("\n".join([*middle, "as shown on Page 12", *middle])) is None
    assert printed_label("body\nBlood pressure 120/80") is None
    assert printed_label("Cover Page for Protocol\nNCT number NCT04074161") is None


def test_results_figure_regenerates_from_committed_counts():
    import importlib.util
    import json

    spec = importlib.util.spec_from_file_location("make_figures", ROOT / "tools/make_figures.py")
    figures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(figures)
    counts = json.loads((ROOT / "docs/figures/study-a-run.json").read_text())
    assert sum(counts["status"].values()) == counts["rows"]
    assert sum(counts["flag_cause"].values()) == counts["status"]["FLAG"]
    assert figures.svg(counts) == (ROOT / "docs/figures/study-a-run.svg").read_text()
