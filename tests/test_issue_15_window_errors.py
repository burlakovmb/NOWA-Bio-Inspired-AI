"""Issue #15: the desktop window reports what it cannot show, instead of an empty label that looks like calm.

Most tests need no screen: stand-ins take the place of the widgets. The last ones open the real window and are
skipped where Tk has no display.
"""

from __future__ import annotations

import math
import sys
import time
from operator import attrgetter
from types import SimpleNamespace

import pytest

tk = pytest.importorskip("tkinter")

import error_guard
import gui
from agent import Agent
from cortex import CortexMemory
from gui_i18n import PHRASES, set_language, tr
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory
from prediction_layer import PredictionLayer
from selector import ActionSelector
from self_model import SelfModel
from sleep import SleepManager


@pytest.fixture
def production(monkeypatch):
    """The mode of a user at the window: errors are logged and the window goes on."""
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    monkeypatch.setattr(error_guard, "_REPORTED", set())


@pytest.fixture(autouse=True)
def russian():
    set_language("ru")
    yield
    set_language("en")


@pytest.fixture(autouse=True)
def boxes(monkeypatch):
    """Message boxes wait for a click, so they only leave their text here."""
    shown = []
    for name in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(gui.messagebox, name, lambda *text, kind=name: shown.append((kind, *text)))
    return shown


def _broken(*args, **kwargs):
    raise RuntimeError("inside")


class Closed:
    """A part of the agent that fails whatever it is asked for."""

    def __getattr__(self, name):
        _broken()


def _reported_places(caplog):
    return [record.getMessage().split(" failed")[0] for record in caplog.records if record.name == "nowa.errors"]


class Widget:
    def __init__(self):
        self.text = ""

    def config(self, text=None, **options):
        self.text = self.text if text is None else text

    configure = config

    def cget(self, name):
        return self.text

    def insert(self, index, text, *tags):
        self.text += text

    def delete(self, *args):
        self.text = ""

    def winfo_width(self):
        return 100

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: None


class Root(Widget):
    """The event loop of a window: what is scheduled for now runs at once."""

    def __init__(self):
        super().__init__()
        self.later = []

    def winfo_exists(self):
        return True

    def winfo_children(self):
        return ()

    def after(self, delay, call):
        call() if delay == 0 else self.later.append(call)


def _agent():
    hippocampus, cortex, intents = NOWAHippocampus(max_experiences=64), CortexMemory(), IntentMemory()
    sleep = SleepManager(hippocampus, cortex, intents)
    agent = Agent(
        hippocampus, cortex, ActionSelector(actions=["помочь", "сказать_привет"]), sleep, intents,
        prediction_layer=PredictionLayer(), rng_seed=1,
    )
    for reward in (1.0, -1.0, 1.0):
        agent.step(["ctx"], reward=reward, dt=1.0)
    agent.init_autonomous_runtime()
    agent.autonomous_tick(1.0)
    return agent


class Window(gui.NOWAGUI):
    """The window without a screen: a widget that nobody created is a stand-in."""

    WIDGETS = ("_label", "_bar", "_display", "_stats", "_field")

    def __init__(self):
        self.root, self.agent = Root(), _agent()
        self.hippocampus, self.cortex = self.agent.hippocampus, self.agent.cortex
        self.selector, self.sleep_manager = self.agent.selector, self.agent.sleep_manager
        self.intent_memory, self.self_model = self.agent.intent_memory, SelfModel(self.agent)
        self.autonomous_runtime = self.agent.autonomous_runtime
        self.environment_interface = gui.GUIEnvironmentInterface()
        self.agent.set_environment_interface(self.environment_interface)
        self.realizer_with_selector = SimpleNamespace(convert_and_realize=lambda action, context: "да")
        self.chat_history, self.external_ui_busy, self.autonomous_lifecycle_running = [], False, True
        self.inspector_window = self.autonomous_errors_window = self.autonomous_errors_text = None
        self.last_action, self.last_context, self.last_process_time = "помочь", ["ctx"], time.time()
        self.autonomous_last_tick_wall_time = time.time()
        self.affective_space_bars, self.affective_space_value_labels = {"valence": Widget()}, {"valence": Widget()}
        self.affective_space_colors, self.feedback_var = {}, SimpleNamespace(get=lambda: 2, set=lambda value: None)

    def __getattr__(self, name):
        if name.endswith(self.WIDGETS):
            return self.__dict__.setdefault(name, Widget())
        raise AttributeError(name)


def _set(path, value=_broken):
    def breaks(window):
        *owners, name = path.split(".")
        owner = window
        for step in owners:
            owner = getattr(owner, step)
        setattr(owner, name, value)
    return breaks


def _affect(window):
    window.update_affect_display()
    assert window.readiness_label.text  # the lines below the broken one are shown


def _layers():
    """The layers that the affect panel shows: what they are called there and in the agent."""
    for title, name in (
        ("emotional memory", "emotional_memory"), ("expectations", "emotional_expectations"),
        ("regulation", "emotional_regulation"), ("stability", "stability_monitor"),
    ):
        yield f"Window {title}", (_set(f"agent.{name}.snapshot"), _affect)
        yield f"Window {title} summary", (_set(f"agent.{name}.describe_brief"), _affect)
        yield f"Window {title} details", (_set(f"agent.{name}.snapshot", lambda: Closed()), _affect)


def _failures_window(window):
    window.autonomous_runtime = Closed()
    window.autonomous_errors_window, window.autonomous_errors_text = Root(), Widget()


def _open_failures(window):
    window.autonomous_errors_text = None  # only the list for the header is read
    window._open_autonomous_errors_window()


# place: what breaks, and what the user does then
PLACES = {
    **dict(_layers()),
    "Window background": (_set("agent.affective_background.snapshot"), _affect),
    "Window affect": (_set("agent.affective_space.legacy_axes_snapshot"), _affect),
    "Window decision bias": (_set("agent.affective_space.decision_bias"), _affect),
    "Window affect speed": (_set("agent.affective_space.speed"), _affect),
    "Window emotions": (_set("agent.semantic_emotions.snapshot"), _affect),
    "Window emotions summary": (_set("agent.semantic_emotions.describe_brief"), _affect),
    "Window values": (_set("agent.value_layer.snapshot"), _affect),
    "Window values summary": (_set("agent.value_layer.snapshot", lambda: {"last_td_error": "x"}), _affect),
    "Window values details": (_set("agent.value_layer.snapshot", lambda: {"max_states": "x"}), _affect),
    "Window neuromodulators": (_set("agent.neuromodulators", Closed()), _affect),
    "Window lifetime": (_set("agent.get_lifetime"), _affect),
    "Window bar": (_set("agent.temporal", None), lambda window: window._update_bar(Widget(), "x", 0, 1, "", "")),
    "Window temporal levels": (_set("agent.temporal.get_levels"), lambda window: window.update_temporal_display()),
    "Window wakefulness": (
        _set("agent.wakefulness.get_statistics"), lambda window: window.update_wakefulness_display()
    ),
    "Window chains": (_set("sleep_manager.chain_memory.statistics"), lambda window: window.update_memory_display()),
    "Window external state": (
        _set("agent.get_external_interaction_state"), lambda window: window.update_external_interaction_display()
    ),
    "Window external feedback": (
        _set("agent.resolve_external_feedback"), lambda window: window.resolve_external_feedback_from_ui()
    ),
    "Window life tick": (_set("agent.autonomous_tick"), lambda window: window._autonomous_lifecycle_tick()),
    "Window older affect fields": (
        _set("agent._project_legacy_affect_from_affective_space"), lambda window: window._autonomous_lifecycle_tick()
    ),
    "Window life": (_set("update_stats"), lambda window: window._autonomous_lifecycle_tick()),
    "Window thought": (
        _set("autonomous_runtime", SimpleNamespace(internal_loop=SimpleNamespace(last_result=5))),
        lambda window: window._format_autonomous_internal_thought({"internal_cycle_triggered": True}),
    ),
    "Window thought confidence": (
        _set("last_action", None),
        lambda window: window._format_autonomous_internal_thought(
            {"internal_cycle_triggered": True, "internal_confidence": "x"}
        ),
    ),
    "Window agent autonomy": (_set("agent.init_autonomous_runtime"), lambda window: window._init_autonomous_runtime()),
    "Window novelty": (_set("hippocampus.experiences", Closed()), lambda window: window.process_input("да")),
    "Window answer": (_set("agent.step"), lambda window: window.process_input("да")),
    "Window language": (_set("update_stats"), lambda window: window._set_ui_language("en")),
    "Window failure journal": (_failures_window, lambda window: window._refresh_autonomous_errors_window()),
    "Window failure list": (_failures_window, _open_failures),
    "Window novelty episode": (
        lambda window: _set("path", Closed())(window.hippocampus.experiences[0]),
        lambda window: window.process_input("да"),
    ),
    "Window feedback": (_set("agent.apply_feedback_to_last_experience"), lambda window: window.submit_feedback()),
}


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place", PLACES)
def test_a_part_the_window_cannot_show_is_told(monkeypatch, caplog, place, strict):
    breaks, acts = PLACES[place]
    window = Window()
    breaks(window)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    if strict:
        with pytest.raises(Exception):
            acts(window)
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    acts(window)
    assert place in _reported_places(caplog)


def test_a_healthy_window_reports_nothing(production, caplog):
    window = Window()
    window.process_input("привет")
    window.submit_feedback()
    window._autonomous_lifecycle_tick()
    window._set_ui_language("en")
    assert _reported_places(caplog) == []
    assert window.chat_history[0] == "NOWA: да"


def test_the_life_of_the_window_goes_on_after_an_error_and_the_log_has_it_once(production, caplog):
    window = Window()
    window.agent.autonomous_tick = _broken
    for tick in range(3):
        window._autonomous_lifecycle_tick()
    assert len(window.root.later) == 3  # the next second is planned each time
    assert _reported_places(caplog) == ["Window life tick"]


def test_a_rating_that_is_lost_is_not_called_saved(production):
    window = Window()
    window.agent.apply_feedback_to_last_experience = _broken
    window.submit_feedback()
    assert "Ошибка: inside" in window.chat_history
    assert not any("Оценка сохранена" in line for line in window.chat_history)


def test_a_rating_with_nothing_to_rate_is_no_error_and_is_not_called_saved(production, caplog):
    window = Window()
    window.agent.apply_feedback_to_last_experience = lambda **kwargs: {"updated": False}
    window.submit_feedback()
    assert any("Оценка не записана в память" in line for line in window.chat_history)
    assert _reported_places(caplog) == []


def test_a_rating_the_agent_could_not_write_is_not_called_saved(production, caplog):
    window = Window()
    window.process_input("привет")
    window.agent.labile.apply_outcome = _broken
    window.submit_feedback()
    assert any("Оценка не записана в память" in line for line in window.chat_history)
    assert _reported_places(caplog) != []


def test_an_error_inside_the_nap_is_told(production, caplog, at_once):
    window = Window()
    window.agent.sleep = _broken
    window.take_sleep(1.0)
    assert "Ошибка: inside" in window.chat_history
    assert _reported_places(caplog) == ["Window nap"]


@pytest.mark.parametrize("kind", [tk.Entry, tk.Spinbox])
def test_everything_in_a_field_is_selected(kind):
    """The number of cycles in the sleep dialog is a Spinbox, and it is neither an Entry nor a Text."""
    field, bound, selected = kind.__new__(kind), {}, []
    field.bind = lambda keys, action, add=None: bound.setdefault(keys, action)
    field.selection_range = lambda *span: selected.append(span)
    Window()._bind_clipboard_shortcuts(field)
    assert bound["<Control-a>"](None) == "break"
    assert selected == [(0, tk.END)]


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place, act", [
    ("Window save", "save_state"), ("Window chat save", "save_chat"), ("Window nap", "take_sleep"),
])
def test_a_command_that_fails_is_told_to_the_user_and_to_the_log(monkeypatch, caplog, boxes, place, act, strict):
    window = Window()
    window.storage = Closed()
    window.chat_display.get = lambda *args: "строка"
    monkeypatch.setattr(gui.threading, "Thread", _broken)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    call = getattr(window, act)
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            call(1.0) if act == "take_sleep" else call()
        return
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    call(1.0) if act == "take_sleep" else call()
    assert _reported_places(caplog) == [place]
    assert boxes[-1][0] == "showerror" and "inside" in boxes[-1][-1]


# --- what the user types


def _typed(**fields):
    window = Window()
    for name, value in fields.items():
        setattr(window, f"external_{name}_var", SimpleNamespace(get=lambda value=value: value))
    return window


OBSERVATION = {"obs_source": "камера", "obs_payload": "{}", "obs_uncertainty": "0.2"}
ACTION = {
    "action_type": "wave", "action_params": "{}", "delay_steps": "0", "predicted_reward": "", "expected_prior": "0.5",
}


@pytest.mark.parametrize("field, text", [("obs_payload", "{"), ("obs_payload", "[1]"), ("obs_uncertainty", "x")])
def test_a_typo_in_an_observation_goes_to_the_user_and_not_to_the_log(caplog, boxes, field, text):
    window = _typed(**{**OBSERVATION, field: text})
    window.add_external_observation_from_ui()
    assert [box[0] for box in boxes] == ["showerror"]
    assert _reported_places(caplog) == [] and window.chat_history == []


@pytest.mark.parametrize("field, text", [
    ("action_type", ""), ("action_params", "{"), ("delay_steps", "x"), ("predicted_reward", "x"),
    ("expected_prior", "x"),
])
def test_a_typo_in_an_action_goes_to_the_user_and_not_to_the_log(caplog, boxes, field, text):
    window = _typed(**{**ACTION, field: text})
    window.execute_external_action_from_ui()
    assert [box[0] for box in boxes] == ["showerror"]
    assert _reported_places(caplog) == [] and window.external_ui_busy is False


def test_an_error_of_the_agent_in_an_observation_goes_to_both(production, caplog, boxes):
    window = _typed(**OBSERVATION)
    window.agent.observe_external_input = _broken
    window.add_external_observation_from_ui()
    assert boxes[0][-1] == "inside"
    assert _reported_places(caplog) == ["Window observation"]


@pytest.fixture
def at_once(monkeypatch):
    """A worker thread runs to its end where it is started."""
    class Thread:
        def __init__(self, target, args=(), daemon=None):
            self.start = lambda: target(*args)
    monkeypatch.setattr(gui.threading, "Thread", Thread)


@pytest.mark.parametrize("strict", [True, False], ids=["strict", "production"])
@pytest.mark.parametrize("place, method, act, told", [
    ("Window action", "execute_external_action", "execute_external_action_from_ui", "[ВНЕШН] ошибка действия: inside"),
    ("Window poll", "poll_external_observation_once", "poll_external_observation_from_ui",
     "[ВНЕШН] ошибка опроса: inside"),
])
def test_an_error_in_a_worker_is_told_and_gives_the_buttons_back(
    monkeypatch, caplog, at_once, place, method, act, told, strict
):
    window = _typed(**ACTION)
    setattr(window.agent, method, _broken)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    if strict:
        with pytest.raises(RuntimeError, match="inside"):
            getattr(window, act)()
    else:
        monkeypatch.delenv("NOWA_STRICT_ERRORS")
        getattr(window, act)()
        assert _reported_places(caplog) == [place]
    assert window.chat_history == [told]
    assert window.external_ui_busy is False


def test_the_workers_still_do_their_work(at_once):
    window = _typed(**{**ACTION, "action_params": '{"reward": 0.5}'})
    window.execute_external_action_from_ui()
    window.poll_external_observation_from_ui()
    assert window.chat_history[0].startswith("[ВНЕШН] действие=wave -> награда=+0.50, успех=0.75")
    assert window.chat_history[1].startswith("[ВНЕШН] получено наблюдение: источник=gui_environment")


def _environment(**parameters):
    answer = gui.GUIEnvironmentInterface().execute(SimpleNamespace(parameters=parameters))
    return answer["reward"], answer["success_probability"], answer["latency"]


@pytest.mark.parametrize("typed, answer", [
    ({}, (0.0, 0.5, 0.02)), ({"reward": 1}, (1.0, 1.0, 0.02)), ({"reward": -7}, (-1.0, 0.0, 0.02)),
    ({"reward": -math.inf}, (-1.0, 0.0, 0.02)),
    ({"reward": "0.5", "success_probability": 0.1, "latency": -1}, (0.5, 0.1, 0.0)),
])
def test_the_environment_of_the_window_answers_as_before(typed, answer):
    assert _environment(**typed) == answer


@pytest.mark.parametrize("typed", [{"success_probability": math.nan}, {"latency": math.nan}])
def test_a_nan_typed_as_another_number_is_the_usual_one(production, caplog, typed):
    assert _environment(**typed) == (0.0, 0.5, 0.02)
    assert len(caplog.records) == 1


def test_a_nan_typed_as_a_reward_teaches_nothing(production, at_once):
    """It was the largest reward. A 0 in its place would be a lesson too: that the action brings nothing."""
    window = _typed(**{**ACTION, "action_params": '{"reward": NaN}'})
    window.execute_external_action_from_ui()
    assert window.chat_history[0].startswith("[ВНЕШН] действие=wave -> награда=?, успех=0.50")
    window.agent.sleep(cycles=1)
    assert window.agent.external_interaction_layer.strategy_logits == {}


def test_text_typed_as_a_reward_fails_the_action_and_teaches_nothing(production, at_once):
    """It was a neutral reward of 0, and the agent learned from it."""
    window = _typed(**{**ACTION, "action_params": '{"reward": "много"}'})
    window.execute_external_action_from_ui()
    assert window.chat_history[0].startswith("[ВНЕШН] ошибка действия: could not convert string to float")
    window.agent.sleep(cycles=1)
    assert window.agent.external_interaction_layer.strategy_logits == {}


def test_a_nan_typed_as_a_belief_is_as_likely_as_not(production, at_once):
    """It was a certain belief."""
    window, beliefs = _typed(**{**ACTION, "expected_prior": "nan"}), []
    build = window.agent.external_interaction_layer.build_action
    window.agent.external_interaction_layer.build_action = lambda **kwargs: (
        beliefs.append(kwargs["expected_outcome"].prior) or build(**kwargs))
    window.execute_external_action_from_ui()
    assert beliefs == [0.5]


def test_a_new_agent_starts_with_the_habits_of_the_dataset():
    """The guard of the waking learning refused all of them, and the window said that they were loaded."""
    window = Window()
    window.realization_memory, window.intent_memory = gui.RealizationMemory(), IntentMemory()
    window._load_initial_realizations()
    known = {trace.intent_type for trace in window.intent_memory.traces.values()}
    assert known == {habit["action"] for habit in gui.load_habits_from_datasets()} != set()


def test_starting_habits_that_cannot_be_read_are_told(production, monkeypatch, caplog):
    monkeypatch.setattr(gui, "load_realizations_from_datasets", _broken)
    Window()._load_initial_realizations()
    assert _reported_places(caplog) == ["Window first habits"]


def test_a_phrase_without_its_values_is_told(production, caplog):
    phrase = next(key for key in PHRASES if "{error}" in key)
    assert "{error}" in tr(phrase, other=1)
    assert _reported_places(caplog) == ["Window phrase"]


# --- the real window


CLIPBOARD = """
    set ::clip ""
    proc clipboard {what args} {
        switch $what {
            clear {set ::clip ""}
            append {append ::clip [lindex $args end]}
            get {if {$::clip eq ""} {error "CLIPBOARD selection doesn't exist"}; return $::clip}
        }
    }
"""


@pytest.fixture
def screen(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(f"Tk has no display here: {error}")
    root.tk.eval(CLIPBOARD)  # the real one belongs to the user, and to every program that runs meanwhile
    monkeypatch.chdir(tmp_path)  # saves go there
    failed = []
    root.report_callback_exception = lambda kind, error, trace: failed.append(error)
    window = gui.NOWAGUI(root, lang="ru")
    window.autonomous_tick_interval_ms = 200
    window.failed = failed
    yield window
    try:
        window._on_close()
    except tk.TclError:
        pass


def _live(window, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        window.root.update()
        time.sleep(0.01)


def test_the_real_window_works_in_strict_mode(screen, boxes):
    window = screen
    window.process_input("привет")
    window.feedback_var.set(2)
    window.submit_feedback()
    window.open_inspector()
    window.open_sleep_dialog()
    window.load_dataset_dialog()
    window._open_autonomous_errors_window()
    _live(window)
    window._set_ui_language("en")
    window.save_state()
    window.load_state()
    window.save_chat()
    _live(window)
    assert window.failed == []
    assert [box[0] for box in boxes] == ["showinfo", "showinfo"]
    assert window.autonomous_runtime.snapshot()["tick_count"] > 0


INSPECTOR = {
    "Inspector sleep chains": "sleep_manager.chain_memory.statistics",
    "Inspector affect speed": "agent.affective_space.speed",
    "Inspector emotions summary": "agent.semantic_emotions.describe_brief",
    "Inspector emotions": "agent.semantic_emotions.snapshot",
    "Inspector stability": "agent.stability_monitor.snapshot",
    "Inspector values": "agent.value_layer.snapshot",
    "Inspector autonomy": "autonomous_runtime.snapshot",
    "Inspector self model": "self_model.get_regulatory_readiness_report",
}


def _broken_for_the_inspector(real):
    """The state of the agent asks some of these too, and the inspector shows that state first."""
    def call(*args, **kwargs):
        return _broken() if sys._getframe(1).f_code.co_name == "open_inspector" else real(*args, **kwargs)
    return call


@pytest.mark.parametrize("place", INSPECTOR)
def test_the_inspector_opens_without_a_broken_part(screen, monkeypatch, caplog, place):
    window = screen
    window.autonomous_lifecycle_running = False
    _set(INSPECTOR[place], _broken_for_the_inspector(attrgetter(INSPECTOR[place])(window)))(window)
    monkeypatch.setattr(error_guard, "_REPORTED", set())
    with pytest.raises(RuntimeError, match="inside"):
        window.open_inspector()
    monkeypatch.delenv("NOWA_STRICT_ERRORS")
    window.open_inspector()
    assert place in _reported_places(caplog)
    assert window.inspector_window.winfo_exists()


def _button(window, text):
    for child in window.winfo_children():
        if isinstance(child, tk.Button) and child.cget("text") == tr(text):
            return child
        found = _button(child, text)
        if found is not None:
            return found
    return None


@pytest.mark.parametrize("place, opens, dialog, button, broken", [
    ("Window sleep", "open_sleep_dialog", "sleep_window", "🌙 Начать консолидацию", "agent.sleep"),
    ("Window datasets", "load_dataset_dialog", "dataset_window", "Загрузить из datasets", "_add_experiences_to_agent"),
])
def test_a_dialog_that_fails_is_told_to_the_user_and_to_the_log(
    screen, production, caplog, boxes, place, opens, dialog, button, broken
):
    window = screen
    window.autonomous_lifecycle_running = False
    getattr(window, opens)()
    _set(broken)(window)
    _button(getattr(window, dialog), button).invoke()
    assert _reported_places(caplog) == [place]
    assert boxes[-1][0] == "showerror" and "inside" in boxes[-1][-1]


def test_a_save_comes_back_through_the_window(screen, boxes):
    window = screen
    window.process_input("привет")
    window.save_state()
    window.hippocampus.experiences.clear()
    window.load_state()
    listbox = next(child for child in window.load_window.winfo_children() if isinstance(child, tk.Listbox))
    listbox.selection_set(0)
    _button(window.load_window, "Загрузить").invoke()
    assert [box[0] for box in boxes] == ["showinfo", "showinfo"]
    assert len(window.hippocampus.experiences) == 1


@pytest.mark.parametrize("kind", [tk.Entry, tk.Spinbox])
def test_the_clipboard_of_the_window(screen, kind):
    window, pressed = screen, {}
    _live(window, 0.2)
    assert window.input_field.bind("<Control-c>")
    field = kind(window.root)
    field.pack()
    # Tk gives a key only to the program in front, so the test calls what is bound to it.
    field.bind = lambda keys, action, add=None: pressed.setdefault(keys, action)
    window._bind_clipboard_shortcuts(field)
    field.delete(0, tk.END)
    field.insert(0, "слово")
    pressed["<Control-a>"](None)
    pressed["<Control-c>"](None)
    assert window.root.clipboard_get() == "слово"
    pressed["<Control-x>"](None)
    assert field.get() == ""
    pressed["<Control-v>"](None)
    assert field.get() == "слово"
    field.selection_clear()
    pressed["<Control-c>"](None)  # nothing is selected: no error
    pressed["<Control-x>"](None)
    window.root.clipboard_clear()
    pressed["<Control-v>"](None)  # nothing to paste: no error
    window.root.update()
    assert field.get() == "слово" and window.failed == []


def test_a_window_closed_by_the_user_is_no_error(screen):
    window = screen
    window._open_autonomous_errors_window()
    window.open_inspector()
    window.inspector_window.destroy()
    window.autonomous_errors_window.destroy()
    window._refresh_autonomous_errors_window()
    window._set_ui_language("en")
    window._open_autonomous_errors_window()
    _live(window)
    assert window.failed == []
