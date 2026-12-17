"""Every registry gene has an EN and RU name, and the UI never shows the key."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import colony_agent  # noqa: F401  — puts the core src/ on sys.path
from colony_gui.agent_inspector import AgentInspectorOverlay, InspectorData
from colony_gui.genome_portrait import (
    GENE_REGISTRY as PORTRAIT_GENES,
    LINEAGE_TRACKED_GENES,
    LineageTrendPoint,
    _make_mutation,
    describe_lineage_trend,
)
from colony_gui.i18n import (
    TABLES,
    format_gene_row,
    gene_label,
    reset_language,
    set_language,
)
from colony_gui.swarm_analytics import ALL_TRACKED_GENES
from genome import GENE_KEYS, GENE_REGISTRY

GUI_ROOT = Path(__file__).resolve().parents[1] / "src" / "colony_gui"
DISPLAY_FILES = (
    "agent_inspector.py",
    "genome_portrait.py",
    "swarm_analytics.py",
    "swarm_analytics_overlay.py",
)
KEY_FALLBACK = re.compile(
    r"""label\(\s*['\"]lineage_gene['\"][^)]*,[^)]*\)""",
    re.DOTALL,
)


class _Font:
    def render(self, text: str, _antialias: bool, _color: object) -> str:
        return text


class _Surface:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def blit(self, rendered: str, _pos: tuple[int, int]) -> None:
        self.texts.append(str(rendered))


@pytest.fixture(autouse=True)
def _reset_ui_language():
    reset_language()
    yield
    reset_language()


def _labels(lang: str) -> dict[str, str]:
    return TABLES["lineage_gene"][lang]


def test_consolidation_portrait_matches_registry() -> None:
    row = PORTRAIT_GENES["lr_consolidation_threshold"]
    gene = GENE_REGISTRY["lr_consolidation_threshold"]
    assert row.default == pytest.approx(0.3)
    assert row.low == pytest.approx(0.1)
    assert row.high == pytest.approx(0.6)
    assert row.default == pytest.approx(float(gene.default))
    assert row.low == pytest.approx(float(gene.min_val))
    assert row.high == pytest.approx(float(gene.max_val))
    assert row.low_label == "легко консолидирует опыт в паттерны"
    assert row.high_label == "консолидирует только сильный опыт"


def test_every_registry_gene_has_distinct_en_and_ru_labels() -> None:
    en = _labels("en")
    ru = _labels("ru")
    registry = set(GENE_KEYS)
    assert len(GENE_KEYS) == 39
    assert registry <= set(en)
    assert registry <= set(ru)
    # Swarm analytics still tracks lr_alpha as the alias of lr_alpha_online.
    assert set(en) - registry == {"lr_alpha"}
    assert set(ru) == set(en)
    shown = set(PORTRAIT_GENES) | set(LINEAGE_TRACKED_GENES) | set(ALL_TRACKED_GENES)
    assert shown <= set(en)
    for key in sorted(registry | {"lr_alpha"}):
        assert en[key].strip()
        assert ru[key].strip()
        assert en[key] != ru[key]
        assert key not in en[key]
        assert key not in ru[key]
        assert "_" not in en[key]
        assert "_" not in ru[key]


def test_language_switch_changes_the_visible_name() -> None:
    for key in list(GENE_KEYS) + ["lr_alpha", "not_a_registry_gene"]:
        set_language("en")
        english = gene_label(key)
        row_en = format_gene_row(key, 0.25)
        set_language("ru")
        russian = gene_label(key)
        row_ru = format_gene_row(key, 0.25)
        assert english != russian
        assert key not in english
        assert key not in russian
        assert key not in row_en
        assert key not in row_ru
        assert english in row_en
        assert russian in row_ru
        if key == "not_a_registry_gene":
            assert english == "unknown gene"
            assert russian == "неизвестный ген"
        if key == "lr_alpha_online":
            assert english == "Learning rate"
            assert russian == "Темп обучения"


def test_gene_table_mutation_and_trend_hide_the_key() -> None:
    genes = {key: 0.2 for key in GENE_KEYS}
    genes["not_a_registry_gene"] = 1.0
    overlay = AgentInspectorOverlay()
    overlay._data = InspectorData(
        agent_id="gene-labels",
        display_name="Ada",
        is_deceased=False,
        sex="F",
        generation=1,
        parents=(None, None),
        age=1.0,
        lived_steps=1,
        cause_of_death="",
        genome_genes=genes,
    )
    overlay._genome_table_expanded = True
    points = [
        LineageTrendPoint("a", "G0", 0, {"lt_max_lifespan_factor": 1.0}, 0.1, 0.2, 10),
        LineageTrendPoint("b", "G1", 1, {"lt_max_lifespan_factor": 1.4}, 0.1, 0.2, 20),
    ]

    for lang, stress_token, valence_token in (
        ("en", "fades faster", "stable mood"),
        ("ru", "рассеивается быстрее", "стабильное настроение"),
    ):
        set_language(lang)
        table = _Surface()
        overlay._draw_genome_table_collapsible(table, _Font(), _Font(), _Font(), 0)
        blob = "\n".join(table.texts)
        for key in genes:
            assert key not in blob
        assert gene_label("af_baseline_adapt_rate") in blob
        assert gene_label("lr_alpha_online") in blob
        assert ("unknown gene" if lang == "en" else "неизвестный ген") in blob

        stress = _make_mutation("af_decay_stress", 0.80, 0.60, -0.20)
        valence = _make_mutation("af_decay_valence", 0.90, 0.97, 0.07)
        online = _make_mutation("lr_alpha_online", 0.03, 0.06, 0.03)
        mutations = _Surface()
        overlay._draw_mutation_effects(mutations, _Font(), _Font(), 0, [stress, valence, online])
        shown = "\n".join(mutations.texts)
        assert stress_token in shown
        assert valence_token in shown
        for key in ("af_decay_stress", "af_decay_valence", "lr_alpha_online"):
            assert key not in shown
        assert gene_label("lr_alpha_online") in shown

        trend = _Surface()
        overlay._draw_lineage_trend(trend, _Font(), _Font(), 0, points)
        trend_text = "\n".join(trend.texts)
        assert "lt_max_lifespan_factor" not in trend_text
        assert gene_label("lt_max_lifespan_factor") in trend_text
        description = describe_lineage_trend(points, "lt_max_lifespan_factor")
        assert "lt_max_lifespan_factor" not in description
        assert ("increasing" if lang == "en" else "усиливается") in trend_text


def test_display_sources_do_not_fall_back_to_the_technical_key() -> None:
    for name in DISPLAY_FILES:
        text = (GUI_ROOT / name).read_text(encoding="utf-8")
        assert KEY_FALLBACK.search(text) is None, name
        assert "{key:<" not in text
        assert 'gene_key.replace("_"' not in text
        assert "сдвиг гена {key}" not in text
        assert ".format(key=key)" not in text
