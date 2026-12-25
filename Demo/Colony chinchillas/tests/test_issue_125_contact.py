"""Issue #125, phase 2: an episode remembers which neighbour the animal perceived in contact when things changed."""

import pytest

from agent_knowledge import PerceivedOther, PublicState
from colony_agent import ChinchillaAgent


def seen(agent_id: str, category: str) -> PerceivedOther:
    public = PublicState(
        agent_id=agent_id, name=agent_id, position="floor", affect_tone="calm", current_action="idle",
        is_receptive=False, sex="F", age_category="adult", scent_signature=agent_id,
    )
    return PerceivedOther(agent_id=agent_id, category=category, public_state=public, known=None)


def bout(animal: ChinchillaAgent, act: str, context: list, others: list) -> None:
    """The animal senses the context, acts, and the neighbours are gone when the bout ends."""
    animal.perceived_others = [seen(*other) for other in others]
    animal._exclusive_action_timer = 0.0
    animal.current_action = act
    animal._record_executed_action(
        dt=0.05, executed=act, reward=0.1, context_events=context, decided_action=act, overridden=False,
        override_source=None, novelty=0.0, conflict=0.0, intensity=1.0, commit_affect=None,
    )
    animal.perceived_others = []
    if animal._hold_commit is not None:
        animal.restore_action_hold(animal.export_action_hold())
        animal._finish_action_hold(interrupted=False)


@pytest.mark.parametrize("hold", [True, False])
@pytest.mark.parametrize(
    "others, expected",
    [([], None), ([("a", "nearby")], None), ([("a", "nearby"), ("b", "contact"), ("c", "contact")], "b")],
)
def test_the_episode_keeps_the_neighbour_in_contact(hold, others, expected):
    animal = ChinchillaAgent(agent_id="me", name="Me", sex="F", rng_seed=1)
    animal.action_hold = hold
    bout(animal, "eat", ["zone:floor"], [("z", "contact")])
    bout(animal, "rest", ["zone:floor", "social_contact:1"], others)
    before, now = animal.hippocampus.experiences[-2:]
    assert getattr(before, "contact_at_change", None) == expected
    assert not hasattr(now, "contact_at_change")
