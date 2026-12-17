from __future__ import annotations

import os
from typing import Any

import pytest

from colony_agent import ChinchillaAgent
from colony_gui.agent_inspector import (
    INSPECTOR_WIDTH,
    AgentInspectorOverlay,
    _TAB_KEYS,
    build_inspector_data_from_agent,
    build_inspector_data_from_memorial,
)
from colony_gui.i18n import label as ui_label
from colony_gui.i18n import reset_language, set_language, tr
from colony_gui.swarm_analytics import FITNESS_UI_METRIC_KEYS, measure_max_fitness_label_width
from death_registry import DeathRegistry
from fitness import FitnessEvaluator
from genome import GenomeVector


@pytest.fixture(autouse=True)
def _russian_ui():
    from colony_gui.i18n import reset_language as _reset, set_language as _set

    _set("ru")
    yield
    _reset()


def _agent_fingerprint(agent: ChinchillaAgent) -> tuple[Any, ...]:
    return (
        agent.agent_id,
        round(float(agent.energy), 8),
        int(agent.lived_steps),
        str(agent.current_action),
        round(float(agent.affective_space.axes.get("stress", 0.0)), 8),
    )


def test_inspector_fitness_tab_present_ru_en() -> None:
    assert _TAB_KEYS[-1] == "fitness"
    assert ui_label("tab", "fitness") == "Фитнес"
    set_language("en")
    try:
        assert ui_label("tab", "fitness") == "Fitness"
    finally:
        reset_language()


def test_inspector_tab_labels_fit_inspector_width() -> None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    pygame.init()
    font_small = pygame.font.SysFont("Arial", 13)
    tab_w = INSPECTOR_WIDTH // len(_TAB_KEYS)
    overlay = AgentInspectorOverlay()
    for tab_key in _TAB_KEYS:
        text = ui_label("tab", tab_key)
        fitted = overlay._fit_text_to_width(text, font_small=font_small, max_width=max(8, tab_w - 8))
        assert font_small.size(fitted)[0] <= tab_w
    pygame.quit()


def test_inspector_fitness_row_matches_evaluator() -> None:
    agent = ChinchillaAgent(sex="F", generation=2)
    agent.lived_steps = 40
    data = build_inspector_data_from_agent(agent, display_name="Testy")
    evaluator = FitnessEvaluator()
    fitness = evaluator.evaluate(agent)

    assert data.fitness_row is not None
    row = data.fitness_row
    assert row.scalar_score == pytest.approx(evaluator.scalar_score(fitness))
    assert row.longevity == pytest.approx(fitness.longevity)
    assert row.affective_range == pytest.approx(fitness.affective_range)
    assert row.prediction_skill == pytest.approx(fitness.prediction_skill)
    assert row.stress_resilience == pytest.approx(fitness.stress_resilience)
    assert row.behavioral_diversity == pytest.approx(fitness.behavioral_diversity)
    assert row.learning_efficiency == pytest.approx(fitness.learning_efficiency)
    assert row.memory_quality == pytest.approx(fitness.memory_quality)


def test_inspector_fitness_build_does_not_mutate_agent() -> None:
    agent = ChinchillaAgent(sex="M")
    agent.lived_steps = 17
    agent.energy = 0.66
    before = _agent_fingerprint(agent)
    build_inspector_data_from_agent(agent, display_name="Stable")
    assert _agent_fingerprint(agent) == before


def test_inspector_fitness_labels_fit_column_width_ru_and_en() -> None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    pygame.init()
    font_small = pygame.font.SysFont("Arial", 13)
    col_width = measure_max_fitness_label_width(font_small)
    max_text_width = col_width - 8
    for lang in ("ru", "en"):
        set_language(lang)
        for key in FITNESS_UI_METRIC_KEYS:
            text = ui_label("fitness", key)
            assert font_small.size(text)[0] <= max_text_width
    reset_language()
    pygame.quit()


def test_inspector_fitness_tab_draw_live_and_deceased() -> None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    pygame.init()
    screen = pygame.Surface((INSPECTOR_WIDTH, 700), pygame.SRCALPHA)
    font = pygame.font.SysFont("Arial", 16)
    font_small = pygame.font.SysFont("Arial", 13)
    font_mono = pygame.font.SysFont("Courier New", 12)

    live_agent = ChinchillaAgent(sex="F")
    live_before = _agent_fingerprint(live_agent)
    live_overlay = AgentInspectorOverlay()
    live_overlay.open(build_inspector_data_from_agent(live_agent, display_name="Live"))
    live_overlay._active_tab = _TAB_KEYS.index("fitness")
    live_overlay.draw(screen, font, font_small, font_mono)
    assert _agent_fingerprint(live_agent) == live_before

    registry = DeathRegistry()
    dead = ChinchillaAgent(sex="F")
    dead.genome = GenomeVector.default()
    registry.register_birth(dead, 0.0)
    memorial = registry.register_death(dead, 100.0, {})
    dead_overlay = AgentInspectorOverlay()
    dead_overlay.open(build_inspector_data_from_memorial(memorial, display_name="Dead"))
    assert dead_overlay._data is not None
    assert dead_overlay._data.fitness_row is None
    dead_overlay._active_tab = _TAB_KEYS.index("fitness")
    dead_overlay.draw(screen, font, font_small, font_mono)

    set_language("en")
    assert "deceased" in tr("Фитнес рассчитывается только для живых агентов. Для умерших оценка недоступна.").lower()
    reset_language()

    pygame.quit()