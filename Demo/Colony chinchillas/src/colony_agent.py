"""Core colony agent with perception, social behavior and reproduction."""

from __future__ import annotations

import hashlib
import logging
import math
import random
import re
import sys
import time
import uuid
from pathlib import Path

ROOT_SRC_PATH = Path(__file__).resolve().parents[3] / "src"
if str(ROOT_SRC_PATH) not in sys.path:
    sys.path.insert(0, str(ROOT_SRC_PATH))

from agent import Agent
from agent_factory import AgentConfig, AgentFactory
from colony_behavior_profile import (
    ColonyBehaviorProfile,
    UnconditionedReflex,
    load_colony_behavior_profile,
)
from cortex import CortexMemory
from genome import GenomeVector
from hippocampus import NOWAHippocampus
from intent_memory import IntentMemory, IntentTrace
from labile_layer import PlasticityConfig
from learning_guard import initializing
from mortality import MortalitySystem
from reproduction import ReproductiveSystem, compute_compatibility
from selector import ActionSelector
from sleep import SleepManager
from wakefulness import WakefulnessState

from agent_knowledge import (
    HearsayItem,
    InteractionEpisode,
    KnownAgent,
    PerceivedOther,
    PublicState,
    confidence_factors,
)
from colony_action_durations import resolve_action_hold, sample_action_duration
from config_colony import (
    COLONY_MAX_LIFESPAN_AGE_S,
    COLONY_MAX_LIFESPAN_STEPS,
    GESTATION_S,
    JUVENILE_BLOCKED_OFFERS,
    MATURITY_AGE_S,
    NAME_POOL,
    OFFER_COOLDOWNS,
    OFFER_TIMEOUT_S,
    PHYSIOLOGY_AS_POLICY,
    RESOURCE_CONSUMPTION_MULTIPLIER,
    UNMET_HUNGER_ENERGY_PER_S,
    UNMET_SLEEP_ENERGY_PER_S,
    UNMET_THIRST_ENERGY_PER_S,
)
from heat_cycle import HeatCycle
from colony_reproduction_helpers import choose_litter_size
from sensor_system import ADJACENT_ZONES, NEIGHBOURS, ZONES, is_same_or_adjacent, within_zone_horizon
from shared_resources import SharedResources
from social_layer import PendingOffer
from social_offers import SOCIAL_OFFER_TYPES, SocialOffer, SocialResponse


COLONY_BEHAVIOR_PROFILE = load_colony_behavior_profile()
COLONY_ACTIONS = list(COLONY_BEHAVIOR_PROFILE.base_abilities)

SLEEP_WAKEFULNESS_THRESHOLD = 0.7
SLEEP_HYSTERESIS = 0.7
SLEEP_CRITICAL_THRESHOLD = 0.9
# Historical per-tick floor. Not applied: a fixed physiological slice on
# every tick made short steps restore energy and Process S faster than a
# long step covering the same simulation second. Recovery is
# ``dt * SLEEP_RECOVERY_DURATION_FACTOR``.
SLEEP_MIN_RECOVERY_DURATION_S = 30.0
SLEEP_RECOVERY_DURATION_FACTOR = 9.0
SLEEP_CONSOLIDATION_INTERVAL_S = 900.0
SLEEP_MAX_CONSOLIDATION_CYCLES_PER_TICK = 2
WAKEFULNESS_ACCUMULATION_FACTOR = 30.0
# ``dr_perception_radius_factor`` becomes a horizon in steps on ADJACENT_ZONES.
# At or below the first cut the animal sees only its own zone. Above the
# second cut it sees zones up to two steps away. Between the cuts, and when
# the gene is missing, the horizon is one step: its own zone and the next.
PERCEPTION_RADIUS_OWN_ZONE_MAX = 0.75
PERCEPTION_RADIUS_TWO_STEP_ABOVE = 1.25
# UI speed 1 uses this step (colony_gui.app.SIM_BASE_STEP_S). A faster
# setting stretches one decision over a longer dt. The body still
# integrates in these slices, so rest and cost stay on the 1x clock.
COLONY_BODY_STEP_S = 1.0 / 12.0
# Neonatal energy matches EnergySystem's rested start (1.0). A kit does not
# inherit the parents' current balance: that is metabolic state, not an allele.
NEWBORN_ENERGY = 1.0
STUCK_MOVE_TIMEOUT_S = 10.0
MIN_ACTION_MOVE_INTERVAL_S = 1.25
# A walk to a bowl or the waterer is held this long, then the core chooses again.
TRAVEL_GOAL_TIMEOUT_S = 15.0
RESOURCE_BLOCK_FEEDBACK_COOLDOWN_S = 4.0
WHEEL_RUN_MAX_CONTINUOUS_S = 18.0
HUNGER_NEED_THRESHOLD = 0.6
HUNGER_CRITICAL_THRESHOLD = 0.85
THIRST_NEED_THRESHOLD = 0.58
THIRST_CRITICAL_THRESHOLD = 0.82
# Eat and drink relieve the need before the unmet-need penalty starts.
# Below availability there is still no relief (the portion rule).
HUNGER_AVAILABILITY_THRESHOLD = 0.50
THIRST_AVAILABILITY_THRESHOLD = 0.48
HUNGER_ACCUMULATION_PER_S = 0.0035
THIRST_ACCUMULATION_PER_S = 0.0045
EAT_RELIEF = 0.48
DRINK_RELIEF = 0.62
# Full dust-bath bout. Same impulse units as groom_self (stress -0.05,
# valence +0.05): a dedicated sand bath is a longer comfort bout, so the
# integrated drop is larger, still on the same affect scale. Not a
# biological measurement.
DUST_BATH_CALMING_STRESS = -0.08
DUST_BATH_CALMING_VALENCE = 0.06
DUST_BATH_CALMING_INTENSITY = 0.35
# Held actions whose bout clock starts only at the resource.
HOLD_AT_RESOURCE_ACTIONS = frozenset({"eat", "drink", "dust_bath"})
# Penalty-band hunger or thirst raises stress as a rate, including while
# the animal is trying to drink from an empty waterer. The impulse is
# stress_per_s * dt, so 1x and 5x reach the same axis at the same sim time.
HUNGER_PENALTY_STRESS_PER_S = 0.035
THIRST_PENALTY_STRESS_PER_S = 0.035
MOUNT_DISPLAY_INITIATOR_MIN_AFFINITY = 0.22
MOUNT_DISPLAY_ACCEPT_MIN_AFFINITY = 0.18
MOUNT_DISPLAY_ESTRUS_MIN_VALUE = 0.35
MOUNT_DISPLAY_MIN_DRIVE_SCORE = 0.20
# Added to an already eligible mount_display score. It never rejects a partner.
COMPATIBILITY_WEIGHT = 0.25

# Energy penalties when resources are missing (per metabolism tick ~1s)
RESOURCE_MISSING_ENERGY_PENALTY_PER_S = 0.02
WATER_MISSING_ENERGY_PENALTY_PER_S = 0.015
# Bite and sip stop at these floors. Stock at or below them is inaccessible
# crumbs or drops, so the empty-resource penalty uses the same floors.
FOOD_BITE_STOCK_FLOOR = 0.05
WATER_SIP_STOCK_FLOOR = 0.02

# A bark is an event, not a stress level. Chinchilla contact calls follow an
# acute rise (about a fifth of the axis inside a few seconds). A level that
# merely sits high does not keep the call going.
ALARM_RISE_WINDOW_S = 4.0
# Above one familiar bark (0.30 * 0.7 = 0.21). A single neighbour does not
# start a new bout; a sharper endogenous spike, or several callers in the
# same window, does. Otherwise every bark is a chain.
ALARM_RISE_MIN = 0.35
# One bout, then a pause on the order of a quarter-minute. Long enough that
# a 0.25 s tick cannot retrigger, short enough that a new spike still counts.
ALARM_REFRACTORY_S = 15.0
# Audible across the next colony pass. Sub-ticks are at most 0.25 s and a
# direct 1 s step still falls inside the window, so every neighbour of that
# bout hears it once. Listeners key off the event id.
ALARM_CALL_AUDIBLE_S = 2.0
# A familiar caller is more salient than a stranger. Intensity is applied
# later, in ``_apply_affect_impulse`` (0.7), which keeps the old 0.21 / 0.105.
ALARM_KNOWN_STRESS = 0.30
ALARM_UNKNOWN_STRESS = 0.15
ALARM_AROUSAL = 0.10
ALARM_IMPULSE_INTENSITY = 0.7
# NREM gates sound. A sleeper does not bark. A bark that arrives during sleep
# is attenuated by thalamic gating (about a third), not erased: a sharp
# conspecific call can register without the full waking HPA spike.
ALARM_SLEEP_HEARING_GAIN = 0.35
# Pair-bond buffering. This is well above the mount gate (~0.2) and a casual
# acquaintance (~0.4). One such neighbour nearby is enough; the caller
# themselves does not buffer their own bark.
ALARM_BUFFER_AFFINITY = 0.65
ALARM_BUFFER_GAIN = 0.60
# Orienting habituation: repeated barks from the same animal lose force and
# return over about two minutes if that caller goes quiet.
ALARM_HABITUATION_RETAIN = 0.60
ALARM_HABITUATION_FLOOR = 0.30
ALARM_HABITUATION_TAU_S = 120.0
# A fearful tone in the same zone is a weak, local cue, not a bark. Exposure
# fades it toward 0.3 of the fresh gain over host seconds; quiet time restores
# it. The clock is the tick dt, so 0.25 s and 1 s steps match over the same
# interval. A neighbour in another zone does not count.
FEAR_CONTAGION_CONFLICT = 0.1
FEAR_CONTAGION_FLOOR = 0.3
FEAR_CONTAGION_EXPOSURE_TAU_S = 120.0
FEAR_CONTAGION_RECOVERY_TAU_S = 120.0
# Contact / greeting chirp (issue #121). A short bout, then a pause, so a
# 0.25 s tick cannot retrigger and every neighbour of that bout hears it once.
CONTACT_CALL_REFRACTORY_S = 8.0
CONTACT_CALL_AUDIBLE_S = 2.0
# Mild soothing. Smaller than a bark. Sight does not apply this impulse, so a
# heard bout still soothes once even when the sender is already in view.
CONTACT_CALL_KNOWN_STRESS = -0.06
CONTACT_CALL_UNKNOWN_STRESS = -0.03
CONTACT_CALL_KNOWN_VALENCE = 0.04
CONTACT_CALL_UNKNOWN_VALENCE = 0.02
CONTACT_CALL_IMPULSE_INTENSITY = 0.35
CONTACT_CALL_SLEEP_HEARING_GAIN = 0.35
# A fearful animal does not keep the group contact call going.
CONTACT_CALL_STRESS_MAX = 0.60
# Zone scent marks (issue #121). Own zone only; strength halves every half-life
# of simulated time and the mark is dropped below the floor.
SCENT_MARK_REFRACTORY_S = 10.0
SCENT_HALF_LIFE_S = 60.0
SCENT_MIN_STRENGTH = 0.10
SCENT_INITIAL_STRENGTH = 1.0
SCENT_POSITION_CONFIDENCE = 0.45
# Food is not an exclusive lock. Crowding is another animal already eating in
# this bowl zone. One extra eater, then the same again for each further one.
BOWL_CROWD_CONFLICT = 0.15
FOOD_BOWL_ZONES = frozenset({"bowl_pellets", "bowl_hay"})

logger = logging.getLogger(__name__)


def colony_expected_wake_interval_s() -> float:
    """Mean simulation seconds awake between one sleep bout and the next.

    Sleep starts at ``SLEEP_WAKEFULNESS_THRESHOLD`` and waking resumes at
    that level times ``SLEEP_HYSTERESIS``. Each simulation second contributes
    ``WAKEFULNESS_ACCUMULATION_FACTOR`` physiological seconds, and
    physiological sleep pressure climbs at ``WakefulnessState.ACCUMULATION_RATE``.
    The value uses the same seconds ``sim_step`` passes as ``dt``.
    ``wk_accumulation_factor`` scales an animal's own rate and does not
    change this interval. The default factor 1.0 matches it.
    """
    span = SLEEP_WAKEFULNESS_THRESHOLD * (1.0 - SLEEP_HYSTERESIS)
    per_sim_second = WAKEFULNESS_ACCUMULATION_FACTOR * float(WakefulnessState.ACCUMULATION_RATE)
    if per_sim_second <= 0.0:
        return 3600.0
    return span / per_sim_second


def _host_dt(dt: float) -> float:
    """Game seconds for one tick. Never omitted, so the core clock does not use the wall."""
    try:
        elapsed = float(dt)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(elapsed) or elapsed < 0.0:
        return 0.0
    return elapsed


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def _snapshot_float(value: object, default: float = 0.0) -> float:
    """Same cast as ``ColonySwarmBridge._safe_float``."""
    try:
        return float(value)  # host state is untyped
    except (TypeError, ValueError):
        return default


def _pair_genome_distance(agent_a: object, agent_b: object) -> float | None:
    """Same pairwise distance as ``ColonySwarmBridge._genome_distance``.

    A missing genome leaves the distance unset. ``compute_compatibility`` then
    uses a genome bonus of 0.5.
    """
    genome_a = getattr(agent_a, "genome", None)
    genome_b = getattr(agent_b, "genome", None)
    if genome_a is None or genome_b is None or not hasattr(genome_a, "distance"):
        return None
    try:
        return _clamp(float(genome_a.distance(genome_b)), 0.0, 1.0)
    except Exception:
        return None


def _reproduction_snapshot(agent: object, genome_distance: float | None) -> dict[str, object]:
    """Same fields as ``ColonySwarmBridge._build_reproduction_snapshot``."""
    affective_axes = getattr(getattr(agent, "affective_space", None), "axes", {}) or {}
    reproductive = getattr(agent, "reproductive_system", None)
    getter = getattr(affective_axes, "get", lambda *_args: 0.0)
    return {
        "genome_distance": genome_distance,
        "valence": _clamp(_snapshot_float(getter("valence", 0.0), 0.0), -1.0, 1.0),
        "cortisol": _clamp(
            _snapshot_float(getattr(getattr(agent, "neuromodulators", None), "cortisol", 0.0), 0.0),
            0.0,
            1.0,
        ),
        "reproductive_drive": _clamp(
            _snapshot_float(getattr(reproductive, "reproductive_drive", 0.0), 0.0),
            0.0,
            1.0,
        ),
    }


def scent_mark_current_strength(mark: object, now: float) -> float:
    """Remaining strength of a zone scent mark at simulated time ``now``."""
    if not isinstance(mark, dict):
        return 0.0
    initial = _coerce_finite(mark.get("strength"), SCENT_INITIAL_STRENGTH)
    created = _coerce_finite(mark.get("created_at"), 0.0)
    age = max(0.0, float(now) - created)
    if SCENT_HALF_LIFE_S <= 0.0:
        return max(0.0, initial)
    return max(0.0, initial * (0.5 ** (age / SCENT_HALF_LIFE_S)))


def prune_scent_marks(marks: list, now: float) -> None:
    """Drop marks whose strength at ``now`` is below the floor. Mutates ``marks``."""
    kept = [
        mark
        for mark in marks
        if isinstance(mark, dict) and scent_mark_current_strength(mark, now) + 1e-12 >= SCENT_MIN_STRENGTH
    ]
    marks[:] = kept


def _coerce_finite(value: object, default: float = 0.0) -> float:
    try:
        casted = float(value)  # host state is untyped
    except (TypeError, ValueError):
        return default
    if not math.isfinite(casted):
        return default
    return casted


def _copy_genome(genome: GenomeVector | None) -> GenomeVector | None:
    """Independent copy of a genome frozen at one moment."""
    if genome is None:
        return None
    genes = getattr(genome, "genes", None)
    if not isinstance(genes, dict) or not genes:
        return None
    try:
        return GenomeVector(
            genes={str(key): float(value) for key, value in genes.items()},
            generation=max(0, int(getattr(genome, "generation", 0) or 0)),
            lineage_id=str(getattr(genome, "lineage_id", "") or ""),
        )
    except (TypeError, ValueError) as exc:
        logger.warning("failed to snapshot genome: %s", exc)
        return None


def _father_genome_for_birth(mother: object, father: object | None) -> GenomeVector | None:
    """Alleles stored at conception, otherwise the living father's genome."""
    snapshot = getattr(mother, "_conception_father_genome", None)
    if snapshot is not None:
        return snapshot
    if father is None:
        return None
    return getattr(father, "genome", None)


def _colony_max_lifespan_age_s(genome: GenomeVector | None) -> float:
    """Old-age cap in sim-seconds. A missing genome keeps the colony default.

    ``lt_max_lifespan_factor`` is a plain multiplier (registry range 0.5..2.0).
    """
    factor = 1.0
    if genome is not None:
        factor = float(
            (getattr(genome, "genes", {}) or {}).get("lt_max_lifespan_factor", 1.0)
        )
    return float(COLONY_MAX_LIFESPAN_AGE_S) * factor


def colony_scripted_old_age_s(agent: object) -> float:
    """Simulated age that meets this animal's own old-age cap.

    Media scripts pass the result as ``biological_age_s``. They do not
    write it back onto ``agent.age``.
    """
    system = getattr(agent, "mortality_system", None)
    cap = getattr(system, "max_lifespan_age_s", None)
    if cap is None:
        cap = _colony_max_lifespan_age_s(getattr(agent, "genome", None))
    return max(float(getattr(agent, "age", 0.0)), float(cap))


class ChinchillaAgent(Agent):
    """Chinchilla entity with full NOWA cognitive stack and colony behaviors."""

    _name_index = 0
    _zone_snapshot = None  # class default, so an animal restored without __init__ still reads "no snapshot"
    _scent_marks = None  # shared colony list from the runner, or None outside one
    _generation_name_counters: dict[int, int] = {}
    _formatted_name_pattern = re.compile(
        r"^G(?P<generation>[0-9]+)A(?P<index>[0-9]+)(?:S(?P<sex>[MFU]))?$"
    )

    def __init__(
        self,
        *,
        sex: str,
        name: str | None = None,
        agent_id: str | None = None,
        age: float = 0.0,
        generation: int = 0,
        parents: tuple[str | None, str | None] = (None, None),
        colony: list["ChinchillaAgent"] | None = None,
        resources: SharedResources | None = None,
        is_mature: bool | None = None,
        position: str = "floor",
        rng: random.Random | None = None,
        rng_seed: int | None = None,
        physiology_as_policy: bool | None = None,
        action_hold: bool | None = None,
        action_hold_interrupt_threshold: float | None = None,
        hippocampus_capacity: int = 1024,
        cortex_capacity: int = 128,
        genome: GenomeVector | None = None,
    ) -> None:
        if sex not in {"M", "F"}:
            raise ValueError("sex must be M or F")

        self.behavior_profile: ColonyBehaviorProfile = load_colony_behavior_profile()
        self.base_abilities: tuple[str, ...] = self.behavior_profile.base_abilities
        hippocampus = NOWAHippocampus(
            max_experiences=max(1, int(hippocampus_capacity)),
            activation_similarity_threshold=0.6,
        )
        cortex = CortexMemory()
        try:
            setattr(cortex, "capacity", max(1, int(cortex_capacity)))
        except Exception:
            pass
        selector = ActionSelector(actions=list(self.base_abilities))
        intent_memory = IntentMemory()
        sleep_manager = SleepManager(hippocampus, cortex, intent_memory=intent_memory)

        super().__init__(
            hippocampus=hippocampus,
            cortex=cortex,
            selector=selector,
            sleep_manager=sleep_manager,
            intent_memory=intent_memory,
            rng_seed=rng_seed,
            plasticity_config=PlasticityConfig(
                expected_wake_interval_s=colony_expected_wake_interval_s(),
            ),
        )
        # Affect noise was an unseeded Random(), so the same colony seed
        # did not repeat. Tie it to the host seed when one was given.
        if rng_seed is not None:
            try:
                self.affective_space.rng.seed(int(rng_seed))
            except Exception:
                pass

        # Ensure neuromodulator baselines exist (guard against zeroing by factories/loaders)
        try:
            nm = getattr(self, "neuromodulators", None)
            if nm is None:
                try:
                    from neuromodulators import NeuromodulatorState

                    self.neuromodulators = NeuromodulatorState()
                except Exception:
                    pass
            else:
                try:
                    if float(getattr(nm, "dopamine", 0.0)) <= 1e-9:
                        nm.dopamine = float(getattr(nm, "BASELINE_DA", 0.1))
                    if float(getattr(nm, "serotonin", 0.0)) <= 1e-9:
                        nm.serotonin = float(getattr(nm, "BASELINE_HT", 0.1))
                    if hasattr(nm, "_clamp_all"):
                        nm._clamp_all()
                except Exception:
                    pass
        except Exception:
            pass

        self.sex: str = sex
        self.agent_id: str = agent_id or str(uuid.uuid4())
        self.name: str = name or self._next_generated_name(generation, sex)
        self.age: float = age
        self.generation: int = generation
        self.parents: tuple[str | None, str | None] = parents
        self.genome: GenomeVector | None = genome
        self.genome_inheritance_meta: dict[str, object] = {}
        self._observe_name_counter(self.name)
        if self.genome is not None:
            try:
                lineage_id = str(getattr(self.genome, "lineage_id", "") or "").strip()
                if not lineage_id:
                    # Seed founders with stable lineage labels so child lineage no longer collapses to "x".
                    self.genome = GenomeVector(
                        genes=dict(getattr(self.genome, "genes", {}) or {}),
                        generation=int(getattr(self.genome, "generation", self.generation)),
                        lineage_id=str(self.name).lower(),
                    )
                    lineage_id = str(getattr(self.genome, "lineage_id", "") or "").strip()
                self.genome_inheritance_meta = {
                    "mode": "founder",
                    "lineage_id": lineage_id,
                }
            except Exception:
                self.genome_inheritance_meta = {}

        self.colony: list[ChinchillaAgent] = colony or []
        self.resources: SharedResources | None = resources
        self.position: str = position

        self.knowledge: dict[str, KnownAgent] = {}
        self.perceived_others: list[PerceivedOther] = []
        self.perceived_scent_marks: list[dict[str, object]] = []
        # The runner's snapshot of the colony for the current tick (zone_snapshot.ZoneSnapshot), or None outside one.
        self._zone_snapshot = None
        self._scent_marks = None

        self.is_mature: bool = (age >= MATURITY_AGE_S) if is_mature is None else is_mature
        # Mature females get a seeded cycle after ``self._rng`` exists.
        self.heat_cycle: HeatCycle | None = None
        self.is_pregnant: bool = False
        self.gestation_timer: float = 0.0
        self.pending_offspring_list: list[ChinchillaAgent] = []
        # Default True keeps mating. The runner copies its allow_births flag.
        self.allow_births: bool = True
        self.own_offspring: list[str] = []
        self._current_mate_id: str | None = None
        self._conception_father_genome: GenomeVector | None = None
        self._conception_father_id: str | None = None
        self._conception_father_name: str = ""
        self._conception_father_generation: int = 0

        self.mortality_system: MortalitySystem = MortalitySystem(
            max_lifespan_steps=COLONY_MAX_LIFESPAN_STEPS,
            max_lifespan_age_s=_colony_max_lifespan_age_s(self.genome),
            senescence_start_fraction=0.75,
            senescence_vitality_loss_rate=0.00018,
            critical_energy_threshold=0.08,
        )
        self.reproductive_system: ReproductiveSystem = ReproductiveSystem(
            drive_threshold=0.55,
            drive_decay=0.006,
            drive_recovery_rate=0.075,
            cooldown_duration=36,
        )

        self.sim_time: float = 0.0
        self.current_action: str = "idle"
        self.is_sleeping: bool = False
        self.physiology_as_policy: bool = (
            bool(PHYSIOLOGY_AS_POLICY) if physiology_as_policy is None else bool(physiology_as_policy)
        )
        hold_enabled, hold_threshold = resolve_action_hold(
            action_hold,
            action_hold_interrupt_threshold,
        )
        self.action_hold: bool = hold_enabled
        self.action_hold_interrupt_threshold: float = hold_threshold
        # Replaces the cognitive choice. None keeps the core. The ablation uses "rest".
        self.replaced_policy_action: str | None = None
        # ``rng_seed`` seeds the core, affect noise, bout lengths, and the
        # motor generator. A bare ``rng`` replaces only the motor generator,
        # so a duration seed is not drawn from the caller's stream.
        # With either source, a birth draws the kit's own seed from this
        # generator. With neither, the kit keeps the shared motor generator
        # and a random id.
        self._offspring_rng_is_deterministic = rng is not None or rng_seed is not None
        if rng is not None:
            self._rng = rng
        elif rng_seed is not None:
            self._rng = random.Random(int(rng_seed))
        else:
            self._rng = random.Random()
        self._food_source_preference: str = self._rng.choice(["food_pellets", "hay"])
        self.hunger: float = _clamp(0.2 + (self._rng.random() * 0.12), 0.0, 1.0)
        self.thirst: float = _clamp(0.18 + (self._rng.random() * 0.12), 0.0, 1.0)
        if self.sex == "F" and self.is_mature:
            self.heat_cycle = self._make_initial_heat_cycle()
        self.scent_signature: str = hashlib.sha1(self.agent_id.encode()).hexdigest()[:8]
        self._last_position_change_time: float = 0.0
        # Walk to a bowl or the waterer. Not saved: a loaded agent starts without one.
        self._travel_action: str | None = None
        self._travel_target: str | None = None
        self._travel_started_at: float | None = None

        self.pending_offer: PendingOffer | None = None
        self._offer_cooldowns: dict[str, float] = {}
        self._resource_block_feedback_at: dict[str, float] = {}
        self._wheel_run_started_at: float | None = None
        self._exclusive_action_timer: float = 0.0
        self._action_hold_s: float = 0.0
        self._hold_commit: dict | None = None
        self._hold_reward_sum: float = 0.0
        self._hold_reward_n: int = 0
        self._hold_started_at: float | None = None
        self._hold_end_reason: str | None = None
        self._suppress_hold_impulses: bool = False
        self._sim_step_dt: float = 0.0
        self._in_sim_step: bool = False
        # Sampled once per held bout. Eat/drink relief and groom/rest/dust_bath
        # calming integrate against this duration so 1x and 10x deliver the same total.
        self._hold_bout_duration_s: float | None = None
        self._hold_bout_action: str | None = None
        self._hold_bout_elapsed_s: float = 0.0
        self._hold_rate_fraction: float | None = None
        # Set when a penalty-band need wakes the animal. A rate meal can dip
        # hunger just under 0.60 on the next slice; sleep must stay closed
        # until the need is back under availability, or the bout flickers.
        self._wake_for_meal: bool = False
        # True after a successful bite or sip in the current metabolism second.
        # Penalty-band stress stays off while the animal is actually eating
        # or drinking, and stays on when the bowl or waterer is empty.
        self._meal_relieved_this_second: bool = False
        # A real bite or sip on this tick. Drink or eat without a portion
        # does not waive the unmet-need energy cost.
        self._food_acquired_this_tick: bool = False
        self._water_acquired_this_tick: bool = False
        self._exclusive_offer_this_tick: bool = False
        # Duration samples stay off the per-tick motor generator so a finer
        # dt does not reshuffle the next bout length. Only ``rng_seed`` seeds
        # this generator. A bare ``rng`` stays the motor stream; a kit of a
        # parent that has one still receives its own ``rng_seed``.
        if rng_seed is not None:
            self._duration_rng = random.Random(int(rng_seed) + 7919)
        else:
            self._duration_rng = random.Random()
        self._metabolism_tick: float = 0.0
        self._body_step_carry: float = 0.0
        # Forced sleep continues only after a bout opened by real need
        # (Process S at onset). A voluntary nap must not trap the animal.
        self._sleep_entered_by_need: bool = False
        self._sleep_consolidation_accum_s: float = 0.0
        # Alarm bout state. Defaults are safe for a save that predates them.
        self._alarm_stress_trace: list[tuple[float, float]] = []
        self._alarm_call_open: bool = False
        self._alarm_event_id: int = 0
        self._alarm_event_until: float = 0.0
        self._alarm_refractory_until: float = 0.0
        self._alarm_emit_count: int = 0
        self._alarm_habituation: dict[str, tuple[float, float]] = {}
        self._alarm_heard: dict[str, int] = {}
        # Per neighbour: (sensitivity, sim_time of the last update). Empty on
        # a save that predates the field.
        self._fear_contagion: dict[str, tuple[float, float]] = {}
        self._alarm_heard_this_tick: bool = False
        # Contact-call bout state. Defaults are safe for a save that predates them.
        self._contact_call_open: bool = False
        self._contact_event_id: int = 0
        self._contact_event_until: float = 0.0
        self._contact_refractory_until: float = 0.0
        self._contact_emit_count: int = 0
        self._contact_heard: dict[str, int] = {}
        self._contact_heard_this_tick: bool = False
        self._scent_refractory_until: float = 0.0
        self._scent_emit_count: int = 0
        self._last_scent_mark: dict[str, object] | None = None
        self.unconditioned_reflexes: tuple[UnconditionedReflex, ...] = (
            self.behavior_profile.unconditioned_reflexes
        )
        self._reflex_last_activation: dict[str, float] = {}
        self._seed_habit_bootstrap()

        self.frustration_events: list[str] = []
        self._last_social_was_positive: bool = False
        self._social_drive_override: float = 0.45
        self._energy_override: float = 1.0

        if genome is not None:
            try:
                with initializing():
                    AgentFactory(AgentConfig(actions=list(self.base_abilities)))._apply_genome_to_agent(
                        self, genome.to_agent_params()
                    )
            except Exception:
                pass
        else:
            # Sleep recovery lives on the autonomous runtime. A missing
            # genome stays missing: do not invent genes, only the default body.
            try:
                with initializing():
                    self.init_autonomous_runtime()
            except Exception:
                pass
        self._anchor_alarm_stress()

    @property
    def stress(self) -> float:
        return _clamp(float(self.affective_space.axes.get("stress", 0.0)), 0.0, 1.0)

    @property
    def arousal(self) -> float:
        return _clamp(float(self.affective_space.axes.get("arousal", 0.0)), 0.0, 1.0)

    @property
    def valence(self) -> float:
        return _clamp(float(self.affective_space.axes.get("valence", 0.0)), -1.0, 1.0)

    @property
    def dominance_level(self) -> float:
        return _clamp(float(self.affective_space.axes.get("dominance", 0.0)), 0.0, 1.0)

    @property
    def curiosity_level(self) -> float:
        return _clamp(float(self.affective_space.axes.get("curiosity", 0.0)), 0.0, 1.0)

    @property
    def attachment_level(self) -> float:
        return _clamp(float(self.affective_space.axes.get("attachment", 0.0)), 0.0, 1.0)

    @property
    def trust_level(self) -> float:
        return _clamp(float(self.affective_space.axes.get("trust", 0.0)), 0.0, 1.0)

    @property
    def boredom(self) -> float:
        return _clamp(1.0 - self.curiosity_level, 0.0, 1.0)

    @property
    def energy(self) -> float:
        runtime = getattr(self, "autonomous_runtime", None)
        if runtime is not None and hasattr(runtime, "energy_system"):
            return float(getattr(runtime.energy_system, "energy", self._energy_override))
        return float(self._energy_override)

    @energy.setter
    def energy(self, value: float) -> None:
        casted = _clamp(float(value), 0.0, 1.0)
        runtime = getattr(self, "autonomous_runtime", None)
        if runtime is not None and hasattr(runtime, "energy_system"):
            try:
                runtime.energy_system.energy = casted
            except Exception:
                pass
        self._energy_override = casted

    @property
    def social_drive(self) -> float:
        runtime = getattr(self, "autonomous_runtime", None)
        if runtime is not None and hasattr(runtime, "drive_system"):
            return float(runtime.drive_system.drives.get("social_drive", self._social_drive_override))
        return float(self._social_drive_override)

    @social_drive.setter
    def social_drive(self, value: float) -> None:
        casted = _clamp(float(value), 0.0, 1.0)
        runtime = getattr(self, "autonomous_runtime", None)
        if runtime is not None and hasattr(runtime, "drive_system"):
            try:
                runtime.drive_system.drives["social_drive"] = casted
            except Exception:
                pass
        self._social_drive_override = casted

    @classmethod
    def _next_name(cls) -> str:
        value = NAME_POOL[cls._name_index % len(NAME_POOL)]
        cls._name_index += 1
        return value

    @classmethod
    def _next_generated_name(cls, generation: int, sex: str) -> str:
        safe_generation = max(0, int(generation))
        next_index = cls._generation_name_counters.get(safe_generation, 0) + 1
        cls._generation_name_counters[safe_generation] = next_index
        normalized_sex = str(sex).upper()
        if normalized_sex not in {"M", "F"}:
            normalized_sex = "U"
        return f"G{safe_generation}A{next_index}S{normalized_sex}"

    @classmethod
    def _observe_name_counter(cls, name: str) -> None:
        matched = cls._formatted_name_pattern.match(str(name))
        if not matched:
            return
        generation = int(matched.group("generation"))
        index = int(matched.group("index"))
        cls._generation_name_counters[generation] = max(
            cls._generation_name_counters.get(generation, 0),
            index,
        )

    def _apply_affect_impulse(
        self,
        *,
        stress: float = 0.0,
        valence: float = 0.0,
        arousal: float = 0.0,
        attachment: float = 0.0,
        curiosity: float = 0.0,
        trust: float = 0.0,
        intensity: float = 0.5,
        allow_during_hold: bool = False,
    ) -> None:
        """Apply affective impulse via NOWA AffectiveSpace."""
        # A held bout already applied its impulse on the decision tick.
        # Later ticks keep the motor pattern without stacking the impulse.
        # Rate-based groom/rest calming sets allow_during_hold and scales
        # the nominal impulse by dt / bout duration instead.
        if getattr(self, "_suppress_hold_impulses", False) and not allow_during_hold:
            return
        try:
            scale = _clamp(float(intensity), 0.0, 2.0)
            inputs: dict[str, float] = {}
            if stress != 0.0:
                inputs["stress"] = _clamp(stress * scale, -1.0, 1.0)
            if valence != 0.0:
                inputs["valence"] = _clamp(valence * scale, -1.0, 1.0)
            if arousal != 0.0:
                inputs["arousal"] = _clamp(arousal * scale, -1.0, 1.0)
            if attachment != 0.0:
                inputs["attachment"] = _clamp(attachment * scale, -1.0, 1.0)
            if curiosity != 0.0:
                inputs["curiosity"] = _clamp(curiosity * scale, -1.0, 1.0)
            if trust != 0.0:
                inputs["trust"] = _clamp(trust * scale, -1.0, 1.0)
            if not inputs:
                return
            # Impulse only. Affect time moves once per sim_step, not once per
            # call. A rate such as stress=0.0008*dt stays scaled by the caller.
            self.affective_space.apply_impulses(inputs=inputs)
        except Exception:
            pass

    def _hold_interrupt_reason(self, context_events: list[str]) -> str | None:
        """Danger, forced sleep, or a drive above the hold threshold."""
        if not self.action_hold:
            return None
        events = set(context_events or [])
        current = str(self.current_action or "")
        threshold = float(self.action_hold_interrupt_threshold)
        for reflex in self.unconditioned_reflexes:
            if not reflex.override_exclusive or reflex.action == current:
                continue
            if reflex.trigger_any and events.isdisjoint(reflex.trigger_any):
                continue
            if reflex.trigger_all and not set(reflex.trigger_all).issubset(events):
                continue
            if reflex.cooldown_s > 0.0:
                last_time = self._reflex_last_activation.get(reflex.reflex_id)
                if last_time is not None and (self.sim_time - last_time) < reflex.cooldown_s:
                    continue
            return f"reflex:{reflex.reflex_id}"
        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        if current != "sleep" and (wake >= SLEEP_CRITICAL_THRESHOLD or wake > threshold):
            return "forced_sleep"
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        return self._drive_interrupt_reason(current, hunger, thirst, threshold)

    def _drive_interrupt_reason(
        self,
        current: str,
        hunger: float,
        thirst: float,
        threshold: float,
    ) -> str | None:
        """Yield a hold that is not serving the need currently spending energy.

        The 0.9 gate is the critical drive. The unmet-need penalty starts at
        0.60 / 0.58 and reaches lethal energy before either drive hits 0.9, so
        those bands yield too. A band does not cut the action that relieves it.
        Thirst spends energy faster than hunger, so when both bands are open
        the hold that stays is drink, but only while the waterer can still
        give a sip. A dry waterer or empty bowls end that hold so the other
        need can be served.

        A held drink delivers thirst relief across the bout. One slice can
        drop thirst just under 0.58 while hunger is still above 0.60. Yielding
        to hunger on that tick starts an eat, thirst crosses 0.58 again, and
        the animal walks between the bowls without finishing either bout.
        The drink hold stays while thirst is still above availability and a
        sip is still possible.
        """
        hunger_hot = hunger > threshold or hunger >= HUNGER_NEED_THRESHOLD
        thirst_hot = thirst > threshold or thirst >= THIRST_NEED_THRESHOLD
        water_ok = self.resources is None or self._water_is_drinkable()
        food_ok = self.resources is None or self._food_is_edible()
        if current == "drink" and not water_ok:
            if hunger_hot and food_ok:
                return "drive:hunger"
            return "drive:thirst"
        if current == "eat" and not food_ok:
            if thirst_hot and water_ok:
                return "drive:thirst"
            return "drive:hunger"
        if self._wake_for_meal and current not in {"eat", "drink", "sleep"}:
            if self._needs_drink_action() and water_ok:
                return "drive:thirst"
            if self._needs_eat_action() and food_ok:
                return "drive:hunger"
        if thirst_hot and hunger_hot:
            if current == "drink" and water_ok:
                return None
            if current == "eat" and food_ok and not water_ok:
                return None
            if water_ok:
                return "drive:thirst"
            if food_ok:
                return "drive:hunger"
            return None
        if thirst_hot and current != "drink":
            if water_ok:
                return "drive:thirst"
            if hunger_hot and current != "eat" and food_ok:
                return "drive:hunger"
            return None
        if hunger_hot and current != "eat":
            if (
                current == "drink"
                and self.action_hold
                and thirst >= THIRST_AVAILABILITY_THRESHOLD
                and water_ok
            ):
                return None
            if food_ok:
                return "drive:hunger"
            if thirst_hot and water_ok:
                return "drive:thirst"
            return None
        return None

    def _sleep_hold_broken(self) -> bool:
        commit = self._hold_commit
        if not isinstance(commit, dict) or str(commit.get("action") or "") != "sleep":
            return False
        return (not self.is_sleeping) or self.current_action != "sleep"

    def _continue_held_motor(self) -> None:
        """Keep performing the held action without a new decision."""
        action = str(self.current_action or "")
        if not action or action in {"idle", "dead"}:
            return
        self._suppress_hold_impulses = True
        try:
            self._interpret_action(action)
        finally:
            self._suppress_hold_impulses = False

    def _run_open_hold_body(self, dt: float, host_dt: float, *, motor: bool) -> None:
        self._food_acquired_this_tick = False
        self._water_acquired_this_tick = False
        before = self._physiology_snapshot()
        if self.resources is None:
            water_before = pellets_before = hay_before = None
        else:
            water_before = float(self.resources.water)
            pellets_before = float(self.resources.food_pellets)
            hay_before = float(self.resources.hay)
        if motor:
            self._continue_held_motor()
            self._finish_travel_goal(
                str(self.current_action or ""),
                water_before,
                pellets_before,
                hay_before,
            )
        self._social_step()
        self._apply_sleep_recovery(dt)
        reward = self._compute_reward(
            before=before,
            executed_action=str(self.current_action or "idle"),
        )
        self._hold_reward_sum += float(reward)
        self._hold_reward_n += 1
        self.advance_time(host_dt)
        if self.is_sleeping and self._sleep_entered_by_need:
            self._advance_affect_while_asleep(host_dt)
        else:
            self._advance_affect_while_awake(host_dt)
        self._resource_metabolism_step(dt)
        self._apply_unmet_need_cost(dt)
        self._advance_autonomous_body(dt)
        self._age_step(dt)

    def _clear_hold_bout_rate(self) -> None:
        self._hold_bout_duration_s = None
        self._hold_bout_action = None
        self._hold_bout_elapsed_s = 0.0
        self._hold_rate_fraction = None

    def _ensure_hold_bout_duration(self, action: str) -> float:
        """Sample the bout length once and reuse it on later hold ticks."""
        name = str(action or "")
        stored = self._hold_bout_duration_s
        if (
            stored is not None
            and self._hold_bout_action == name
            and float(stored) > 0.0
        ):
            return float(stored)
        sampled = float(sample_action_duration(name, self._duration_rng))
        if not math.isfinite(sampled) or sampled <= 0.0:
            sampled = 1.0
        self._hold_bout_duration_s = sampled
        self._hold_bout_action = name
        self._hold_bout_elapsed_s = 0.0
        return sampled

    def _at_meal_resource(self, action: str) -> bool:
        """True when eat, drink, or dust_bath can use the resource underfoot."""
        if action == "drink":
            return str(self.position) == "waterer"
        if action == "eat":
            return self._food_source_here() is not None
        if action == "dust_bath":
            if str(self.position) != "dustbath":
                return False
            if self.resources is None:
                return True
            return self.resources.dustbath_lock == self.agent_id
        return False

    def _dustbath_lock_blocks_visit(self) -> bool:
        """True when another animal holds the exclusive dustbath lock."""
        if self.resources is None:
            return False
        owner = self.resources.dustbath_lock
        return owner not in (None, self.agent_id)

    def _leisure_zones(self, zones: list[str]) -> list[str]:
        """Drop dustbath from a casual visit while another animal is bathing."""
        if "dustbath" not in zones or not self._dustbath_lock_blocks_visit():
            return list(zones)
        filtered = [zone for zone in zones if zone != "dustbath"]
        return filtered or list(zones)

    def _random_move_zones(self, zones: list[str]) -> list[str]:
        """Drop a busy dustbath from a random step. Stay put if nothing else remains."""
        if not self._dustbath_lock_blocks_visit():
            return list(zones)
        return [zone for zone in zones if zone != "dustbath"]

    def _abandon_busy_dustbath(self) -> None:
        """Leave a tray another animal holds, matching the wheel fallback."""
        moved = self._move_towards_any(
            ["floor", "house", "corner"],
            force=True,
            allow_random_neighbor=True,
            relocate_within_targets=True,
        )
        if not moved:
            self._maybe_move_position(force=True)
        self.current_action = "explore"
        self._clear_travel_goal()
        if self._hold_bout_action == "dust_bath":
            self._clear_hold_bout_rate()

    def _evict_dustbath_visitors(self) -> None:
        """Step other animals off the tray once this agent owns the lock."""
        for other in list(self.colony or []):
            if other is self or str(getattr(other, "agent_id", "")) == str(self.agent_id):
                continue
            if str(getattr(other, "position", "")) != "dustbath":
                continue
            if str(getattr(other, "current_action", "")) == "dust_bath":
                leave = getattr(other, "_abandon_busy_dustbath", None)
                if callable(leave):
                    leave()
                    continue
            setter = getattr(other, "_set_position", None)
            if callable(setter):
                setter("floor")

    def _release_exclusive_locks(self) -> None:
        self._release_resource("wheel")
        self._release_resource("dustbath")
        self._wheel_run_started_at = None

    def _stationary_hold_in_progress(self) -> bool:
        """True when a held meal or dust bath is underway at its resource."""
        action = str(self.current_action or "")
        return bool(
            self.action_hold
            and action in HOLD_AT_RESOURCE_ACTIONS
            and self._at_meal_resource(action)
        )

    def _begin_hold_rate_tick(self, action: str) -> None:
        """Credit this sim_step's dt against the held bout, clamped to the end.

        ``ACTION_HOLD=False``, and a direct ``_interpret_action`` call outside
        ``sim_step``, leave ``_hold_rate_fraction`` unset so the caller keeps
        the historical one-shot bite or impulse.

        Eat, drink, and dust_bath credit time only at the bowl, the waterer,
        or the dustbath lock. A walk there does not spend the sampled bout,
        and the arrival tick does.
        """
        self._hold_rate_fraction = None
        if not self.action_hold or not self._in_sim_step:
            return
        try:
            dt = float(self._sim_step_dt)
        except (TypeError, ValueError):
            return
        if not math.isfinite(dt) or dt <= 0.0:
            return
        duration = self._ensure_hold_bout_duration(action)
        if action in HOLD_AT_RESOURCE_ACTIONS and not self._at_meal_resource(action):
            self._hold_rate_fraction = 0.0
            return
        elapsed = max(0.0, float(self._hold_bout_elapsed_s))
        remaining = max(0.0, duration - elapsed)
        slice_dt = min(dt, remaining)
        self._hold_bout_elapsed_s = elapsed + slice_dt
        self._hold_rate_fraction = 0.0 if duration <= 1e-12 else (slice_dt / duration)

    def _hold_consumption_scale(self) -> float:
        fraction = self._hold_rate_fraction
        if fraction is None:
            return 1.0
        return max(0.0, float(fraction))

    def _apply_bout_calming(
        self,
        *,
        stress: float = 0.0,
        valence: float = 0.0,
        intensity: float,
    ) -> None:
        """One-shot calming, or the dt slice of that impulse during a hold."""
        fraction = self._hold_rate_fraction
        if fraction is None:
            self._apply_affect_impulse(
                stress=stress,
                valence=valence,
                intensity=intensity,
            )
            return
        if fraction <= 0.0:
            return
        self._apply_affect_impulse(
            stress=stress * fraction,
            valence=valence * fraction,
            intensity=intensity,
            allow_during_hold=True,
        )

    def _finish_action_hold(self, *, interrupted: bool) -> None:
        """One transition for a bout that ended or was interrupted."""
        commit = self._hold_commit
        held_action = ""
        if isinstance(commit, dict):
            held_action = str(commit.get("action") or "")
        elif self._hold_bout_action:
            held_action = str(self._hold_bout_action)
        self._hold_commit = None
        self._action_hold_s = 0.0
        self._clear_hold_bout_rate()
        if held_action == "dust_bath":
            self._release_resource("dustbath")
        self._hold_end_reason = "interrupted" if interrupted else "completed"
        if not isinstance(commit, dict):
            self._hold_reward_sum = 0.0
            self._hold_reward_n = 0
            return
        # Score the bout from its opening physiology to the close. Summing
        # per-tick rewards made a long eat look worse than a one-tick meal,
        # because the hunger penalty accrued on every slice of the hold.
        before = commit.get("before")
        if isinstance(before, dict):
            reward = self._compute_reward(
                before=before,
                executed_action=str(commit.get("action") or "idle"),
            )
        else:
            reward = float(self._hold_reward_sum)
        reward = max(-1.0, min(1.0, float(reward)))
        self._hold_reward_sum = 0.0
        self._hold_reward_n = 0
        decided = commit.get("decided")
        self.commit_executed_transition(
            action=str(commit.get("action") or "idle"),
            reward=reward,
            context_events=list(commit.get("context") or []),
            contact_id=commit.get("contact"),
            decided_action=None if decided is None else str(decided),
            overridden=bool(commit.get("overridden")),
            override_source=commit.get("source"),
            novelty=float(commit.get("novelty") or 0.0),
            conflict=float(commit.get("conflict") or 0.0),
            intensity=float(commit.get("intensity") or 1.0),
            affective_inputs=commit.get("affect"),
        )

    def _open_social_hold(self, context_events: list[str], dt: float) -> None:
        """The exclusive social bout is the action being held."""
        self._action_hold_s = 0.0
        self._hold_end_reason = None
        self._hold_started_at = float(self.sim_time) - float(dt)
        self._hold_reward_sum = 0.0
        self._hold_reward_n = 0
        self._hold_commit = {
            "action": str(self.current_action or "idle"),
            "decided": None,
            "overridden": True,
            "source": "social_exclusive",
            "context": list(context_events or []),
            "contact": self._perceived_contact(),
            "novelty": 0.0,
            "conflict": 0.0,
            "intensity": 1.0,
            "affect": None,
        }

    def _maintain_action_hold(
        self,
        dt: float,
        host_dt: float,
        context_events: list[str],
        *,
        was_social: bool,
    ) -> bool:
        """Tick a hold. True means this tick does not ask the brain."""
        if not self.action_hold:
            return False
        brain = self._hold_commit is not None and self._action_hold_s > 0.0
        social = bool(was_social or (self._exclusive_action_timer > 0.0 and self._hold_commit is not None))
        manual_social = bool(was_social and self._hold_commit is None)
        if not brain and not social and not manual_social:
            return False

        held_now = str((self._hold_commit or {}).get("action") or self.current_action or "")
        # Need sleep owns the body from onset 0.70 until Process S reaches
        # 0.49. Rest and other holds yield so the bout can open. An eat or
        # drink hold finishes its sampled bout first. A rate meal that sleep
        # cuts as soon as hunger dips under the penalty line never delivers
        # the bout relief, and the animal walks back to the bowl.
        # An eat or drink hold finishes its sampled bout. Sleep cuts every
        # other hold so the night can open on the next tick.
        traveling_meal = (
            held_now in HOLD_AT_RESOURCE_ACTIONS
            and not self._at_meal_resource(held_now)
        )
        walking_meal = traveling_meal and self._travel_action == held_now
        # A meal already at the bowl finishes first. A walk that has not
        # arrived still yields to sleep, and a walk past the travel timeout
        # ends so the next decision can run.
        sleep_breaks_hold = self._need_sleep_requires_bout() and (
            held_now not in {"sleep", "eat", "drink", "dust_bath"} or traveling_meal
        )
        travel_expired = walking_meal and self._travel_timed_out()
        interrupt_reason = self._hold_interrupt_reason(context_events)
        interrupted = sleep_breaks_hold or travel_expired or self._sleep_hold_broken() or (
            interrupt_reason is not None
        )
        if interrupted:
            if traveling_meal and (sleep_breaks_hold or travel_expired):
                self._clear_travel_goal()
            self._action_hold_s = 0.0
            self._exclusive_action_timer = 0.0
            # The interrupt tick does not replay the held motor action, so a
            # sleeping animal would otherwise stay in the need bout. panic_hide
            # has to wake it before recovery can reopen sleep at onset.
            if interrupt_reason == "reflex:panic_hide" and (
                self.is_sleeping or self._sleep_entered_by_need
            ):
                self._wake_from_sleep()
                self.current_action = "hide"
                self._set_position("house")
            self._run_open_hold_body(dt, host_dt, motor=False)
            if self._hold_commit is not None:
                self._finish_action_hold(interrupted=True)
            else:
                self._hold_end_reason = "interrupted"
            # A walk that yields to sleep still owes this tick the sleep
            # decision. A timed-out walk ends here with the goal cleared,
            # and the next tick chooses again.
            if traveling_meal and sleep_breaks_hold:
                return False
            return True

        held_before = str((self._hold_commit or {}).get("action") or "")
        meal_traveling = (
            held_before in HOLD_AT_RESOURCE_ACTIONS
            and self._hold_bout_duration_s is not None
            and self._travel_action == held_before
            and not self._at_meal_resource(held_before)
        )
        if brain and not was_social and not meal_traveling:
            self._action_hold_s = max(0.0, float(self._action_hold_s) - float(dt))
        self._run_open_hold_body(dt, host_dt, motor=True)
        if self._hold_commit is None:
            return True

        held = str(self._hold_commit.get("action") or "")
        # The walk does not spend the sampled meal. The first tick on the
        # bowl or waterer sets the hold to the uneaten remainder.
        if (
            held in HOLD_AT_RESOURCE_ACTIONS
            and self._hold_bout_duration_s is not None
            and self._at_meal_resource(held)
        ):
            elapsed = max(0.0, float(self._hold_bout_elapsed_s))
            meal_left = max(0.0, float(self._hold_bout_duration_s) - elapsed)
            self._action_hold_s = max(float(self._action_hold_s), meal_left)
        if (
            self._exclusive_action_timer > 0.0
            and held
            and self.current_action != held
        ):
            self._finish_action_hold(interrupted=True)
            self._open_social_hold(context_events, dt)
            return True
        if (
            self._sleep_hold_broken()
            or self.current_action == "dead"
            or (held and self.current_action != held and self._exclusive_action_timer <= 0.0)
        ):
            self._action_hold_s = 0.0
            self._exclusive_action_timer = 0.0
            self._finish_action_hold(interrupted=True)
            return True
        if was_social and self._exclusive_action_timer <= 0.0:
            self._finish_action_hold(interrupted=False)
            return True
        if self._action_hold_s <= 0.0 and self._exclusive_action_timer <= 0.0 and brain:
            self._finish_action_hold(interrupted=False)
        return True

    def _record_executed_action(
        self,
        *,
        dt: float,
        executed: str,
        reward: float,
        context_events: list[str],
        decided_action: str | None,
        overridden: bool,
        override_source: str | None,
        novelty: float,
        conflict: float,
        intensity: float,
        commit_affect: dict | None,
    ) -> None:
        """Commit now, or keep the action and commit when the hold ends."""
        if not self.action_hold or str(self.current_action or executed) == "dead":
            self.commit_executed_transition(
                action=executed,
                reward=reward,
                context_events=context_events,
                contact_id=self._perceived_contact(),
                decided_action=decided_action,
                overridden=overridden,
                override_source=override_source,
                novelty=novelty,
                conflict=conflict,
                intensity=intensity,
                affective_inputs=commit_affect,
            )
            return
        # Affect for this bout is advanced per tick. The closing commit must
        # use that host interval (already zeroed) and not the legacy 1 s step
        # that applies when the brain was not asked, or after save/load.
        self._nm_use_host_dt = True
        visible = str(self.current_action or executed or "idle")
        source = override_source
        if visible != str(executed or "") and not source:
            source = "body"
        self._hold_end_reason = None
        self._hold_started_at = float(self.sim_time) - float(dt)
        self._hold_reward_sum = float(reward)
        self._hold_reward_n = 1
        before = getattr(self, "_hold_open_before", None)
        self._hold_commit = {
            "action": visible,
            "decided": decided_action,
            "overridden": bool(overridden) or visible != str(executed or ""),
            "source": source,
            "before": dict(before) if isinstance(before, dict) else None,
            "context": list(context_events or []),
            "contact": self._perceived_contact(),
            "novelty": float(novelty),
            "conflict": float(conflict),
            "intensity": float(intensity),
            "affect": commit_affect,
        }
        if commit_affect is None:
            # decision_only does not move affect. The bout's ticks do.
            self._advance_affect_while_awake(dt)
        if self._exclusive_action_timer > 0.0 or self._exclusive_offer_this_tick:
            self._action_hold_s = 0.0
            if self._exclusive_action_timer <= 0.0:
                self._finish_action_hold(interrupted=False)
            return
        if (
            self._hold_bout_duration_s is not None
            and self._hold_bout_action == visible
        ):
            sampled = float(self._hold_bout_duration_s)
        else:
            sampled = sample_action_duration(visible, self._duration_rng)
            self._hold_bout_duration_s = float(sampled)
            self._hold_bout_action = visible
            self._hold_bout_elapsed_s = min(float(dt), float(sampled))
        if visible in HOLD_AT_RESOURCE_ACTIONS and float(self._hold_bout_elapsed_s) <= 0.0:
            # Still walking. The sampled bout starts when the animal arrives.
            remaining = float(sampled)
        elif visible in HOLD_AT_RESOURCE_ACTIONS:
            remaining = float(sampled) - float(self._hold_bout_elapsed_s)
        else:
            remaining = float(sampled) - float(dt)
        if remaining <= 1e-9:
            self._action_hold_s = 0.0
            self._finish_action_hold(interrupted=False)
            return
        self._action_hold_s = remaining

    def _begin_exclusive_offer(self, offer_type: str) -> None:
        meta = SOCIAL_OFFER_TYPES.get(offer_type)
        if not meta or not meta.exclusive:
            return
        self.current_action = offer_type
        self._exclusive_offer_this_tick = True
        if self.action_hold:
            sampled = sample_action_duration(offer_type, self._duration_rng)
            spent = float(self._sim_step_dt or 0.0)
            duration = max(0.0, float(sampled) - spent)
        else:
            duration = float(meta.duration)
        self._exclusive_action_timer = max(float(self._exclusive_action_timer), duration)

    def export_action_hold(self) -> dict:
        commit = self._hold_commit if isinstance(self._hold_commit, dict) else None
        affect = commit.get("affect") if commit else None
        return {
            "action_hold_s": float(self._action_hold_s),
            "hold_reward_sum": float(self._hold_reward_sum),
            "hold_reward_n": int(self._hold_reward_n),
            "hold_started_at": self._hold_started_at,
            "hold_bout_duration_s": self._hold_bout_duration_s,
            "hold_bout_action": self._hold_bout_action,
            "hold_bout_elapsed_s": float(self._hold_bout_elapsed_s),
            "hold_commit": None
            if commit is None
            else {
                "action": commit.get("action"),
                "decided": commit.get("decided"),
                "overridden": bool(commit.get("overridden")),
                "source": commit.get("source"),
                "context": list(commit.get("context") or []),
                "contact": commit.get("contact"),
                "novelty": float(commit.get("novelty") or 0.0),
                "conflict": float(commit.get("conflict") or 0.0),
                "intensity": float(commit.get("intensity") or 1.0),
                "affect": dict(affect) if isinstance(affect, dict) else None,
            },
        }

    def restore_action_hold(self, payload: dict | None) -> None:
        """Carry a remaining hold, or leave it cleared when the save has none."""
        self._action_hold_s = 0.0
        self._hold_commit = None
        self._hold_reward_sum = 0.0
        self._hold_reward_n = 0
        self._hold_started_at = None
        self._hold_end_reason = None
        self._clear_hold_bout_rate()
        if not isinstance(payload, dict) or "action_hold_s" not in payload:
            return
        try:
            remaining = float(payload.get("action_hold_s", 0.0) or 0.0)
        except (TypeError, ValueError):
            remaining = 0.0
        if remaining != remaining or remaining < 0.0 or remaining == float("inf"):
            remaining = 0.0
        self._action_hold_s = remaining
        try:
            self._hold_reward_sum = float(payload.get("hold_reward_sum", 0.0) or 0.0)
        except (TypeError, ValueError):
            self._hold_reward_sum = 0.0
        try:
            self._hold_reward_n = int(payload.get("hold_reward_n", 0) or 0)
        except (TypeError, ValueError):
            self._hold_reward_n = 0
        started = payload.get("hold_started_at")
        try:
            self._hold_started_at = None if started is None else float(started)
        except (TypeError, ValueError):
            self._hold_started_at = None
        duration_raw = payload.get("hold_bout_duration_s")
        try:
            duration = None if duration_raw is None else float(duration_raw)
        except (TypeError, ValueError):
            duration = None
        if duration is not None and math.isfinite(duration) and duration > 0.0:
            self._hold_bout_duration_s = duration
            action_raw = payload.get("hold_bout_action")
            self._hold_bout_action = None if action_raw is None else str(action_raw)
            try:
                elapsed = float(payload.get("hold_bout_elapsed_s", 0.0) or 0.0)
            except (TypeError, ValueError):
                elapsed = 0.0
            if not math.isfinite(elapsed) or elapsed < 0.0:
                elapsed = 0.0
            self._hold_bout_elapsed_s = min(duration, elapsed)
        elif remaining > 0.0 and self._hold_started_at is not None:
            elapsed = max(0.0, float(self.sim_time) - float(self._hold_started_at))
            self._hold_bout_duration_s = elapsed + remaining
            self._hold_bout_action = str(self.current_action or "")
            self._hold_bout_elapsed_s = elapsed
        raw = payload.get("hold_commit")
        if isinstance(raw, dict):
            decided = raw.get("decided")
            affect = raw.get("affect")
            self._hold_commit = {
                "action": str(raw.get("action") or self.current_action or "idle"),
                "decided": None if decided is None else str(decided),
                "overridden": bool(raw.get("overridden")),
                "source": raw.get("source"),
                "context": [str(item) for item in list(raw.get("context") or [])],
                "contact": raw.get("contact"),
                "novelty": float(raw.get("novelty") or 0.0),
                "conflict": float(raw.get("conflict") or 0.0),
                "intensity": float(raw.get("intensity") or 1.0),
                "affect": dict(affect) if isinstance(affect, dict) else None,
            }
        elif remaining > 0.0:
            # Timer without a stashed episode: keep the action, commit a plain one later.
            self._hold_commit = {
                "action": str(self.current_action or "idle"),
                "decided": str(self.current_action or "idle"),
                "overridden": False,
                "source": None,
                "context": [],
                "novelty": 0.0,
                "conflict": 0.0,
                "intensity": 1.0,
                "affect": None,
            }
        if self._hold_commit is not None or self._action_hold_s > 0.0:
            # The core pending context and host-dt flag are not in the save.
            # A live closing commit already zeroed the affect interval and
            # integrates neuromodulators with dt 0. Do the same after load,
            # instead of the legacy 1 s step used when the flag is absent.
            self._nm_use_host_dt = True
            pending = getattr(self, "_pending_commit_context", None)
            if not isinstance(pending, dict):
                pending = {}
                self._pending_commit_context = pending
            pending["time_elapsed"] = 0.0
            pending["step_elapsed"] = 0.0

    def sim_step(self, dt: float) -> None:
        self._in_sim_step = True
        try:
            self._sim_step_body(dt)
        finally:
            self._in_sim_step = False
            self._hold_rate_fraction = None

    def _sim_step_body(self, dt: float) -> None:
        self.sim_time += dt
        self._sim_step_dt = float(dt)
        self._exclusive_offer_this_tick = False
        self._food_acquired_this_tick = False
        self._water_acquired_this_tick = False
        was_social = self.action_hold and self._exclusive_action_timer > 0.0
        self._tick_exclusive_action(dt)
        self._check_offer_timeout()
        # A need-bout yields once thirst or hunger enters the penalty band,
        # unless Process S itself is already in the critical band. The animal
        # has to be awake before this tick's decision, or drink stays impossible.
        if self._must_wake_to_drink_or_eat() and (
            self.is_sleeping or self._sleep_entered_by_need
        ):
            self._wake_from_sleep()
            # A held sleep bout would otherwise replay sleep on this tick
            # and put the animal back down before it can eat or drink.
            held = ""
            if isinstance(self._hold_commit, dict):
                held = str(self._hold_commit.get("action") or "")
            if held == "sleep" or self.current_action == "sleep":
                self._action_hold_s = 0.0
                if self._hold_commit is not None:
                    self._finish_action_hold(interrupted=True)
                self.current_action = "rest"

        self._perceive()
        # A need-sleep tick must not also accumulate waking pressure. At
        # SLEEP_RECOVERY_DURATION_FACTOR 9 the waking increment is larger than
        # one slice of recovery, so applying both on the onset tick raises
        # Process S and can cross the 0.95 sleep-deprivation line.
        wake_before_tick = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        sleep_tick = self._need_sleep_requires_bout()
        if not self.is_sleeping and not sleep_tick:
            # Keep wakefulness dynamics on simulation time scale (not wall clock),
            # matching compressed sleep recovery used by this demo.
            try:
                wake_elapsed_s = max(0.0, float(dt)) * WAKEFULNESS_ACCUMULATION_FACTOR
                self.wakefulness.update_waking(elapsed_seconds=wake_elapsed_s)
            except Exception:
                pass
            if self._need_sleep_requires_bout():
                # Crossing 0.70 on this tick still belongs to sleep. Rolling
                # all the way back would leave Process S below 0.70, and the
                # bout would never open. Keep the onset threshold and drop
                # only the surplus waking increment.
                if wake_before_tick < SLEEP_WAKEFULNESS_THRESHOLD:
                    self.wakefulness.wakefulness = SLEEP_WAKEFULNESS_THRESHOLD
                else:
                    self.wakefulness.wakefulness = wake_before_tick
        context_events = self._build_context_events()
        novelty = self._compute_novelty()
        host_dt = _host_dt(dt)
        conflict = self._compute_conflict(host_dt)
        intensity = self._compute_intensity()
        if self._maintain_action_hold(
            dt,
            host_dt,
            context_events,
            was_social=was_social,
        ):
            return
        # One game dt per tick. step() moves the host clock; the paired
        # commit omits dt so the same tick is not counted twice. Ticks that
        # do not call step() advance the clock explicitly.
        advanced_by_step = False
        if self._should_continue_sleeping() or self._need_sleep_requires_bout():
            # Mandatory recovery: the core is not asked, and the episode
            # records that the body kept sleep. Reflexes still resolve, so
            # panic_hide can interrupt the bout on this tick.
            decided_action = None
            executed, overridden, override_source = self._resolve_executed_action(
                "sleep",
                context_events,
            )
            if executed == "sleep":
                overridden = True
                override_source = override_source or "homeostatic:sleep_recovery"
        elif self.replaced_policy_action:
            decided_action = str(self.replaced_policy_action)
            executed, overridden, override_source = self._resolve_executed_action(
                decided_action,
                context_events,
            )
        else:
            drive_bias = self._physiological_drive_bias()
            decided_action = self.step(
                context_events=context_events,
                reward=None,
                novelty=novelty,
                conflict=conflict,
                intensity=intensity,
                decision_only=True,
                physiological_bias=drive_bias or None,
                dt=host_dt,
            )
            advanced_by_step = True
            executed, overridden, override_source = self._resolve_executed_action(
                str(decided_action or "idle"),
                context_events,
            )
        before = self._physiology_snapshot()
        self._hold_open_before = dict(before)
        if self.resources is None:
            water_before = pellets_before = hay_before = None
        else:
            water_before = float(self.resources.water)
            pellets_before = float(self.resources.food_pellets)
            hay_before = float(self.resources.hay)
        self._interpret_action(executed)
        self._finish_travel_goal(executed, water_before, pellets_before, hay_before)
        self._social_step()
        self._apply_sleep_recovery(dt)
        reward = self._compute_reward(before=before, executed_action=executed)
        asleep_affect = False
        if not advanced_by_step:
            self.advance_time(host_dt)
            # Need-sleep did not call step(), so commit would reuse the
            # previous decision's affect dt (or the 1 s default). One asleep
            # advance owns this tick; commit must not integrate a second one.
            if self.is_sleeping and self._sleep_entered_by_need:
                self._advance_affect_while_asleep(host_dt)
                asleep_affect = True
        # The commit's derived impulse is a waking appraisal. On a need-sleep
        # tick the reward is mostly -stress, and that impulse is large enough
        # to cancel the 4x sleep recovery and hold the axis near 0.77. The
        # asleep advance is this tick's affect change. The episode is still
        # recorded.
        commit_affect = None
        if asleep_affect:
            commit_affect = {axis: 0.0 for axis in self.affective_space.axes}
        self._record_executed_action(
            dt=dt,
            executed=executed,
            reward=reward,
            context_events=context_events,
            decided_action=None if decided_action is None else str(decided_action),
            overridden=overridden,
            override_source=override_source,
            novelty=novelty,
            conflict=conflict,
            intensity=intensity,
            commit_affect=commit_affect,
        )
        if (
            self.is_sleeping
            and isinstance(self._hold_commit, dict)
            and str(self._hold_commit.get("action") or "") == "dust_bath"
        ):
            self._finish_action_hold(interrupted=True)
        self._resource_metabolism_step(dt)
        self._apply_unmet_need_cost(dt)

        self._advance_autonomous_body(dt)

        self._age_step(dt)

    def _build_context_events(self) -> list[str]:
        events: list[str] = [f"zone:{self.position}"]

        if self.resources:
            food_level = self._food_availability()
            if food_level < 0.15:
                events.append("food_critical")
            elif food_level < 0.4:
                events.append("food_low")
            else:
                events.append("food_ok")

            if self.resources.water < 0.2:
                events.append("water_critical")

        contact_count = sum(1 for p in self.perceived_others if p.category == "contact")
        if contact_count > 0:
            events.append(f"social_contact:{min(contact_count, 3)}")

        nearby_unknown = any(p.category == "unknown_nearby" for p in self.perceived_others)
        if nearby_unknown:
            events.append("stranger_nearby")

        if self._alarm_heard_this_tick:
            events.append("alarm_call")

        if self.is_pregnant:
            events.append("pregnant")
        if self.heat_cycle and self.heat_cycle.phase == "estrus":
            events.append("estrus")
        if not self.is_mature:
            events.append("juvenile")

        if self.stress > 0.6:
            events.append("high_stress")
        if self.boredom > 0.6:
            events.append("bored")

        dustbath_free = self.resources is None or self.resources.dustbath_lock is None
        if dustbath_free:
            events.append("env:dustbath_available")

        hunger_value = _clamp(self.hunger, 0.0, 1.0)
        if hunger_value >= HUNGER_CRITICAL_THRESHOLD:
            events.append("hunger_critical")
        elif hunger_value >= HUNGER_NEED_THRESHOLD:
            events.append("hunger_high")

        thirst_value = _clamp(self.thirst, 0.0, 1.0)
        if thirst_value >= THIRST_CRITICAL_THRESHOLD:
            events.append("thirst_critical")
        elif thirst_value >= THIRST_NEED_THRESHOLD:
            events.append("thirst_high")

        wakefulness_value = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        if wakefulness_value >= 0.9:
            events.append("wakefulness_critical")
        elif wakefulness_value >= SLEEP_WAKEFULNESS_THRESHOLD:
            events.append("wakefulness_high")

        if self.physiology_as_policy:
            events.append(f"hunger_bin:{int(hunger_value * 4)}")
            events.append(f"thirst_bin:{int(thirst_value * 4)}")
            events.append(f"wake_bin:{int(wakefulness_value * 4)}")
            if self._courtship_target() is not None:
                events.append("courtship_ready")

        return events

    def _physiology_snapshot(self) -> dict[str, float]:
        return {
            "hunger": _clamp(self.hunger, 0.0, 1.0),
            "thirst": _clamp(self.thirst, 0.0, 1.0),
            "wakefulness": _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0),
        }

    def _compute_reward(
        self,
        before: dict[str, float] | None = None,
        executed_action: str | None = None,
    ) -> float:
        reward = 0.0

        reward -= _clamp(self.hunger - 0.4, 0.0, 1.0) * 0.25
        reward -= _clamp(self.thirst - 0.35, 0.0, 1.0) * 0.35
        if before is not None:
            hunger_drop = float(before.get("hunger", self.hunger)) - _clamp(self.hunger, 0.0, 1.0)
            thirst_drop = float(before.get("thirst", self.thirst)) - _clamp(self.thirst, 0.0, 1.0)
            wake_drop = float(before.get("wakefulness", 0.0)) - _clamp(
                float(self.wakefulness.wakefulness), 0.0, 1.0
            )
            reward += _clamp(hunger_drop, -1.0, 1.0) * 0.8
            reward += _clamp(thirst_drop, -1.0, 1.0) * 0.8
            reward += _clamp(wake_drop, -1.0, 1.0) * 0.5
            action_name = str(executed_action or "")
            if (
                action_name == "eat"
                and hunger_drop <= 1e-9
                and float(before.get("hunger", 0.0)) >= HUNGER_NEED_THRESHOLD
            ):
                reward -= 0.2
            if (
                action_name == "drink"
                and thirst_drop <= 1e-9
                and float(before.get("thirst", 0.0)) >= THIRST_NEED_THRESHOLD
            ):
                reward -= 0.2
            if self.physiology_as_policy:
                reward += self._policy_need_alignment(
                    before,
                    hunger_drop=hunger_drop,
                    thirst_drop=thirst_drop,
                    wake_drop=wake_drop,
                )

        if self._last_social_was_positive:
            reward += 0.2
            self._last_social_was_positive = False

        return _clamp(reward, -1.0, 1.0)

    def _policy_need_alignment(
        self,
        before: dict[str, float],
        *,
        hunger_drop: float,
        thirst_drop: float,
        wake_drop: float,
    ) -> float:
        """Credit measured relief. Choosing eat or drink without a drop is not a success."""
        bonus = 0.0
        hunger = float(before.get("hunger", 0.0))
        thirst = float(before.get("thirst", 0.0))
        wake = float(before.get("wakefulness", 0.0))
        if hunger_drop > 1e-6:
            bonus += 0.35
        elif hunger >= HUNGER_NEED_THRESHOLD:
            bonus -= 0.15
        if thirst_drop > 1e-6:
            bonus += 0.35
        elif thirst >= THIRST_NEED_THRESHOLD:
            bonus -= 0.15
        if wake_drop > 1e-6:
            bonus += 0.35
        elif wake >= SLEEP_WAKEFULNESS_THRESHOLD:
            bonus -= 0.15
        return bonus

    def _physiological_drive_bias(self) -> dict[str, float]:
        """Soft policy input. It does not replace the selected action."""
        if not self.physiology_as_policy:
            return {}
        bias: dict[str, float] = {}
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        if hunger > 0.4:
            bias["eat"] = (hunger - 0.4) * 1.8
        if thirst > 0.35:
            bias["drink"] = (thirst - 0.35) * 1.9
        if wake > 0.5:
            bias["sleep"] = (wake - 0.5) * 1.5
        social = self._social_policy_bias()
        if social > 0.0:
            bias["socialize"] = social
        return bias

    def _social_policy_bias(self) -> float:
        bias = 0.0
        if self.perceived_others:
            bias = 0.2
            if any(item.category in {"contact", "nearby", "unknown_nearby"} for item in self.perceived_others):
                bias += 0.25
            if self._courtship_target() is not None:
                bias += 0.65
        if self.perceived_scent_marks:
            # A fresh mark in this zone is a cue that a companion was here.
            bias += 0.08
        return bias

    def _mating_compatibility(self, other: "ChinchillaAgent") -> float | None:
        """Pair compatibility used only to rank. ``None`` means the call failed."""
        distance = _pair_genome_distance(self, other)
        try:
            return float(
                compute_compatibility(
                    _reproduction_snapshot(self, distance),
                    _reproduction_snapshot(other, distance),
                )
            )
        except Exception:
            return None

    def _courtship_target(self) -> "ChinchillaAgent | None":
        if self.sex != "M" or not self.is_mature:
            return None
        eligible: list[ChinchillaAgent] = []
        for perceived in self.perceived_others:
            if perceived.public_state.sex != "F":
                continue
            if perceived.category not in {"contact", "nearby"}:
                continue
            candidate = self._find_agent_by_id(perceived.agent_id)
            if candidate is None or not candidate.is_mature or candidate.is_pregnant:
                continue
            heat = candidate.heat_cycle
            if heat is None or heat.phase != "estrus":
                continue
            eligible.append(candidate)
        if not eligible:
            return None
        best = eligible[0]
        best_compatibility: float | None = None
        for candidate in eligible:
            compatibility = self._mating_compatibility(candidate)
            if compatibility is None:
                return eligible[0]
            if best_compatibility is None or compatibility > best_compatibility:
                best = candidate
                best_compatibility = compatibility
        return best

    def _apply_unmet_need_cost(self, dt: float) -> None:
        """Ignored hunger, thirst, and sleep spend energy when the policy owns them.

        A drink or eat action waives the matching cost only while a real sip
        or bite is still possible, or one already landed this tick. Standing
        at a dry waterer or empty bowls keeps the cost on.
        """
        if not self.physiology_as_policy or self.mortality_system.is_dead():
            return
        safe_dt = max(0.0, float(dt))
        cost = 0.0
        hunger_served = self._food_acquired_this_tick or (
            self.current_action == "eat" and self._food_is_edible()
        )
        thirst_served = self._water_acquired_this_tick or (
            self.current_action == "drink" and self._water_is_drinkable()
        )
        if _clamp(self.hunger, 0.0, 1.0) >= HUNGER_NEED_THRESHOLD and not hunger_served:
            cost += UNMET_HUNGER_ENERGY_PER_S * safe_dt
        if _clamp(self.thirst, 0.0, 1.0) >= THIRST_NEED_THRESHOLD and not thirst_served:
            cost += UNMET_THIRST_ENERGY_PER_S * safe_dt
        # A rate meal lasts tens of seconds. Charging the sleep cost for that
        # whole bout exhausts the animal before the bout can end and the
        # night can open. Hunger and thirst costs still apply.
        if (
            self._needs_sleep_action()
            and self.current_action not in {"sleep", "eat", "drink"}
            and not self.is_sleeping
        ):
            cost += UNMET_SLEEP_ENERGY_PER_S * safe_dt
        if cost > 0.0:
            self.energy = max(0.0, float(self.energy) - cost)

    def _apply_penalty_band_stress(self) -> None:
        """One metabolism second of penalty-band hunger or thirst raises stress.

        Called from ``_apply_metabolism_second``, which already runs once per
        simulated second, so 1x and 5x see the same impulse train.
        """
        if self.mortality_system.is_dead():
            return
        if self._meal_relieved_this_second:
            self._meal_relieved_this_second = False
            return
        stress = 0.0
        if _clamp(self.hunger, 0.0, 1.0) >= HUNGER_NEED_THRESHOLD:
            stress += HUNGER_PENALTY_STRESS_PER_S
        if _clamp(self.thirst, 0.0, 1.0) >= THIRST_NEED_THRESHOLD:
            stress += THIRST_PENALTY_STRESS_PER_S
        if stress > 0.0:
            self._apply_affect_impulse(stress=stress, intensity=1.0)

    def _resolve_executed_action(
        self,
        decided: str,
        context_events: list[str],
    ) -> tuple[str, bool, str | None]:
        """Apply reflex, homeostatic, and travel overrides to the core's choice.

        The core decision is unchanged. A walk to food or water holds the
        executed action until the animal bites, the bowl is empty, the walk
        times out, or a reflex, alarm, or sleep bout cancels it.
        """
        action = str(decided or "idle")
        overridden = False
        source: str | None = None
        events = set(context_events or [])
        cooldown_before = dict(self._reflex_last_activation)
        reflex_action, reflex_id = self._select_unconditioned_reflex_detail(context_events)
        # Thirst and hunger already raise stress on every tick. panic_hide
        # would then turn the walk around before the second hop, and a short
        # dt does it sooner. That stress is the need the walk is serving.
        # Alarm and any other shelter cue still win, and the cooldown stays
        # free for them.
        if self._reflex_is_only_need_stress(reflex_action, reflex_id, events):
            self._reflex_last_activation.clear()
            self._reflex_last_activation.update(cooldown_before)
            reflex_action, reflex_id = None, None
        # Unmet thirst raises stress, and panic_hide would cancel the drink
        # the penalty band is about to start. Alarm still hides.
        served = self._penalty_service_action()
        if (
            served
            and reflex_action in {"hide", "flee"}
            and self._reflex_matched_only(reflex_id, events, frozenset({"high_stress"}))
        ):
            self._reflex_last_activation.clear()
            self._reflex_last_activation.update(cooldown_before)
            reflex_action, reflex_id = None, None
        if reflex_action is not None and reflex_action != action:
            action = reflex_action
            overridden = True
            source = f"reflex:{reflex_id}" if reflex_id else "reflex"
        timed_out = self._travel_action if self._travel_timed_out() else None
        cancelled_sleep_drops_walk = (
            action == "sleep"
            and self._travel_action not in {None, served}
            and not self._sleep_choice_becomes_bout()
        )
        if (
            served
            and served != timed_out
            and (action not in {"hide", "flee", "sleep"} or cancelled_sleep_drops_walk)
            and action != served
        ):
            # The band is already spending lethal energy. Holding the brain's
            # other choice just to interrupt it next tick never reaches the bowl.
            # A walk that just timed out is not restarted on this same tick,
            # and sleep is not replaced. The exception is a sleep the band
            # cancels during a walk to the other bowl: the clear below drops
            # that walk, so the served action has to start on this tick.
            action = served
            overridden = True
            source = f"homeostatic:penalty_{served}"
        if served and served != timed_out and self._travel_action not in {None, served}:
            self._clear_travel_goal()
        if self.physiology_as_policy:
            gated = action
        else:
            gated = self._apply_homeostatic_action_policy(action)
        if gated != action:
            source = self._describe_homeostatic_override(action, gated)
            action = gated
            overridden = True

        reflex_breaks_travel = reflex_action in {"hide", "flee"} or (
            reflex_action is not None
            and self._travel_action is not None
            and reflex_action != self._travel_action
        )
        sleep_starts_bout = action == "sleep" and self._sleep_choice_becomes_bout()
        if sleep_starts_bout or "alarm_call" in events or reflex_breaks_travel:
            self._clear_travel_goal()
            return action, overridden, source

        if self._travel_timed_out():
            self._clear_travel_goal()

        self._redirect_travel_for_critical_need()
        if self._travel_action is not None:
            self._refresh_travel_target()
            if self._travel_action is not None:
                return (
                    self._travel_action,
                    True,
                    f"homeostatic:travel_{self._travel_action}",
                )

        if action in HOLD_AT_RESOURCE_ACTIONS and not self._at_consumption_goal(action):
            if self._begin_travel(action):
                return action, True, f"homeostatic:travel_{action}"
        return action, overridden, source

    def _penalty_service_action(self) -> str | None:
        """Drink or eat while a penalty band is open and the brain may act.

        A replaced policy (the rest ablation) is left alone. Thirst spends
        energy faster, so it wins when both bands are open and the waterer
        can still give a sip. A dry waterer does not force drink; hunger can
        then take eat when a bowl still has food. Empty bowls do the same
        for drink when water remains. ``action_hold`` off keeps the per-tick
        body unchanged.
        """
        if not self.action_hold or not self.physiology_as_policy:
            return None
        if self.replaced_policy_action:
            return None
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        threshold = float(self.action_hold_interrupt_threshold)
        water_ok = self.resources is None or self._water_is_drinkable()
        food_ok = self.resources is None or self._food_is_edible()
        thirst_hot = thirst > threshold or thirst >= THIRST_NEED_THRESHOLD
        hunger_hot = hunger > threshold or hunger >= HUNGER_NEED_THRESHOLD
        if thirst_hot and water_ok:
            return "drink"
        if hunger_hot and food_ok:
            return "eat"
        # A penalty wake stays open until availability. Keep serving that
        # meal; otherwise the animal socializes or runs the wheel while
        # sleep stays closed and the unmet-sleep cost drains energy.
        if self._wake_for_meal:
            if self._needs_drink_action() and water_ok:
                return "drink"
            if self._needs_eat_action() and food_ok:
                return "eat"
        return None

    def _reflex_matched_only(
        self,
        reflex_id: str | None,
        events: set[str],
        only: frozenset[str],
    ) -> bool:
        if "alarm_call" in events:
            return False
        reflex = next(
            (item for item in self.unconditioned_reflexes if item.reflex_id == reflex_id),
            None,
        )
        if reflex is None:
            return False
        matched = (set(reflex.trigger_any) | set(reflex.trigger_all)) & set(events)
        return matched == set(only)

    def _reflex_is_only_need_stress(
        self,
        reflex_action: str | None,
        reflex_id: str | None,
        events: set[str],
    ) -> bool:
        """True when a shelter reflex matched nothing but the walk's own stress."""
        if self._travel_action is None or reflex_action not in {"hide", "flee"}:
            return False
        if "alarm_call" in events:
            return False
        reflex = next(
            (item for item in self.unconditioned_reflexes if item.reflex_id == reflex_id),
            None,
        )
        if reflex is None:
            return False
        matched = (set(reflex.trigger_any) | set(reflex.trigger_all)) & set(events)
        return matched == {"high_stress"}

    def _clear_travel_goal(self) -> None:
        self._travel_action = None
        self._travel_target = None
        self._travel_started_at = None

    def _travel_timed_out(self) -> bool:
        started = self._travel_started_at
        if started is None or self._travel_action is None:
            return False
        return (float(self.sim_time) - float(started)) >= TRAVEL_GOAL_TIMEOUT_S

    def _at_consumption_goal(self, action: str) -> bool:
        """True when this tick can bite without walking further."""
        if action == "drink":
            return str(self.position) == "waterer"
        if action == "dust_bath":
            return str(self.position) == "dustbath"
        if action != "eat":
            return False
        here = self._food_source_here()
        return here is not None and self._food_stock(here) > 0.05

    def _begin_travel(self, action: str) -> bool:
        """Remember a walk. False when eat has no bowl left to walk to."""
        if action == "drink":
            target: str | None = "waterer"
        elif action == "dust_bath":
            target = "dustbath"
        elif action == "eat":
            target = self._eat_travel_zone()
            if target is None and self._at_consumption_goal("eat"):
                target = str(self.position)
        else:
            return False
        if not target:
            return False
        self._travel_action = action
        self._travel_target = target
        self._travel_started_at = float(self.sim_time)
        return True

    def _refresh_travel_target(self) -> None:
        """Eat aim follows the bowls. A dry pair ends the walk after this bite attempt."""
        if self._travel_action == "drink":
            self._travel_target = "waterer"
            return
        if self._travel_action == "dust_bath":
            self._travel_target = "dustbath"
            return
        if self._travel_action != "eat":
            return
        zone = self._eat_travel_zone()
        if zone is not None:
            self._travel_target = zone
            return
        if self._at_consumption_goal("eat") or self._food_availability() <= 0.05:
            self._travel_target = str(self.position)

    def _redirect_travel_for_critical_need(self) -> None:
        """Critical thirst replaces a food walk; a dry waterer yields to food."""
        if self._travel_action is None:
            return
        thirst = _clamp(self.thirst, 0.0, 1.0)
        hunger = _clamp(self.hunger, 0.0, 1.0)
        water_ok = self.resources is None or self._water_is_drinkable()
        food_ok = self.resources is None or self._food_is_edible()
        if self._travel_action == "eat" and thirst >= THIRST_CRITICAL_THRESHOLD and water_ok:
            self._begin_travel("drink")
            return
        if (
            self._travel_action == "eat"
            and not food_ok
            and thirst >= THIRST_NEED_THRESHOLD
            and water_ok
        ):
            self._begin_travel("drink")
            return
        if self._travel_action != "drink" or not food_ok:
            return
        dry_waterer_yields_to_food = (not water_ok) and hunger >= HUNGER_NEED_THRESHOLD
        critical_hunger_without_critical_thirst = (
            hunger >= HUNGER_CRITICAL_THRESHOLD and thirst < THIRST_CRITICAL_THRESHOLD
        )
        if dry_waterer_yields_to_food or critical_hunger_without_critical_thirst:
            if not self._begin_travel("eat"):
                self._clear_travel_goal()


    def _travel_bite_impossible(self, action: str) -> bool:
        """True when this tick cannot take a portion, so the walk must end.

        Empty bowls and a dry waterer count in both modes. In policy mode a
        need under 0.50 / 0.48 (lower when pregnant) is the same refusal as
        ``_try_acquire_resource``, so the walk does not wait out 15 s.
        """
        if self.resources is None:
            return False
        if action == "drink":
            if float(self.resources.water) <= 0.02:
                return True
            return self.physiology_as_policy and not self._needs_drink_action()
        if action == "dust_bath":
            return self._dustbath_lock_blocks_visit()
        if action != "eat":
            return False
        if self._food_stock("food_pellets") <= 0.05 and self._food_stock("hay") <= 0.05:
            return True
        return self.physiology_as_policy and not self._needs_eat_action()

    def _finish_travel_goal(
        self,
        executed: str,
        water_before: float | None,
        pellets_before: float | None,
        hay_before: float | None,
    ) -> None:
        """End the walk after one portion, or when a bite here is impossible."""
        action = self._travel_action
        if action is None or executed != action or self.resources is None:
            return
        if action == "dust_bath":
            if str(self.position) == "dustbath":
                self._clear_travel_goal()
            return
        if water_before is None or pellets_before is None or hay_before is None:
            return
        # A need under the availability line, or an empty goal, ends the walk
        # on this tick. Waiting out the 15 s timeout would spend sleep.
        if self._travel_bite_impossible(action):
            self._clear_travel_goal()
            return
        target = self._travel_target
        if target is None or str(self.position) != target:
            return
        if action == "drink":
            took = float(self.resources.water) < float(water_before) - 1e-12
            if took:
                self._clear_travel_goal()
            return
        took = (
            float(self.resources.food_pellets) < float(pellets_before) - 1e-12
            or float(self.resources.hay) < float(hay_before) - 1e-12
        )
        if took:
            self._clear_travel_goal()

    def _describe_homeostatic_override(self, before: str, after: str) -> str:
        wakefulness_value = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        hunger_value = _clamp(self.hunger, 0.0, 1.0)
        thirst_value = _clamp(self.thirst, 0.0, 1.0)
        wake_resume_threshold = SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS
        if self.is_sleeping and wakefulness_value >= wake_resume_threshold:
            return "homeostatic:sleep_recovery"
        if wakefulness_value >= SLEEP_CRITICAL_THRESHOLD:
            return "homeostatic:critical_sleep"
        if thirst_value >= THIRST_CRITICAL_THRESHOLD:
            return "homeostatic:critical_thirst"
        if hunger_value >= HUNGER_CRITICAL_THRESHOLD:
            return "homeostatic:critical_hunger"
        if after in {"drink", "eat", "sleep"}:
            return f"homeostatic:urgent_{after}"
        if before == "sleep":
            return "homeostatic:blocked_sleep"
        if before == "eat":
            return "homeostatic:blocked_eat"
        if before == "drink":
            return "homeostatic:blocked_drink"
        return f"homeostatic:{after}"

    def _compute_novelty(self) -> float:
        novelty = 0.0
        if any(p.category == "unknown_nearby" for p in self.perceived_others):
            novelty += 0.4
        return min(1.0, novelty)

    def _compute_conflict(self, host_dt: float = 0.0) -> float:
        conflict = 0.0
        exposed: set[str] = set()
        for perceived in self.perceived_others:
            if perceived.category != "contact":
                continue
            if perceived.public_state.affect_tone != "fearful":
                continue
            other_id = str(perceived.agent_id)
            if other_id in exposed:
                continue
            exposed.add(other_id)
            gain = self._fear_contagion_gain(other_id, host_dt, exposed=True)
            conflict += FEAR_CONTAGION_CONFLICT * gain
        for other_id in list(self._fear_contagion):
            if other_id in exposed:
                continue
            self._fear_contagion_gain(other_id, host_dt, exposed=False)
        conflict += self._bowl_crowd_conflict()
        return min(1.0, conflict)

    def _fear_contagion_gain(self, other_id: str, host_dt: float, *, exposed: bool) -> float:
        """Sensitivity to this neighbour's fearful tone.

        Exposure moves the gain toward the floor. Quiet time moves it back
        toward 1. Both use host seconds, so the result depends on the interval
        and not on how many times the tick function ran.
        """
        sensitivity, _stamp = self._fear_contagion.get(other_id, (1.0, float(self.sim_time)))
        try:
            elapsed = float(host_dt)
        except (TypeError, ValueError):
            elapsed = 0.0
        if not math.isfinite(elapsed) or elapsed < 0.0:
            elapsed = 0.0
        sensitivity = float(sensitivity)
        if not math.isfinite(sensitivity):
            sensitivity = 1.0
        if exposed:
            tau = FEAR_CONTAGION_EXPOSURE_TAU_S
            if tau > 0.0 and elapsed > 0.0:
                retained = math.exp(-elapsed / tau)
                sensitivity = FEAR_CONTAGION_FLOOR + (sensitivity - FEAR_CONTAGION_FLOOR) * retained
        else:
            tau = FEAR_CONTAGION_RECOVERY_TAU_S
            if tau > 0.0 and elapsed > 0.0:
                retained = math.exp(-elapsed / tau)
                sensitivity = 1.0 - (1.0 - sensitivity) * retained
        sensitivity = min(1.0, max(FEAR_CONTAGION_FLOOR, sensitivity))
        self._fear_contagion[str(other_id)] = (sensitivity, float(self.sim_time))
        return sensitivity

    def _bowl_crowd_conflict(self) -> float:
        """Conflict from extra animals eating in this bowl zone.

        Pellets and hay are separate zones. An eater is an animal whose
        current action is eat while it stands in that zone. The first eater
        adds nothing; each further one adds ``BOWL_CROWD_CONFLICT``.
        """
        zone = str(self.position)
        if zone not in FOOD_BOWL_ZONES:
            return 0.0
        snapshot = self._zone_snapshot
        if snapshot is not None:
            # Eaters at the start of the tick, from the snapshot; this animal's own action as it is now.
            claimants = sum(1 for other in snapshot.eaters_in(zone) if other is not self)
            claimants += 1 if str(self.current_action) == "eat" else 0
            return 0.0 if claimants <= 1 else BOWL_CROWD_CONFLICT * float(claimants - 1)
        claimants = 0
        saw_self = False
        for other in self.colony:
            if other is self:
                saw_self = True
            if str(getattr(other, "position", "")) != zone:
                continue
            if str(getattr(other, "current_action", "")) != "eat":
                continue
            claimants += 1
        if not saw_self and str(self.current_action) == "eat":
            claimants += 1
        if claimants <= 1:
            return 0.0
        return BOWL_CROWD_CONFLICT * float(claimants - 1)

    def _compute_intensity(self) -> float:
        return min(2.0, 0.5 + self.arousal + abs(self.valence) * 0.5)

    def _needs_sleep_action(self) -> bool:
        wakefulness_value = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        if self.is_sleeping:
            return wakefulness_value >= (SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS)
        return wakefulness_value >= SLEEP_WAKEFULNESS_THRESHOLD

    def _needs_eat_action(self) -> bool:
        threshold = HUNGER_AVAILABILITY_THRESHOLD
        if self.is_pregnant:
            threshold = max(0.0, threshold - 0.08)
        return _clamp(self.hunger, 0.0, 1.0) >= threshold

    def _needs_drink_action(self) -> bool:
        threshold = THIRST_AVAILABILITY_THRESHOLD
        if self.is_pregnant:
            threshold = max(0.0, threshold - 0.08)
        return _clamp(self.thirst, 0.0, 1.0) >= threshold

    def _food_availability(self) -> float:
        if self.resources is None:
            return 0.0
        pellets = _clamp(float(getattr(self.resources, "food_pellets", 0.0) or 0.0), 0.0, 1.0)
        hay = _clamp(float(getattr(self.resources, "hay", 0.0) or 0.0), 0.0, 1.0)
        return max(pellets, hay)

    def _food_is_edible(self) -> bool:
        """True when at least one bowl still holds a bite above the crumb floor."""
        return (
            self._food_stock("food_pellets") > FOOD_BITE_STOCK_FLOOR
            or self._food_stock("hay") > FOOD_BITE_STOCK_FLOOR
        )

    def _water_is_drinkable(self) -> bool:
        """True when the waterer still holds a sip above the drop floor."""
        if self.resources is None:
            return False
        try:
            water = float(self.resources.water)
        except (TypeError, ValueError):
            return False
        return water > WATER_SIP_STOCK_FLOOR

    def _penalty_band_open(self) -> bool:
        """True while hunger or thirst is inside the unmet-need penalty band."""
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        return hunger >= HUNGER_NEED_THRESHOLD or thirst >= THIRST_NEED_THRESHOLD

    def _critical_need_open(self) -> bool:
        """True while hunger or thirst has reached the critical lethal band.

        The unmet-need band still starts at the need thresholds. Awake rest
        is forced to zero, and empty-resource energy penalties fire, only
        after hunger or thirst crosses the higher critical constants.
        """
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        return hunger >= HUNGER_CRITICAL_THRESHOLD or thirst >= THIRST_CRITICAL_THRESHOLD

    def _physiology_blocks_mating(self) -> bool:
        """Critical hunger or thirst of this animal blocks mating and conception."""
        return self._penalty_band_open()

    def _physiological_resource_share(self) -> float:
        """Satiety of this animal, independent of the shared bowl stock."""
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        return _clamp(min(1.0 - hunger, 1.0 - thirst), 0.0, 1.0)

    def _food_primary_source(self) -> str | None:
        if self.resources is None:
            return None
        pellets = _clamp(float(getattr(self.resources, "food_pellets", 0.0) or 0.0), 0.0, 1.0)
        hay = _clamp(float(getattr(self.resources, "hay", 0.0) or 0.0), 0.0, 1.0)
        if pellets <= 0.0 and hay <= 0.0:
            return None
        if pellets <= 0.0:
            return "hay"
        if hay <= 0.0:
            return "food_pellets"
        preferred = str(getattr(self, "_food_source_preference", "food_pellets"))
        if preferred in {"food_pellets", "hay"}:
            return preferred
        return None

    def _food_stock(self, source: str | None) -> float:
        if self.resources is None or source not in {"food_pellets", "hay"}:
            return 0.0
        attr = "hay" if source == "hay" else "food_pellets"
        try:
            raw = float(getattr(self.resources, attr, 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return _clamp(raw, 0.0, 1.0)

    def _food_zone_for_source(self, source: str | None) -> str | None:
        if source == "food_pellets":
            return "bowl_pellets"
        if source == "hay":
            return "bowl_hay"
        return None

    def _food_source_here(self) -> str | None:
        if self.position == "bowl_pellets":
            return "food_pellets"
        if self.position == "bowl_hay":
            return "hay"
        return None

    def _eat_travel_zone(self) -> str | None:
        """Bowl to walk to. None when the bowl underfoot can be eaten, or none can.

        The favorite comes from ``_food_primary_source``. A bowl at or under
        0.05 is not a bite, so an empty bowl sends the animal to the other
        one when that one is above the same threshold.
        """
        here = self._food_source_here()
        if here is not None and self._food_stock(here) > 0.05:
            return None
        if here is not None:
            other = "hay" if here == "food_pellets" else "food_pellets"
            if self._food_stock(other) > 0.05:
                return self._food_zone_for_source(other)
            return None
        primary = self._food_primary_source()
        if self._food_stock(primary) > 0.05:
            return self._food_zone_for_source(primary)
        if primary in {"food_pellets", "hay"}:
            other = "hay" if primary == "food_pellets" else "food_pellets"
            if self._food_stock(other) > 0.05:
                return self._food_zone_for_source(other)
        return None

    def _apply_homeostatic_action_policy(self, action: str) -> str:
        normalized = str(action or "idle")

        wakefulness_value = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        hunger_value = _clamp(self.hunger, 0.0, 1.0)
        thirst_value = _clamp(self.thirst, 0.0, 1.0)

        # Only a bout opened by real need keeps sleeping. Critical thirst
        # or hunger clears that bout in ``_should_continue_sleeping``.
        if self._should_continue_sleeping():
            return "sleep"

        # Critical sleep deprivation has absolute priority.
        if wakefulness_value >= SLEEP_CRITICAL_THRESHOLD:
            return "sleep"

        # Force urgent physiological actions when need is critical.
        if thirst_value >= THIRST_CRITICAL_THRESHOLD:
            return "drink"
        if hunger_value >= HUNGER_CRITICAL_THRESHOLD:
            return "eat"

        urgency_by_action = {
            "drink": thirst_value - THIRST_NEED_THRESHOLD,
            "eat": hunger_value - HUNGER_NEED_THRESHOLD,
            "sleep": wakefulness_value - SLEEP_WAKEFULNESS_THRESHOLD,
        }
        target_action, target_urgency = max(
            urgency_by_action.items(),
            key=lambda item: float(item[1]),
        )
        if target_urgency > 0.0 and normalized != target_action:
            return target_action

        if normalized == "sleep" and (not self._needs_sleep_action()):
            return "rest" if self.energy < 0.45 else "explore"
        if normalized == "eat" and (not self._needs_eat_action()):
            return "explore"
        if normalized == "drink" and (not self._needs_drink_action()):
            return "explore"
        return normalized

    def _must_wake_to_drink_or_eat(self) -> bool:
        """A penalty-band thirst or hunger ends a bout. Critical sleep still wins.

        The unmet-need cost stays on during sleep. The bout yields when the
        need band starts so the animal can drink or eat before hunger or
        thirst reach the critical lethal drain. Critical need is past that
        same need line, so a critical animal also wakes unless Process S is
        already at the sleep-death threshold. Waking there would skip
        recovery and die of sleep deprivation on the same tick.
        """
        thirst = _clamp(self.thirst, 0.0, 1.0)
        hunger = _clamp(self.hunger, 0.0, 1.0)
        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        penalty = thirst >= THIRST_NEED_THRESHOLD or hunger >= HUNGER_NEED_THRESHOLD
        if penalty and wake < SLEEP_CRITICAL_THRESHOLD:
            self._wake_for_meal = True
            return True
        if not self._wake_for_meal:
            return False
        # Critical Process S outranks the unfinished meal.
        if wake >= SLEEP_CRITICAL_THRESHOLD:
            self._wake_for_meal = False
            return False
        if (not self._needs_eat_action()) and (not self._needs_drink_action()):
            self._wake_for_meal = False
            return False
        return True

    def _wake_from_sleep(self) -> None:
        self.is_sleeping = False
        self._sleep_entered_by_need = False
        if self.current_action == "sleep":
            self.current_action = "rest"

    def _should_continue_sleeping(self) -> bool:
        if not self.is_sleeping or not self._sleep_entered_by_need:
            return False
        if self._must_wake_to_drink_or_eat():
            return False
        wakefulness_value = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        wake_resume_threshold = SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS
        return wakefulness_value >= wake_resume_threshold

    def _need_sleep_requires_bout(self) -> bool:
        """True when need sleep must start or stay open until Process S is 0.49.

        Onset is ``SLEEP_WAKEFULNESS_THRESHOLD`` (0.70). An open bout
        continues down to ``0.70 * SLEEP_HYSTERESIS`` (0.49). Penalty-band
        hunger or thirst ends the bout unless Process S is already critical.
        A sleep choice below onset is quiet rest and does not match.
        """
        mortality = getattr(self, "mortality_system", None)
        is_dead = getattr(mortality, "is_dead", None)
        if callable(is_dead) and is_dead():
            return False
        if self._must_wake_to_drink_or_eat():
            return False
        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        wake_resume_threshold = SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS
        if wake < wake_resume_threshold:
            return False
        if wake >= SLEEP_WAKEFULNESS_THRESHOLD:
            return True
        return bool(self._sleep_entered_by_need and self.is_sleeping)

    def _sleep_recovery_duration_s(self, dt: float) -> float:
        """Physiological seconds of this slice. Linear in ``dt``.

        ``SLEEP_MIN_RECOVERY_DURATION_S`` is not a per-tick floor. Short
        steps used to apply that floor on every call, so 1x restored energy
        and Process S several times faster than 10x over the same
        simulation second.
        """
        safe_dt = max(0.0, float(dt))
        return safe_dt * SLEEP_RECOVERY_DURATION_FACTOR

    def _advance_autonomous_body(self, dt: float) -> None:
        """Integrate the body in base steps so UI speed does not change metabolism.

        ``autonomous_tick`` spends cost in proportion to ``dt`` but rests once
        per call. Full slices of ``COLONY_BODY_STEP_S`` are applied and the
        remainder is carried. A short tail used to rest a full time, so the
        same simulation second restored more energy when it was split into
        uneven steps. While asleep the bout itself restores energy, and a
        waking tick must not run the body.

        While hunger or thirst is critical, awake rest is forced to zero on
        this animal's own energy system so passive recovery cannot cancel
        the lethal drain. The need band below that line still allows rest.
        The 1/12 s slicing stays unchanged.
        """
        if self.is_sleeping or getattr(self, "autonomous_runtime", None) is None:
            return
        remaining = _host_dt(dt)
        if remaining <= 0.0:
            return
        self._body_step_carry += remaining
        step = COLONY_BODY_STEP_S
        guard = 0
        energy_system = None
        original_update = None
        if self._critical_need_open():
            runtime = getattr(self, "autonomous_runtime", None)
            energy_system = getattr(runtime, "energy_system", None) if runtime is not None else None
            candidate = getattr(energy_system, "update", None) if energy_system is not None else None
            if callable(candidate):
                original_update = candidate

                def _update_without_awake_rest(
                    tick_dt: float,
                    cognitive_load: float = 1.0,
                    rest_time: float = 0.0,
                    _orig=original_update,
                ):
                    return _orig(tick_dt, cognitive_load=cognitive_load, rest_time=0.0)

                energy_system.update = _update_without_awake_rest
        try:
            while self._body_step_carry + 1e-12 >= step:
                self.autonomous_tick(step)
                self._body_step_carry -= step
                guard += 1
                if guard >= 100000:
                    break
        finally:
            if original_update is not None and energy_system is not None:
                energy_system.update = original_update
        if self._body_step_carry < 1e-9:
            self._body_step_carry = 0.0

    def _sleep_choice_becomes_bout(self) -> bool:
        """True when a ``sleep`` choice enters or keeps a real sleep bout.

        Mirrors ``_apply_sleep_recovery``: penalty-band thirst or hunger
        cancels sleep on the same tick (unless Process S is critical), and a
        ``sleep`` choice before Process S reaches onset becomes quiet rest.
        """
        if self._must_wake_to_drink_or_eat():
            return False
        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        return bool(self._sleep_entered_by_need or wake >= SLEEP_WAKEFULNESS_THRESHOLD)

    def _apply_sleep_recovery(self, dt: float) -> None:
        # A chosen "sleep" before Process S reaches onset is quiet rest.
        # ``_interpret_action`` marks the animal asleep before this runs, so
        # the continue check cannot treat that mark as a real bout. Only
        # ``_sleep_entered_by_need`` keeps the night open. Critical thirst
        # or hunger wakes the animal on this tick.
        if self._must_wake_to_drink_or_eat():
            if self.is_sleeping or self.current_action == "sleep" or self._sleep_entered_by_need:
                self._wake_from_sleep()
            return

        # panic_hide is a legitimate interrupt. Onset must not put the
        # animal back to sleep on the same tick the reflex hid it.
        if str(self.current_action or "") == "hide":
            if self.is_sleeping or self._sleep_entered_by_need:
                self._wake_from_sleep()
            return

        # The meal hold stays open through sleep onset. Opening the bout on
        # this tick sets is_sleeping, and the next eat or drink tick clears
        # it, which records a one-tick sleep bout.
        if str(self.current_action or "") in {"eat", "drink"}:
            if self.is_sleeping:
                self.is_sleeping = False
            return

        wake = _clamp(float(self.wakefulness.wakefulness), 0.0, 1.0)
        at_onset = wake >= SLEEP_WAKEFULNESS_THRESHOLD
        if at_onset:
            self._sleep_entered_by_need = True

        in_need_bout = self._sleep_entered_by_need and (
            self.is_sleeping or self.current_action == "sleep" or at_onset
        )
        if not in_need_bout:
            if self.current_action == "sleep" or self.is_sleeping:
                self._wake_from_sleep()
            return

        self.is_sleeping = True
        self._release_exclusive_locks()
        # Need-sleep already owns the body. A dust_bath hold would otherwise
        # stay committed for this onset tick after the lock is free.
        if isinstance(self._hold_commit, dict) and str(self._hold_commit.get("action") or "") == "dust_bath":
            self._finish_action_hold(interrupted=True)
        sleep_duration_s = self._sleep_recovery_duration_s(dt)
        try:
            self.wakefulness.update_sleeping(elapsed_seconds=sleep_duration_s)
        except Exception:
            pass

        try:
            runtime = getattr(self, "autonomous_runtime", None)
            if runtime is not None and hasattr(runtime, "energy_system"):
                runtime.energy_system.recover(rest_time=max(0.0, sleep_duration_s) / 60.0)
        except Exception:
            pass

        # Consolidate memories periodically while sleeping to avoid expensive
        # deep-sleep calls every simulation tick.
        self._sleep_consolidation_accum_s += sleep_duration_s
        if self._sleep_consolidation_accum_s >= SLEEP_CONSOLIDATION_INTERVAL_S:
            cycles = int(self._sleep_consolidation_accum_s // SLEEP_CONSOLIDATION_INTERVAL_S)
            cycles = max(1, min(SLEEP_MAX_CONSOLIDATION_CYCLES_PER_TICK, cycles))
            self._sleep_consolidation_accum_s -= cycles * SLEEP_CONSOLIDATION_INTERVAL_S
            # Affect time during sleep already advances once per tick
            # (_advance_affect_while_asleep). A real bout length here would
            # add that same interval again inside deep_sleep.
            self.sleep(cycles=cycles, sleep_duration_seconds=0.0)

        if self._should_wake_now() or self._must_wake_to_drink_or_eat():
            self._wake_from_sleep()

    def _seed_habit_bootstrap(self) -> None:
        """Dataset priors are host seeding, not a waking habit update."""
        with initializing():
            self._write_habit_bootstrap()

    def _write_habit_bootstrap(self) -> None:
        intent_memory = getattr(self, "intent_memory", None)
        if intent_memory is None:
            return
        for habit in self.behavior_profile.habits:
            context = list(habit.context)
            features = tuple(intent_memory.canonical_context_features(context))
            context_signature = intent_memory._compute_context_signature(context)
            trace_key = f"{habit.action}:{context_signature}"
            strength = max(intent_memory.min_strength_for_trace, float(habit.strength))
            existing = intent_memory.traces.get(trace_key)
            if existing is not None:
                existing.strength = max(float(existing.strength), strength)
                existing.recency = max(float(existing.recency), 1.0)
                existing.timestamp = time.time()
                existing.context_features = features
                existing.match_subset = True
                continue
            intent_memory.traces[trace_key] = IntentTrace(
                intent_type=habit.action,
                context_signature=context_signature,
                strength=strength,
                recency=1.0,
                timestamp=time.time(),
                context_features=features,
                match_subset=True,
            )

    def _select_unconditioned_reflex(self, context_events: list[str]) -> str | None:
        action, _reflex_id = self._select_unconditioned_reflex_detail(context_events)
        return action

    def _select_unconditioned_reflex_detail(
        self,
        context_events: list[str],
    ) -> tuple[str | None, str | None]:
        if not self.unconditioned_reflexes:
            return None, None
        context_set = set(context_events)
        selected: UnconditionedReflex | None = None
        best_priority = float("-inf")
        for reflex in self.unconditioned_reflexes:
            if self._current_action_is_exclusive() and not reflex.override_exclusive:
                continue
            if reflex.trigger_any and context_set.isdisjoint(reflex.trigger_any):
                continue
            if reflex.trigger_all and not set(reflex.trigger_all).issubset(context_set):
                continue
            if reflex.cooldown_s > 0.0:
                last_time = self._reflex_last_activation.get(reflex.reflex_id)
                if last_time is not None and (self.sim_time - last_time) < reflex.cooldown_s:
                    continue
            if self.physiology_as_policy and reflex.action in {"eat", "drink", "sleep"}:
                continue
            if reflex.priority > best_priority:
                best_priority = reflex.priority
                selected = reflex

        if selected is None:
            return None, None
        self._reflex_last_activation[selected.reflex_id] = self.sim_time
        return selected.action, selected.reflex_id

    def _interpret_action(self, action: str) -> None:
        if action == "sleep" and self._sleep_choice_becomes_bout():
            self._clear_travel_goal()
        was_sleeping = self.is_sleeping
        self.current_action = action
        if action != "sleep":
            self.is_sleeping = False
        if action != "run_wheel":
            self._release_resource("wheel")
            self._wheel_run_started_at = None
        if action != "dust_bath":
            self._release_resource("dustbath")

        if action == "eat":
            # Sample before the walk so the duration RNG matches the old
            # order. Move next: a step that lands on the bowl feeds in this
            # same tick. The rate clock starts only after that step, so
            # travel ticks do not spend the sampled meal.
            if self.action_hold and self._in_sim_step:
                self._ensure_hold_bout_duration("eat")
            travel = self._eat_travel_zone()
            if travel is not None and self.position != travel:
                self._move_towards_any([travel])
            self._begin_hold_rate_tick("eat")
            self._try_acquire_resource("food_pellets")
        elif action == "drink":
            # The waterer is the only drink. bowl_hay is just the graph hop.
            if self.action_hold and self._in_sim_step:
                self._ensure_hold_bout_duration("drink")
            if self.position != "waterer":
                self._move_towards_any(["waterer"])
            self._begin_hold_rate_tick("drink")
            if self.position == "waterer":
                self._try_acquire_resource("water")
        elif action == "run_wheel":
            if self.position == "wheel" and self.resources and self.resources.wheel_lock == self.agent_id:
                if self._wheel_run_started_at is None:
                    self._wheel_run_started_at = float(self.sim_time)
                elif (self.sim_time - self._wheel_run_started_at) >= WHEEL_RUN_MAX_CONTINUOUS_S:
                    # Prevent one agent from monopolizing the wheel forever.
                    self._release_resource("wheel")
                    self._wheel_run_started_at = None
                    self._set_position("floor")
                    self._move_towards_any(
                        ["corner", "toy", "house"],
                        force=True,
                        allow_random_neighbor=True,
                        relocate_within_targets=True,
                    )
                    self.current_action = "explore"
                    self._unstick_position()
                    return
            acquired = self._try_acquire_resource("wheel")
            if acquired:
                if self._wheel_run_started_at is None:
                    self._wheel_run_started_at = float(self.sim_time)
                self._set_position("wheel")
            else:
                # Keep an active fallback motion while wheel is busy.
                moved = self._move_towards_any(
                    ["floor", "shelf_lower", "toy", "corner"],
                    allow_random_neighbor=True,
                    relocate_within_targets=True,
                )
                if not moved:
                    self._maybe_move_position()
        elif action == "hide":
            self._set_position("house")
        elif action == "explore":
            self._maybe_move_position()
        elif action == "sleep":
            self.is_sleeping = True
            self._release_exclusive_locks()
            if not was_sleeping:
                self._move_towards_any(["house", "shelf_lower", "shelf_mid"], force=True)
        elif action == "dust_bath":
            # ACTION_HOLD=False keeps a one-shot impulse at the tray.
            # A held bout spreads DUST_BATH_CALMING_* across dt at the lock.
            # A busy lock follows the wheel: frustration, step away, drop the bout.
            if self._dustbath_lock_blocks_visit():
                if self.resources is not None:
                    self._try_acquire_resource("dustbath")
                self._abandon_busy_dustbath()
            else:
                if self.action_hold and self._in_sim_step:
                    self._ensure_hold_bout_duration("dust_bath")
                if self.position != "dustbath":
                    self._move_towards_any(["dustbath"])
                acquired = False
                if str(self.position) == "dustbath":
                    acquired = True if self.resources is None else self._try_acquire_resource("dustbath")
                if acquired:
                    self._evict_dustbath_visitors()
                    self._begin_hold_rate_tick("dust_bath")
                    self._apply_bout_calming(
                        stress=DUST_BATH_CALMING_STRESS,
                        valence=DUST_BATH_CALMING_VALENCE,
                        intensity=DUST_BATH_CALMING_INTENSITY,
                    )
                elif str(self.position) == "dustbath":
                    # Arrived, but the lock was taken on this tick.
                    self._abandon_busy_dustbath()
        elif action == "groom_self":
            # ACTION_HOLD=False keeps the historical one-shot impulse.
            # A held bout spreads stress=-0.05, valence=+0.05 across dt.
            self._begin_hold_rate_tick("groom_self")
            self._apply_bout_calming(stress=-0.05, valence=0.05, intensity=0.3)
            if self._rng.random() < 0.3:
                self._move_towards_any(
                    self._leisure_zones(["floor", "house", "dustbath"]),
                    relocate_within_targets=True,
                )
        elif action == "socialize":
            self._move_towards_any(["floor", "corner", "toy"], relocate_within_targets=True)
        elif action == "mount_display":
            self.is_sleeping = False
            mate = self._find_agent_by_id(self._current_mate_id)
            if mate is not None:
                # A partner on a tray another animal holds is not a landing
                # zone. Walk toward that zone, but the directed hop and the
                # adjacent snap both refuse a busy dustbath.
                mate_on_busy_tray = (
                    str(mate.position) == "dustbath" and self._dustbath_lock_blocks_visit()
                )
                if self.position != mate.position:
                    moved = self._move_towards_any(
                        [mate.position],
                        force=True,
                        allow_random_neighbor=True,
                    )
                    if (
                        (not moved)
                        and (not mate_on_busy_tray)
                        and (self.position in ADJACENT_ZONES.get(mate.position, set()))
                    ):
                        self._set_position(mate.position)
            else:
                self._move_towards_any(
                    ["house", "floor", "corner"],
                    relocate_within_targets=True,
                )
        elif action == "play":
            self._apply_affect_impulse(curiosity=0.1, arousal=0.1, intensity=0.3)
            self._move_towards_any(
                self._leisure_zones(["toy", "dustbath", "floor", "object"]),
                relocate_within_targets=True,
            )
        elif action == "rest":
            self.is_sleeping = False
            # ACTION_HOLD=False keeps the historical one-shot impulse.
            # A held bout spreads stress=-0.03 across dt.
            self._begin_hold_rate_tick("rest")
            self._apply_bout_calming(stress=-0.03, intensity=0.2)
            if self._rng.random() < 0.25:
                self._move_towards_any(
                    self._leisure_zones(["floor", "house", "dustbath", "shelf_lower"]),
                    relocate_within_targets=True,
                )

        self._unstick_position()

    def _should_sleep_now(self) -> bool:
        if self._must_wake_to_drink_or_eat():
            return False
        return (not self.is_sleeping) and self.wakefulness.wakefulness >= SLEEP_WAKEFULNESS_THRESHOLD

    def _should_wake_now(self) -> bool:
        wake_threshold = SLEEP_WAKEFULNESS_THRESHOLD * SLEEP_HYSTERESIS
        return self.is_sleeping and self.wakefulness.wakefulness < wake_threshold

    def get_public_state(self) -> PublicState:
        return PublicState(
            agent_id=self.agent_id,
            name=self.name,
            position=self.position,
            affect_tone=self._compute_affect_tone(),
            current_action=self.current_action,
            is_receptive=self._is_receptive(),
            sex=self.sex,
            age_category=self._age_category(),
            scent_signature=self.scent_signature,
        )

    def _compute_affect_tone(self) -> str:
        if self.is_sleeping:
            return "sleeping"
        if self.stress > 0.6:
            return "fearful"
        if self.arousal > 0.8 and self.dominance_level > 0.6:
            return "aggressive"
        if self.arousal > 0.6:
            return "excited"
        return "calm"

    def _age_category(self) -> str:
        if not self.is_mature:
            return "juvenile"
        if self.age > MATURITY_AGE_S * 4:
            return "elder"
        return "adult"

    def _is_receptive(self) -> bool:
        return (
            (not self._current_action_is_exclusive())
            and self.stress < 0.82
            and not self._physiology_blocks_mating()
        )

    def _perception_horizon(self) -> int:
        """Zone-graph steps this animal can see.

        No genome, a missing ``dr_perception_radius_factor``, or a non-finite
        value keeps the neighbour horizon of one step. ``<= 0.75`` is the
        animal's own zone. ``> 1.25`` reaches two steps. The registry default
        1.0 stays on one step.
        """
        genes = getattr(getattr(self, "genome", None), "genes", None)
        try:
            raw = genes["dr_perception_radius_factor"]
        except (TypeError, KeyError, AttributeError):
            return 1
        try:
            factor = float(raw)
        except (TypeError, ValueError):
            return 1
        if not math.isfinite(factor):
            return 1
        if factor <= PERCEPTION_RADIUS_OWN_ZONE_MAX:
            return 0
        if factor > PERCEPTION_RADIUS_TWO_STEP_ABOVE:
            return 2
        return 1

    def _perceive(self) -> None:
        self._maybe_leave_scent_mark()
        self.perceived_others = []
        self.perceived_scent_marks = []
        horizon = self._perception_horizon()
        for other, public in self._perception_candidates():
            known = self.knowledge.get(other.agent_id)
            if known is not None:
                if public.position == self.position:
                    category = "contact"
                    known.last_seen_position = public.position
                    known.last_seen_time = self.sim_time
                    known.position_confidence = 1.0
                elif within_zone_horizon(self.position, public.position, horizon):
                    category = "nearby"
                    known.last_seen_position = public.position
                    known.last_seen_time = self.sim_time
                    known.position_confidence = max(known.position_confidence, 0.85)
                else:
                    # Known animals past the horizon stay in memory only.
                    continue
                known.last_seen_affect = public.affect_tone
                self.perceived_others.append(PerceivedOther(other.agent_id, category, public, known))
            elif within_zone_horizon(self.position, public.position, horizon):
                self.perceived_others.append(
                    PerceivedOther(other.agent_id, "unknown_nearby", public, None)
                )
        self._perceive_alarm_calls()
        self._perceive_contact_calls()
        self._perceive_scent_marks()

    def _perception_candidates(self) -> list[tuple["ChinchillaAgent", object]]:
        """(animal, public state) for every animal this one may perceive, in colony order.

        Perceived are the animals inside this animal's zone horizon. A known animal
        outside the horizon stays in ``self.knowledge`` and is not a direct candidate.
        With the runner's tick snapshot, animals inside the horizon come from
        ``ZoneSnapshot.near`` with the public state recorded at the start of the tick.
        Without a snapshot, the candidates are a scan of the colony filtered by the
        same horizon.
        """
        snapshot = self._zone_snapshot
        horizon = self._perception_horizon()
        if snapshot is None:
            return [
                (other, other.get_public_state())
                for other in self.colony
                if other is not self and within_zone_horizon(self.position, other.position, horizon)
            ]
        near = snapshot.near_ids(self.position, horizon)
        return [
            (other, snapshot.public[other_id])
            for other_id, other in snapshot.by_id.items()
            if other_id in near and other is not self
        ]

    def _perceive_alarm_calls(self) -> None:
        self._alarm_heard_this_tick = False
        now = float(self.sim_time)
        for other, other_position, event_id in self._audible_alarm_calls():
            if self._alarm_heard.get(other.agent_id) == event_id:
                continue
            self._alarm_heard[other.agent_id] = event_id
            self._alarm_heard_this_tick = True
            known = self.knowledge.get(other.agent_id)
            base = ALARM_KNOWN_STRESS if known is not None else ALARM_UNKNOWN_STRESS
            scale = self._alarm_caller_gain(other.agent_id, now)
            scale *= self._alarm_social_buffer(other.agent_id)
            if self.is_sleeping:
                scale *= ALARM_SLEEP_HEARING_GAIN
            self._apply_affect_impulse(
                stress=base * scale,
                arousal=ALARM_AROUSAL * scale,
                intensity=ALARM_IMPULSE_INTENSITY,
            )
            if known is not None:
                known.last_seen_position = other_position
                known.last_seen_affect = "fearful"

    def _audible_alarm_calls(self) -> list[tuple["ChinchillaAgent", str, int]]:
        """(caller, its zone, event id) for alarm calls inside this animal's zone horizon.

        With the runner's tick snapshot: calls as they stood at the start of the tick, from zones within the
        horizon. Without one (an animal stepped on its own): a scan of the colony as it is now. A bark past the
        horizon is not this animal's event.
        """
        horizon = self._perception_horizon()
        snapshot = self._zone_snapshot
        if snapshot is not None:
            return [
                (other, snapshot.zone[str(other.agent_id)], snapshot.alarm_event[str(other.agent_id)])
                for other in snapshot.near(self.position, horizon)
                if other is not self and str(other.agent_id) in snapshot.alarm_event
            ]
        calls = []
        for other in self.colony:
            if other is self or not other._is_emitting_alarm():
                continue
            if not within_zone_horizon(self.position, other.position, horizon):
                continue
            calls.append((other, other.position, int(getattr(other, "_alarm_event_id", 0))))
        return calls

    def _animals_near(self) -> list["ChinchillaAgent"]:
        """Animals in this zone or the next one: the tick snapshot's row of A, or a scan without a snapshot."""
        snapshot = self._zone_snapshot
        if snapshot is not None:
            return snapshot.near(self.position)
        return [other for other in self.colony if is_same_or_adjacent(self.position, other.position)]

    def _is_emitting_alarm(self) -> bool:
        self._ensure_alarm_call()
        if self.is_sleeping or not self._alarm_call_open:
            return False
        return float(self.sim_time) <= float(self._alarm_event_until) + 1e-9

    def _anchor_alarm_stress(self) -> None:
        """Treat the current stress as the start of the rise window.

        A freshly built or loaded animal is not in the middle of a spike,
        even when the saved level is already high.
        """
        now = float(getattr(self, "sim_time", 0.0) or 0.0)
        self._alarm_stress_trace = [(now, float(self.stress))]

    def _sample_alarm_stress(self, now: float) -> None:
        value = float(self.stress)
        trace = self._alarm_stress_trace
        if trace and abs(trace[-1][0] - now) <= 1e-9:
            trace[-1] = (now, value)
        else:
            trace.append((now, value))
        cutoff = now - ALARM_RISE_WINDOW_S
        if len(trace) > 8:
            self._alarm_stress_trace = [item for item in trace if item[0] >= cutoff - 1e-9]

    def _alarm_stress_rise(self, now: float) -> float:
        cutoff = now - ALARM_RISE_WINDOW_S
        anchor: float | None = None
        for stamp, value in self._alarm_stress_trace:
            if stamp >= cutoff - 1e-9:
                anchor = value
                break
        if anchor is None:
            return 0.0
        return float(self.stress) - float(anchor)

    def _ensure_alarm_call(self) -> None:
        now = float(self.sim_time)
        if self.is_sleeping:
            # A sleeper does not bark. An open bout ends when sleep starts.
            self._alarm_call_open = False
            self._sample_alarm_stress(now)
            return
        if self._alarm_call_open and now <= float(self._alarm_event_until) + 1e-9:
            return
        self._alarm_call_open = False
        if now < float(self._alarm_refractory_until) - 1e-9:
            self._sample_alarm_stress(now)
            return
        rise = self._alarm_stress_rise(now)
        self._sample_alarm_stress(now)
        if rise < ALARM_RISE_MIN:
            return
        self._alarm_event_id += 1
        self._alarm_call_open = True
        self._alarm_event_until = now + ALARM_CALL_AUDIBLE_S
        self._alarm_refractory_until = now + ALARM_REFRACTORY_S
        self._alarm_emit_count += 1

    def _alarm_caller_gain(self, caller_id: str, now: float) -> float:
        """Sensitivity to this caller. Repeated bouts fade; quiet time restores it."""
        sensitivity, last = self._alarm_habituation.get(caller_id, (1.0, now))
        elapsed = max(0.0, now - float(last))
        if ALARM_HABITUATION_TAU_S > 0.0:
            retained = math.exp(-elapsed / ALARM_HABITUATION_TAU_S)
            sensitivity = 1.0 - (1.0 - float(sensitivity)) * retained
        applied = max(ALARM_HABITUATION_FLOOR, min(1.0, sensitivity))
        updated = max(ALARM_HABITUATION_FLOOR, applied * ALARM_HABITUATION_RETAIN)
        self._alarm_habituation[caller_id] = (updated, now)
        return applied

    def _alarm_social_buffer(self, caller_id: str) -> float:
        """A bonded neighbour, other than the caller, damps the acute impulse."""
        for other in self._animals_near():
            if other is self or other.agent_id == caller_id:
                continue
            known = self.knowledge.get(other.agent_id)
            if known is None:
                continue
            if float(known.affinity) >= ALARM_BUFFER_AFFINITY:
                return ALARM_BUFFER_GAIN
        return 1.0

    def _export_alarm_state(self) -> dict[str, object]:
        return {
            "refractory_until": float(self._alarm_refractory_until),
            "event_id": int(self._alarm_event_id),
            "event_until": float(self._alarm_event_until),
            "call_open": bool(self._alarm_call_open),
            "emit_count": int(self._alarm_emit_count),
            "stress_trace": [[float(t), float(v)] for t, v in self._alarm_stress_trace],
            "habituation": {
                str(key): [float(sens), float(stamp)]
                for key, (sens, stamp) in self._alarm_habituation.items()
            },
            "heard": {str(key): int(value) for key, value in self._alarm_heard.items()},
            "fear_contagion": {
                str(key): [float(sens), float(stamp)]
                for key, (sens, stamp) in self._fear_contagion.items()
            },
        }

    def _restore_alarm_state(self, payload: object) -> None:
        if not isinstance(payload, dict):
            self._anchor_alarm_stress()
            return
        self._alarm_refractory_until = _coerce_finite(payload.get("refractory_until"), 0.0)
        self._alarm_event_id = max(0, int(_coerce_finite(payload.get("event_id"), 0.0)))
        self._alarm_event_until = _coerce_finite(payload.get("event_until"), 0.0)
        self._alarm_call_open = bool(payload.get("call_open", False))
        self._alarm_emit_count = max(0, int(_coerce_finite(payload.get("emit_count"), 0.0)))
        trace: list[tuple[float, float]] = []
        raw_trace = payload.get("stress_trace")
        if isinstance(raw_trace, list):
            for item in raw_trace:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    trace.append((_coerce_finite(item[0], 0.0), _coerce_finite(item[1], 0.0)))
        self._alarm_stress_trace = trace or [(float(self.sim_time), float(self.stress))]
        habituation: dict[str, tuple[float, float]] = {}
        raw_hab = payload.get("habituation")
        if isinstance(raw_hab, dict):
            for key, item in raw_hab.items():
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    sens = min(1.0, max(ALARM_HABITUATION_FLOOR, _coerce_finite(item[0], 1.0)))
                    habituation[str(key)] = (sens, _coerce_finite(item[1], 0.0))
        self._alarm_habituation = habituation
        heard: dict[str, int] = {}
        raw_heard = payload.get("heard")
        if isinstance(raw_heard, dict):
            for key, value in raw_heard.items():
                heard[str(key)] = max(0, int(_coerce_finite(value, 0.0)))
        self._alarm_heard = heard
        contagion: dict[str, tuple[float, float]] = {}
        raw_tone = payload.get("fear_contagion")
        if isinstance(raw_tone, dict):
            for key, item in raw_tone.items():
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    sens = min(1.0, max(FEAR_CONTAGION_FLOOR, _coerce_finite(item[0], 1.0)))
                    contagion[str(key)] = (sens, _coerce_finite(item[1], 0.0))
        self._fear_contagion = contagion

    def _is_emitting_contact_call(self) -> bool:
        self._ensure_contact_call()
        if self.is_sleeping or not self._contact_call_open:
            return False
        return float(self.sim_time) <= float(self._contact_event_until) + 1e-9

    def _ensure_contact_call(self) -> None:
        now = float(self.sim_time)
        if self.is_sleeping:
            self._contact_call_open = False
            return
        if self._contact_call_open and now <= float(self._contact_event_until) + 1e-9:
            return
        self._contact_call_open = False
        if now < float(self._contact_refractory_until) - 1e-9:
            return
        if self._is_emitting_alarm():
            return
        if float(self.stress) > CONTACT_CALL_STRESS_MAX:
            return
        self._contact_event_id += 1
        self._contact_call_open = True
        self._contact_event_until = now + CONTACT_CALL_AUDIBLE_S
        self._contact_refractory_until = now + CONTACT_CALL_REFRACTORY_S
        self._contact_emit_count += 1

    def _audible_contact_calls(self) -> list[tuple["ChinchillaAgent", str, int]]:
        """(caller, its zone, event id) for contact calls inside this animal's zone horizon."""
        horizon = self._perception_horizon()
        snapshot = self._zone_snapshot
        if snapshot is not None:
            events = getattr(snapshot, "contact_call_event", {}) or {}
            zones = getattr(snapshot, "zone", {}) or {}
            return [
                (other, zones[str(other.agent_id)], events[str(other.agent_id)])
                for other in snapshot.near(self.position, horizon)
                if other is not self and str(other.agent_id) in events
            ]
        calls = []
        for other in self.colony:
            if other is self or not other._is_emitting_contact_call():
                continue
            if not within_zone_horizon(self.position, other.position, horizon):
                continue
            calls.append((other, other.position, int(getattr(other, "_contact_event_id", 0))))
        return calls

    def _perceive_contact_calls(self) -> None:
        self._contact_heard_this_tick = False
        now = float(self.sim_time)
        seen_ids = {str(item.agent_id) for item in self.perceived_others}
        for other, other_position, event_id in self._audible_contact_calls():
            sender_id = str(other.agent_id)
            if self._contact_heard.get(sender_id) == event_id:
                continue
            self._contact_heard[sender_id] = event_id
            self._contact_heard_this_tick = True
            known = self.knowledge.get(other.agent_id)
            # Direct sight this tick already refreshed knowledge; do not overwrite it.
            if known is not None and sender_id not in seen_ids:
                known.last_seen_position = other_position
                known.last_seen_time = now
            # Sight does not soothe. One bout still applies its impulse once.
            base_stress = CONTACT_CALL_KNOWN_STRESS if known is not None else CONTACT_CALL_UNKNOWN_STRESS
            base_valence = CONTACT_CALL_KNOWN_VALENCE if known is not None else CONTACT_CALL_UNKNOWN_VALENCE
            scale = 1.0
            if known is not None:
                familiarity = min(1.0, max(0.0, float(known.familiarity)))
                scale *= 0.75 + 0.25 * familiarity
            scale *= self._alarm_social_buffer(other.agent_id)
            if self.is_sleeping:
                scale *= CONTACT_CALL_SLEEP_HEARING_GAIN
            self._apply_affect_impulse(
                stress=base_stress * scale,
                valence=base_valence * scale,
                intensity=CONTACT_CALL_IMPULSE_INTENSITY,
            )

    def _scent_store(self) -> list | None:
        store = getattr(self, "_scent_marks", None)
        if isinstance(store, list):
            return store
        return None

    def _maybe_leave_scent_mark(self) -> None:
        if self.is_sleeping:
            return
        now = float(self.sim_time)
        if now < float(self._scent_refractory_until) - 1e-9:
            return
        mark = {
            "sender_id": str(self.agent_id),
            "scent_signature": str(self.scent_signature),
            "zone": str(self.position),
            "created_at": now,
            "strength": float(SCENT_INITIAL_STRENGTH),
        }
        self._last_scent_mark = mark
        store = self._scent_store()
        if store is not None:
            sender = str(self.agent_id)
            zone = str(self.position)
            store[:] = [
                item
                for item in store
                if not (
                    isinstance(item, dict)
                    and str(item.get("sender_id", "")) == sender
                    and str(item.get("zone", "")) == zone
                )
            ]
            store.append(mark)
        self._scent_refractory_until = now + SCENT_MARK_REFRACTORY_S
        self._scent_emit_count += 1

    def _colony_scent_marks(self) -> list[dict[str, object]]:
        snapshot = self._zone_snapshot
        if snapshot is not None:
            raw = getattr(snapshot, "scent_marks", None)
            marks = [dict(item) for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
        else:
            store = self._scent_store()
            if store is not None:
                marks = [dict(item) for item in store if isinstance(item, dict)]
            else:
                marks = []
                for other in self.colony:
                    own = getattr(other, "_last_scent_mark", None)
                    if isinstance(own, dict):
                        marks.append(dict(own))
        marks.sort(
            key=lambda item: (
                str(item.get("zone", "")),
                str(item.get("sender_id", "")),
                _coerce_finite(item.get("created_at"), 0.0),
            )
        )
        return marks

    def _perceive_scent_marks(self) -> None:
        self.perceived_scent_marks = []
        if self.is_sleeping:
            return
        now = float(self.sim_time)
        zone = str(self.position)
        self_id = str(self.agent_id)
        for mark in self._colony_scent_marks():
            sender_id = str(mark.get("sender_id", ""))
            if not sender_id or sender_id == self_id:
                continue
            if str(mark.get("zone", "")) != zone:
                continue
            if scent_mark_current_strength(mark, now) + 1e-12 < SCENT_MIN_STRENGTH:
                continue
            self.perceived_scent_marks.append(mark)
            created = _coerce_finite(mark.get("created_at"), 0.0)
            known = self.knowledge.get(sender_id)
            if known is None:
                other = self._find_agent_by_id(sender_id)
                public = other.get_public_state() if other is not None else None
                known = self._ensure_known(sender_id, public)
                known.last_seen_position = zone
                known.last_seen_time = created
                known.position_confidence = max(float(known.position_confidence), SCENT_POSITION_CONFIDENCE)
            elif created > float(known.last_seen_time) + 1e-12:
                known.last_seen_position = zone
                known.last_seen_time = created
                known.position_confidence = max(float(known.position_confidence), SCENT_POSITION_CONFIDENCE)

    def _export_contact_call_state(self) -> dict[str, object]:
        last = self._last_scent_mark if isinstance(self._last_scent_mark, dict) else None
        return {
            "refractory_until": float(self._contact_refractory_until),
            "event_id": int(self._contact_event_id),
            "event_until": float(self._contact_event_until),
            "call_open": bool(self._contact_call_open),
            "emit_count": int(self._contact_emit_count),
            "heard": {str(key): int(value) for key, value in self._contact_heard.items()},
            "scent_refractory_until": float(self._scent_refractory_until),
            "scent_emit_count": int(self._scent_emit_count),
            "last_scent_mark": dict(last) if last is not None else None,
        }

    def _restore_contact_call_state(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        self._contact_refractory_until = _coerce_finite(payload.get("refractory_until"), 0.0)
        self._contact_event_id = max(0, int(_coerce_finite(payload.get("event_id"), 0.0)))
        self._contact_event_until = _coerce_finite(payload.get("event_until"), 0.0)
        self._contact_call_open = bool(payload.get("call_open", False))
        self._contact_emit_count = max(0, int(_coerce_finite(payload.get("emit_count"), 0.0)))
        heard: dict[str, int] = {}
        raw_heard = payload.get("heard")
        if isinstance(raw_heard, dict):
            for key, value in raw_heard.items():
                heard[str(key)] = max(0, int(_coerce_finite(value, 0.0)))
        self._contact_heard = heard
        self._scent_refractory_until = _coerce_finite(payload.get("scent_refractory_until"), 0.0)
        self._scent_emit_count = max(0, int(_coerce_finite(payload.get("scent_emit_count"), 0.0)))
        raw_mark = payload.get("last_scent_mark")
        if isinstance(raw_mark, dict):
            sender = str(raw_mark.get("sender_id", "") or "")
            zone = str(raw_mark.get("zone", "") or "")
            created = _coerce_finite(raw_mark.get("created_at"), 0.0)
            strength = _coerce_finite(raw_mark.get("strength"), SCENT_INITIAL_STRENGTH)
            signature = str(raw_mark.get("scent_signature", "") or "")
            if sender and zone:
                self._last_scent_mark = {
                    "sender_id": sender,
                    "scent_signature": signature,
                    "zone": zone,
                    "created_at": created,
                    "strength": strength,
                }
            else:
                self._last_scent_mark = None
        else:
            self._last_scent_mark = None

    def _advance_affect_while_awake(self, host_dt: float) -> None:
        """One awake affect interval. The deferred commit must not add another."""
        pending = getattr(self, "_pending_commit_context", None)
        if not isinstance(pending, dict):
            pending = {}
            self._pending_commit_context = pending
        pending["time_elapsed"] = 0.0
        pending["step_elapsed"] = 0.0
        try:
            elapsed = max(0.0, float(host_dt))
        except (TypeError, ValueError):
            elapsed = 0.0
        if not math.isfinite(elapsed):
            elapsed = 0.0
        try:
            wake = float(self.wakefulness.wakefulness)
        except Exception:
            wake = 0.0
        try:
            self.affective_space.advance(elapsed, wakefulness=wake, asleep=False)
        except Exception:
            pass

    def _advance_affect_while_asleep(self, host_dt: float) -> None:
        """One asleep affect interval for this tick.

        Commit still steps the space with the pending decision dt. This path
        took no decision, so that pending value is the previous tick or the
        1 s default. Clear it, then advance sleep recovery once.
        """
        pending = getattr(self, "_pending_commit_context", None)
        if not isinstance(pending, dict):
            pending = {}
            self._pending_commit_context = pending
        pending["time_elapsed"] = 0.0
        pending["step_elapsed"] = 0.0
        try:
            elapsed = max(0.0, float(host_dt))
        except (TypeError, ValueError):
            elapsed = 0.0
        if not math.isfinite(elapsed):
            elapsed = 0.0
        try:
            wake = float(self.wakefulness.wakefulness)
        except Exception:
            wake = 0.0
        try:
            self.affective_space.advance(elapsed, wakefulness=wake, asleep=True)
        except Exception:
            pass

    def _social_step(self) -> None:
        if self._resolve_pending_offer():
            return
        if self.physiology_as_policy and self.current_action not in {
            "socialize",
            "play",
            "mount_display",
            "allogroom",
            "sniff_greet",
            "play_invite",
        }:
            return
        if self.pending_offer is not None or not self.perceived_others:
            return
        offer_type, target = self._choose_social_offer()
        if offer_type and target is not None:
            self.send_social_offer(offer_type, target)

    def _resolve_pending_offer(self) -> bool:
        """Deliver a queued offer once its target finishes an exclusive action.

        Returns True when an open ``pending_offer`` owned this social step
        (still waiting for the target to free up, delivered now, or dropped
        because a participant died or sender preconditions no longer hold).
        """
        pending = self.pending_offer
        if pending is None:
            return False
        if self.current_action == "dead":
            self.pending_offer = None
            return True
        target = self._find_agent_by_id(pending.target_id)
        if target is None or target.current_action == "dead":
            self.pending_offer = None
            return True
        if target._current_action_is_exclusive() or self._current_action_is_exclusive():
            return True
        if self.is_sleeping and pending.offer_type != "sleep_together":
            return True
        if not is_same_or_adjacent(self.position, target.position):
            return True
        self.pending_offer = None
        if not self._can_initiate_offer(pending.offer_type, target):
            return True
        offer = SocialOffer(
            offer_type=pending.offer_type,
            from_id=self.agent_id,
            from_public=self.get_public_state(),
            intensity=self._social_drive_intensity(),
        )
        response = target.receive_social_offer(offer)
        if response is None:
            self.pending_offer = pending
            return True
        self._handle_social_outcome(target.agent_id, pending.offer_type, response)
        return True

    def _reproductive_drive_score(self) -> float:
        drive = float(getattr(self.reproductive_system, "reproductive_drive", 0.0))
        energy_term = _clamp((self.energy - 0.3) / 0.7, 0.0, 1.0)
        calm_term = _clamp(1.0 - self.stress, 0.0, 1.0)
        social_term = _clamp(self.social_drive, 0.0, 1.0)
        return _clamp(
            (drive * 0.45) + (energy_term * 0.25) + (calm_term * 0.2) + (social_term * 0.1),
            0.0,
            1.0,
        )

    def _choose_social_offer(self) -> tuple[str | None, "ChinchillaAgent" | None]:
        unknowns = [p for p in self.perceived_others if p.category == "unknown_nearby"]
        if unknowns and self._is_offer_available("sniff_greet"):
            for item in unknowns:
                candidate = self._find_agent_by_id(item.agent_id)
                if candidate is not None and self._can_initiate_offer("sniff_greet", candidate):
                    return "sniff_greet", candidate

        contacts = [p for p in self.perceived_others if p.category == "contact" and p.known is not None]
        if contacts and self._is_offer_available("sniff_greet"):
            # Keep building weak social ties: without this, pairs can stagnate on
            # low affinity and never reach mating/social thresholds naturally.
            reacquaint_candidates = [
                p
                for p in contacts
                if p.known is not None and (p.known.familiarity < 0.35 or p.known.affinity < 0.12)
            ]
            if reacquaint_candidates:
                reacquaint_candidates.sort(
                    key=lambda item: (
                        item.known.familiarity if item.known is not None else 1.0,
                        item.known.affinity if item.known is not None else 1.0,
                    )
                )
                for item in reacquaint_candidates:
                    candidate = self._find_agent_by_id(item.agent_id)
                    if candidate is not None and self._can_initiate_offer("sniff_greet", candidate):
                        return "sniff_greet", candidate

        nearby_known = [
            p for p in self.perceived_others if p.category in {"contact", "nearby"} and p.known is not None
        ]
        if not nearby_known:
            return None, None

        if self.is_mature and self.sex == "M" and self._is_offer_available("mount_display"):
            mating_drive = self._reproductive_drive_score()
            if mating_drive >= MOUNT_DISPLAY_MIN_DRIVE_SCORE:
                affinity_gate = max(0.12, MOUNT_DISPLAY_INITIATOR_MIN_AFFINITY - (0.18 * mating_drive))
                base_scores: list[tuple[float, ChinchillaAgent]] = []
                ranked_scores: list[tuple[float, ChinchillaAgent]] = []
                compatibility_failed = False
                for perceived in nearby_known:
                    if perceived.public_state.sex != "F":
                        continue
                    if perceived.known is None:
                        continue
                    if perceived.known.relationship_type == "kin":
                        continue
                    if perceived.known.affinity < affinity_gate:
                        continue
                    candidate = self._find_agent_by_id(perceived.agent_id)
                    if candidate is None:
                        continue
                    if not self._can_initiate_offer("mount_display", candidate):
                        continue
                    heat = candidate.heat_cycle
                    if heat is None or heat.phase != "estrus":
                        continue
                    score = perceived.known.affinity + 0.32 + (0.22 * mating_drive) + (0.16 * heat.urgency())
                    if perceived.public_state.is_receptive:
                        score += 0.05
                    compatibility = self._mating_compatibility(candidate)
                    if compatibility is None:
                        compatibility_failed = True
                        ranked = score
                    else:
                        ranked = score + (COMPATIBILITY_WEIGHT * compatibility)
                    base_scores.append((score, candidate))
                    ranked_scores.append((ranked, candidate))
                if base_scores:
                    chosen = base_scores if compatibility_failed else ranked_scores
                    chosen.sort(key=lambda item: item[0], reverse=True)
                    return "mount_display", chosen[0][1]

        if not contacts:
            return None, None

        if self.social_drive > 0.5 and self._is_offer_available("allogroom"):
            candidates = [p for p in contacts if p.known and p.known.affinity > 0.12]
            if candidates:
                candidates.sort(key=lambda x: x.known.affinity if x.known else -1.0, reverse=True)
                for item in candidates:
                    candidate = self._find_agent_by_id(item.agent_id)
                    if candidate is not None and self._can_initiate_offer("allogroom", candidate):
                        return "allogroom", candidate

        if self.boredom > 0.5 and self.arousal > 0.4 and self._is_offer_available("play_invite"):
            candidates = [p for p in contacts if p.known and p.known.affinity > 0.08]
            if candidates:
                for item in candidates:
                    candidate = self._find_agent_by_id(item.agent_id)
                    if candidate is not None and self._can_initiate_offer("play_invite", candidate):
                        return "play_invite", candidate

        can_share_anything = any(
            known_id != contacts[0].agent_id and known.familiarity > 0.3
            for known_id, known in self.knowledge.items()
        )
        if self.social_drive > 0.3 and can_share_anything and self._is_offer_available("share_knowledge"):
            candidate = self._find_agent_by_id(contacts[0].agent_id)
            if candidate is not None and self._can_initiate_offer("share_knowledge", candidate):
                return "share_knowledge", candidate

        return None, None

    def send_social_offer(self, offer_type: str, target_agent: "ChinchillaAgent") -> SocialResponse | None:
        self._activate_cooldown(offer_type)
        if not self._can_initiate_offer(offer_type, target_agent):
            if offer_type == "mount_display":
                self._current_mate_id = None
            return SocialResponse(False, self.agent_id, "blocked")

        offer = SocialOffer(
            offer_type=offer_type,
            from_id=self.agent_id,
            from_public=self.get_public_state(),
            intensity=self._social_drive_intensity(),
        )
        response = target_agent.receive_social_offer(offer)
        if response is None:
            self.pending_offer = PendingOffer(offer_type, target_agent.agent_id, self.sim_time)
            return None

        self._handle_social_outcome(target_agent.agent_id, offer_type, response)
        return response

    def receive_social_offer(self, offer: SocialOffer) -> SocialResponse | None:
        if self.is_sleeping and offer.offer_type != "sleep_together":
            return SocialResponse(False, self.agent_id, "sleeping")
        if self._current_action_is_exclusive():
            return None

        known = self.knowledge.get(offer.from_id)
        if known is None:
            if self.stress > 0.4:
                return SocialResponse(False, self.agent_id, "unknown_stranger_fearful")
            if offer.offer_type == "sniff_greet":
                self._initiate_meeting(offer.from_id, offer.from_public)
                self._apply_social_effects("sniff_greet", offer.from_id, initiator=False)
                self._record_interaction(offer.from_id, "sniff_greet", "other", "accepted", 0.05)
                return SocialResponse(True, self.agent_id, "greeting_unknown")
            return SocialResponse(False, self.agent_id, "unknown_stranger")

        if offer.offer_type in JUVENILE_BLOCKED_OFFERS and not self.is_mature:
            return SocialResponse(False, self.agent_id, "juvenile_restricted")

        if offer.offer_type == "allogroom":
            if known.affinity < -0.2:
                return SocialResponse(False, self.agent_id, "low_affinity")
            if self.stress > 0.7:
                return SocialResponse(False, self.agent_id, "too_stressed")

        elif offer.offer_type == "mount_display":
            if known.relationship_type == "kin":
                return SocialResponse(False, self.agent_id, "kin")
            if self.sex != "F":
                return SocialResponse(False, self.agent_id, "wrong_sex")
            if not self.is_mature:
                return SocialResponse(False, self.agent_id, "immature")
            estrus_urgency = 0.0
            estrus_gate = MOUNT_DISPLAY_ESTRUS_MIN_VALUE
            if self.heat_cycle is not None:
                estrus_urgency = _clamp(self.heat_cycle.urgency(), 0.0, 1.0)
                estrus_gate = max(0.25, MOUNT_DISPLAY_ESTRUS_MIN_VALUE - (0.2 * estrus_urgency))
            if (
                self.heat_cycle is None
                or self.heat_cycle.phase != "estrus"
                or self.heat_cycle.value < estrus_gate
            ):
                return SocialResponse(False, self.agent_id, "not_in_heat")
            affinity_gate = max(0.10, MOUNT_DISPLAY_ACCEPT_MIN_AFFINITY - (0.12 * estrus_urgency))
            if known.affinity < affinity_gate:
                return SocialResponse(False, self.agent_id, "insufficient_affinity")
            if self.stress >= 0.82:
                return SocialResponse(False, self.agent_id, "stress_too_high")
            if self.energy <= 0.30:
                return SocialResponse(False, self.agent_id, "low_energy")
            if self.is_pregnant:
                return SocialResponse(False, self.agent_id, "pregnant")
            if self._physiology_blocks_mating():
                return SocialResponse(False, self.agent_id, "need_stress")
            self._start_pregnancy(offer.from_id)

        elif offer.offer_type == "chase":
            if known.dominance_felt < -0.3:
                self.current_action = "flee"

        self._apply_social_effects(offer.offer_type, offer.from_id, initiator=False)
        self._record_interaction(offer.from_id, offer.offer_type, "other", "accepted", 0.03)

        self._begin_exclusive_offer(offer.offer_type)

        return SocialResponse(True, self.agent_id, "accepted")

    def _can_initiate_offer(self, offer_type: str, target_agent: "ChinchillaAgent") -> bool:
        if offer_type in JUVENILE_BLOCKED_OFFERS and not self.is_mature:
            return False
        if offer_type != "mount_display":
            return True
        if not self.is_mature or self.sex != "M":
            return False
        if target_agent.sex != "F" or (not target_agent.is_mature) or target_agent.is_pregnant:
            return False
        known = self.knowledge.get(target_agent.agent_id)
        mating_drive = self._reproductive_drive_score()
        affinity_gate = max(0.12, MOUNT_DISPLAY_INITIATOR_MIN_AFFINITY - (0.18 * mating_drive))
        if (
            known is None
            or known.relationship_type == "kin"
            or known.affinity < affinity_gate
        ):
            return False
        if mating_drive < MOUNT_DISPLAY_MIN_DRIVE_SCORE:
            return False
        if self.energy <= max(0.25, 0.45 - (0.2 * mating_drive)):
            return False
        if self.stress >= min(0.92, 0.78 + (0.12 * mating_drive)):
            return False
        if not target_agent._is_receptive():
            return False
        if self._physiology_blocks_mating():
            return False
        return True

    def _social_drive_intensity(self) -> float:
        return _clamp(0.5 * self.social_drive + 0.3 * (1.0 - self.stress), 0.0, 1.0)

    def _handle_social_outcome(self, target_id: str, offer_type: str, response: SocialResponse) -> None:
        if response.accepted:
            self._last_social_was_positive = True
            if offer_type == "mount_display":
                self._current_mate_id = str(target_id)
            self._apply_social_effects(offer_type, target_id, initiator=True)
            self._record_interaction(target_id, offer_type, "self", "accepted", 0.05)
            target = self._find_agent_by_id(target_id)
            if target is not None:
                self._exchange_knowledge(target)
                target._exchange_knowledge(self)
        else:
            self._last_social_was_positive = False
            if offer_type == "mount_display":
                self._current_mate_id = None
            if response.reason == "blocked":
                return
            self._apply_social_effects("reject", target_id, initiator=True)
            self._record_interaction(target_id, offer_type, "self", "rejected", -0.05)

    def _apply_social_effects(self, offer_type: str, other_id: str, *, initiator: bool) -> None:
        other = self._find_agent_by_id(other_id)
        known = self._ensure_known(other_id, other.get_public_state() if other else None)

        if offer_type == "sniff_greet":
            known.familiarity = _clamp(known.familiarity + 0.2, 0.0, 1.0)
            known.affinity = _clamp(known.affinity + 0.07, -1.0, 1.0)
            if known.relationship_type != "kin":
                known.relationship_type = "acquaintance"

        elif offer_type == "allogroom":
            known.affinity = _clamp(known.affinity + (0.05 if initiator else 0.08), -1.0, 1.0)
            known.familiarity = _clamp(known.familiarity + 0.06, 0.0, 1.0)
            self._apply_affect_impulse(stress=-0.1 if initiator else -0.15, intensity=0.7)

        elif offer_type == "play_invite":
            known.affinity = _clamp(known.affinity + 0.03, -1.0, 1.0)
            known.familiarity = _clamp(known.familiarity + 0.03, 0.0, 1.0)
            self._apply_affect_impulse(curiosity=0.2, arousal=0.1, intensity=0.6)

        elif offer_type == "chase":
            if initiator:
                known.dominance_felt = _clamp(known.dominance_felt + 0.1, -1.0, 1.0)
                self.energy = _clamp(self.energy - 0.05, 0.0, 1.0)
            else:
                self._apply_affect_impulse(stress=0.2, intensity=0.8)
                known.dominance_felt = _clamp(known.dominance_felt - 0.1, -1.0, 1.0)

        elif offer_type == "mount_display":
            known.is_mate = True
            if known.relationship_type != "kin":
                known.relationship_type = "mate"
            known.affinity = _clamp(known.affinity + (0.11 if initiator else 0.14), -1.0, 1.0)
            known.familiarity = _clamp(known.familiarity + 0.08, 0.0, 1.0)
            self._apply_affect_impulse(valence=0.08, arousal=0.06, attachment=0.1, intensity=0.6)

        elif offer_type == "share_knowledge" and other is not None:
            self._exchange_knowledge(other)

        elif offer_type == "reject":
            self._apply_frustration("social_reject")
            known.affinity = _clamp(known.affinity - 0.02, -1.0, 1.0)

        known._recompute_relationship()

        self._begin_exclusive_offer(offer_type)

    def _exchange_knowledge(self, other_agent: "ChinchillaAgent") -> None:
        for known_id, known in list(self.knowledge.items()):
            if known_id == other_agent.agent_id or known.familiarity <= 0.3:
                continue
            hearsay = HearsayItem(
                subject_id=known_id,
                source_id=self.agent_id,
                content=self._summarize_knowledge(known),
                time_heard=self.sim_time,
                confidence=_clamp(known.familiarity * 0.6, 0.05, 0.95),
                hops=1,
            )
            other_agent._receive_hearsay(hearsay)

    def _receive_hearsay(self, hearsay: HearsayItem) -> None:
        confidence = hearsay.confidence
        source = self.knowledge.get(hearsay.source_id)
        if source is not None and source.trust < 0.4:
            confidence *= 0.5
        if hearsay.hops > 1:
            confidence *= 0.3

        known = self.knowledge.get(hearsay.subject_id)
        if known is None:
            known = KnownAgent(
                agent_id=hearsay.subject_id,
                name=f"unknown-{hearsay.subject_id[:6]}",
                sex="U",
                last_seen_position="unknown",
                last_seen_time=self.sim_time,
                position_confidence=0.2,
                familiarity=0.12,
                memory_confidence=min(0.59, confidence),
                relationship_type="acquaintance",
            )
            self.knowledge[hearsay.subject_id] = known
        elif confidence > known.memory_confidence:
            known.memory_confidence = confidence

        known.add_hearsay(
            HearsayItem(
                subject_id=hearsay.subject_id,
                source_id=hearsay.source_id,
                content=hearsay.content,
                time_heard=self.sim_time,
                confidence=_clamp(confidence, 0.0, 1.0),
                hops=hearsay.hops + 1,
            )
        )

    def _summarize_knowledge(self, known: KnownAgent) -> str:
        return f"seen_at_{known.last_seen_position}|affect_{known.last_seen_affect}"

    def _record_interaction(
        self,
        target_id: str,
        interaction_type: str,
        initiated_by: str,
        outcome: str,
        affect_delta: float,
    ) -> None:
        known = self.knowledge.get(target_id)
        if known is None:
            target = self._find_agent_by_id(target_id)
            known = self._ensure_known(target_id, target.get_public_state() if target else None)
        known.record_episode(
            InteractionEpisode(
                time=self.sim_time,
                interaction_type=interaction_type,
                initiated_by=initiated_by,
                outcome=outcome,
                affect_delta=affect_delta,
                context=self.current_action,
            )
        )

    def _ensure_known(self, other_id: str, public: PublicState | None) -> KnownAgent:
        known = self.knowledge.get(other_id)
        if known is not None:
            return known
        if public is None:
            known = KnownAgent(
                agent_id=other_id,
                name=f"unknown-{other_id[:6]}",
                sex="U",
                last_seen_position="unknown",
                last_seen_time=self.sim_time,
                position_confidence=0.2,
                memory_confidence=0.5,
            )
        else:
            known = KnownAgent(
                agent_id=other_id,
                name=public.name,
                sex=public.sex,
                last_seen_position=public.position,
                last_seen_time=self.sim_time,
                position_confidence=1.0,
                memory_confidence=1.0,
            )
        self.knowledge[other_id] = known
        return known

    def _initiate_meeting(self, other_id: str, public: PublicState) -> None:
        known = self._ensure_known(other_id, public)
        known.familiarity = _clamp(max(known.familiarity, 0.2), 0.0, 1.0)
        known.affinity = _clamp(max(known.affinity, 0.14), -1.0, 1.0)
        known.last_seen_position = public.position
        known.last_seen_time = self.sim_time
        known.position_confidence = 1.0
        if known.relationship_type != "kin":
            known.relationship_type = "acquaintance"

    def _perceived_contact(self) -> str | None:
        """Who is in contact now, by what this animal perceives."""
        contact = next((other for other in self.perceived_others if other.category == "contact"), None)
        return None if contact is None else str(contact.agent_id)

    def _is_offer_available(self, offer_type: str) -> bool:
        return self.sim_time >= self._offer_cooldowns.get(offer_type, -1.0)

    def _activate_cooldown(self, offer_type: str) -> None:
        cooldown = OFFER_COOLDOWNS.get(offer_type)
        if cooldown is not None:
            self._offer_cooldowns[offer_type] = self.sim_time + cooldown

    def _check_offer_timeout(self) -> None:
        if self.pending_offer is None:
            return
        if self.sim_time - self.pending_offer.started_at < OFFER_TIMEOUT_S:
            return
        self._apply_frustration("offer_timeout")
        self._record_interaction(
            self.pending_offer.target_id,
            self.pending_offer.offer_type,
            "self",
            "timeout",
            -0.1,
        )
        self.pending_offer = None

    def _current_action_is_exclusive(self) -> bool:
        return self._exclusive_action_timer > 0.0

    def _tick_exclusive_action(self, dt: float) -> None:
        if self._exclusive_action_timer <= 0.0:
            return
        self._exclusive_action_timer -= dt
        if self._exclusive_action_timer <= 0.0:
            self._exclusive_action_timer = 0.0
            if not self.action_hold:
                self.current_action = "idle"

    def _resource_metabolism_step(self, dt: float) -> None:
        if self.resources is None:
            return
        try:
            elapsed = float(dt)
        except (TypeError, ValueError):
            return
        if not math.isfinite(elapsed) or elapsed <= 0.0:
            return
        # Keep the fractional second. Resetting the accumulator to 0 made
        # hunger and thirst advance once per tick instead of once per second.
        self._metabolism_tick += elapsed
        # 0.1 * 10 is just under 1 in binary floats. Without the slack a
        # 10 s run of 0.1 s steps grows one second less hunger than one
        # 2.5 s step repeated.
        while self._metabolism_tick >= 1.0 - 1e-9:
            self._metabolism_tick -= 1.0
            if self._metabolism_tick < 0.0:
                self._metabolism_tick = 0.0
            self._apply_metabolism_second()

    def _apply_metabolism_second(self) -> None:
        if self.resources is None:
            return
        self.hunger = _clamp(self.hunger + HUNGER_ACCUMULATION_PER_S, 0.0, 1.0)
        self.thirst = _clamp(self.thirst + THIRST_ACCUMULATION_PER_S, 0.0, 1.0)
        if self.hunger >= HUNGER_CRITICAL_THRESHOLD:
            self._apply_affect_impulse(stress=0.015, valence=-0.015, intensity=0.35)
        if self.thirst >= THIRST_CRITICAL_THRESHOLD:
            self._apply_affect_impulse(stress=0.018, valence=-0.02, intensity=0.4)
        # Penalty band, including sleep and an empty waterer. Sleep recovery
        # still runs on the same tick; this impulse does not cancel it.
        self._apply_penalty_band_stress()

        if self.is_sleeping or self.current_action == "sleep":
            return

        # Bowls lose food and water only in _try_acquire_resource, when the
        # animal eats at that bowl or drinks at the waterer. An empty bowl
        # costs energy and affect only when this animal is already critically
        # hungry or thirsty. The need band still motivates eating and drinking
        # and still pays the ordinary unmet-need cost. Being awake does not
        # sip the stock.
        pellets = max(0.0, float(self.resources.food_pellets))
        hay = max(0.0, float(self.resources.hay))
        hunger = _clamp(self.hunger, 0.0, 1.0)
        thirst = _clamp(self.thirst, 0.0, 1.0)
        if (
            hunger >= HUNGER_CRITICAL_THRESHOLD
            and pellets <= FOOD_BITE_STOCK_FLOOR
            and hay <= FOOD_BITE_STOCK_FLOOR
        ):
            self._apply_affect_impulse(stress=0.02, valence=-0.02, intensity=0.5)
            # Apply direct energy penalty when food is unavailable so that
            # resource scarcity affects physiology (can lead to death).
            try:
                penalty = RESOURCE_MISSING_ENERGY_PENALTY_PER_S * float(RESOURCE_CONSUMPTION_MULTIPLIER)
                self.energy = max(0.0, float(self.energy) - float(penalty))
            except Exception:
                pass

        if thirst >= THIRST_CRITICAL_THRESHOLD and float(self.resources.water) <= WATER_SIP_STOCK_FLOOR:
            self._apply_affect_impulse(stress=0.02, intensity=0.4)
            try:
                penalty = WATER_MISSING_ENERGY_PENALTY_PER_S * float(RESOURCE_CONSUMPTION_MULTIPLIER)
                self.energy = max(0.0, float(self.energy) - float(penalty))
            except Exception:
                pass

    def _age_step(self, dt: float) -> None:
        self.age += dt
        if not self.is_mature and self.age >= MATURITY_AGE_S:
            self.is_mature = True
            if self.sex == "F" and self.heat_cycle is None:
                self.heat_cycle = self._make_initial_heat_cycle()

        if self.sex == "F" and self.heat_cycle is not None and not self.is_pregnant:
            self.heat_cycle.update(dt)

        if self.is_pregnant:
            self.gestation_timer -= dt
            self.energy = _clamp(self.energy - 0.0005 * dt, 0.0, 1.0)
            self._apply_affect_impulse(stress=0.0008 * dt, intensity=0.2)
            if self.gestation_timer <= 0.0:
                self._give_birth()

        factors = confidence_factors(dt)
        for known in self.knowledge.values():
            known.decay(self.sim_time, *factors)

        self._apply_reproduction()
        self._apply_mortality(dt)

    def _apply_reproduction(self) -> None:
        """Advance reproductive drive. A failed update is logged and leaves drive as it was."""
        reproductive = getattr(self, "reproductive_system", None)
        update = getattr(reproductive, "update", None)
        if reproductive is None or not callable(update):
            logger.warning(
                "reproductive update skipped for agent %s: reproductive system is missing",
                getattr(self, "agent_id", ""),
            )
            return
        try:
            energy = _coerce_finite(self.energy)
            valence = _coerce_finite(self.valence)
            neuromod = getattr(self, "neuromodulators", None)
            cortisol = _coerce_finite(getattr(neuromod, "cortisol", 0.0))
            lived_steps = int(getattr(self, "lived_steps", 0) or 0)
            resource_share = _coerce_finite(self._physiological_resource_share())
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "reproductive update inputs unreadable for agent %s: %s",
                getattr(self, "agent_id", ""),
                exc,
            )
            return
        try:
            update(
                energy=energy,
                valence=valence,
                cortisol=cortisol,
                lived_steps=lived_steps,
                resource_share=resource_share,
            )
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "reproductive update failed for agent %s: %s",
                getattr(self, "agent_id", ""),
                exc,
                exc_info=True,
            )

    def _apply_mortality(self, dt: float) -> None:
        """Advance mortality. A failed update is logged and does not cancel death."""
        mortality = getattr(self, "mortality_system", None)
        update = getattr(mortality, "update", None)
        if mortality is None or not callable(update):
            logger.warning(
                "mortality update skipped for agent %s: mortality system is missing",
                getattr(self, "agent_id", ""),
            )
            return
        try:
            energy = _coerce_finite(self.energy)
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "mortality energy unreadable for agent %s: %s",
                getattr(self, "agent_id", ""),
                exc,
            )
            energy = _coerce_finite(getattr(self, "_energy_override", 1.0), 1.0)
        try:
            wake_obj = getattr(self, "wakefulness", None)
            wakefulness = _coerce_finite(getattr(wake_obj, "wakefulness", 0.0))
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "mortality wakefulness unreadable for agent %s: %s",
                getattr(self, "agent_id", ""),
                exc,
            )
            wakefulness = 0.0
        try:
            lived_steps = int(getattr(self, "lived_steps", 0) or 0)
        except (TypeError, ValueError):
            lived_steps = 0
        try:
            neuromod = getattr(self, "neuromodulators", None)
            cortisol = _coerce_finite(getattr(neuromod, "cortisol", 0.0))
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "mortality cortisol unreadable for agent %s: %s",
                getattr(self, "agent_id", ""),
                exc,
            )
            cortisol = 0.0
        age_s = _coerce_finite(getattr(self, "age", 0.0))
        dt_s = _coerce_finite(dt)
        if dt_s < 0.0:
            dt_s = 0.0
        is_dead = False
        try:
            is_dead = bool(
                update(
                    energy=energy,
                    wakefulness=wakefulness,
                    lived_steps=lived_steps,
                    cortisol_mean=cortisol,
                    biological_age_s=age_s,
                    dt_s=dt_s,
                )
            )
        except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
            logger.warning(
                "mortality update failed for agent %s; death check continues: %s",
                getattr(self, "agent_id", ""),
                exc,
                exc_info=True,
            )
            fallback = getattr(mortality, "apply_if_already_lethal", None)
            if callable(fallback):
                try:
                    is_dead = bool(
                        fallback(
                            energy=energy,
                            wakefulness=wakefulness,
                            lived_steps=lived_steps,
                            biological_age_s=age_s,
                        )
                    )
                except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as follow_exc:
                    logger.warning(
                        "mortality lethal fallback failed for agent %s: %s",
                        getattr(self, "agent_id", ""),
                        follow_exc,
                        exc_info=True,
                    )
        if not is_dead:
            is_dead_fn = getattr(mortality, "is_dead", None)
            if callable(is_dead_fn):
                try:
                    is_dead = bool(is_dead_fn())
                except (TypeError, ValueError, AttributeError, RuntimeError):
                    is_dead = False
        if is_dead:
            self.current_action = "dead"
            self.is_sleeping = True
            self._clear_travel_goal()
            self._release_exclusive_locks()
            self.pending_offer = None

    def _capture_conception_genome(self, male_id: str) -> None:
        """Keep the father's genome from the moment of conception."""
        father_id = str(male_id or "").strip() or None
        father = self._find_agent_by_id(father_id)
        self._conception_father_id = father_id
        self._conception_father_name = str(getattr(father, "name", "") or "") if father is not None else ""
        try:
            raw_generation = getattr(father, "generation", 0) if father is not None else 0
            self._conception_father_generation = int(raw_generation or 0)
        except (TypeError, ValueError):
            self._conception_father_generation = 0
        genome = getattr(father, "genome", None) if father is not None else None
        self._conception_father_genome = _copy_genome(genome)

    def _clear_conception_record(self) -> None:
        self._conception_father_genome = None
        self._conception_father_id = None
        self._conception_father_name = ""
        self._conception_father_generation = 0

    def _start_pregnancy(self, male_id: str) -> None:
        if not bool(getattr(self, "allow_births", True)):
            return
        self.is_pregnant = True
        self.gestation_timer = GESTATION_S
        self._current_mate_id = male_id
        self._capture_conception_genome(male_id)
        known = self.knowledge.get(male_id)
        if known is not None:
            known.is_mate = True
            if known.relationship_type != "kin":
                known.relationship_type = "mate"
        if self.heat_cycle is not None:
            self.heat_cycle.apply_mating()

    def _give_birth(self) -> None:
        if not bool(getattr(self, "allow_births", True)):
            self.is_pregnant = False
            self.gestation_timer = 0.0
            self._current_mate_id = None
            self._clear_conception_record()
            return
        father_id = str(self._current_mate_id or "").strip() or None
        father = self._find_agent_by_id(father_id) if father_id else None
        for _ in range(choose_litter_size(self._rng)):
            offspring = self._create_offspring(father, father_id_hint=father_id)
            self.pending_offspring_list.append(offspring)
            self.own_offspring.append(offspring.agent_id)
            if father is not None and offspring.agent_id not in getattr(father, "own_offspring", []):
                father.own_offspring.append(offspring.agent_id)
        self.is_pregnant = False
        self.gestation_timer = 0.0
        self._current_mate_id = None
        self._clear_conception_record()
        self._apply_affect_impulse(valence=0.5, attachment=0.8, intensity=0.7)
        try:
            self.reproductive_system.register_reproduction(self.lived_steps)
        except Exception:
            pass
        if father is not None:
            try:
                father.reproductive_system.register_reproduction(father.lived_steps)
            except Exception:
                pass

    def _create_offspring(
        self,
        father: "ChinchillaAgent" | None,
        *,
        father_id_hint: str | None = None,
    ) -> "ChinchillaAgent":
        father_id = father.agent_id if father is not None else (str(father_id_hint or "").strip() or None)
        # Child generation should be max(parent1.generation, parent2.generation) + 1
        try:
            mother_gen = int(getattr(self, "generation", 0) or 0)
        except Exception:
            mother_gen = 0
        if father is not None:
            raw_father_gen = getattr(father, "generation", 0)
        else:
            raw_father_gen = getattr(self, "_conception_father_generation", 0)
        try:
            father_gen = int(raw_father_gen or 0)
        except (TypeError, ValueError):
            father_gen = 0
        child_generation = max(mother_gen, father_gen) + 1

        sex = self._rng.choice(["M", "F"])
        child_id: str | None = None
        child_seed: int | None = None
        child_rng: random.Random | None = None
        if getattr(self, "_offspring_rng_is_deterministic", False):
            # The kit gets its own core, affect, bout, and motor streams.
            # Sharing ``self._rng`` aliased those draws with the mother.
            child_seed = self._rng.getrandbits(63)
            child_id = str(uuid.UUID(int=self._rng.getrandbits(128), version=4))
        else:
            child_rng = self._rng
        offspring = ChinchillaAgent(
            sex=sex,
            age=0.0,
            generation=child_generation,
            parents=(self.agent_id, father_id),
            colony=self.colony,
            resources=self.resources,
            is_mature=False,
            agent_id=child_id,
            rng=child_rng,
            rng_seed=child_seed,
            physiology_as_policy=bool(self.physiology_as_policy),
        )
        offspring._inherit_nowa_from(self, father)

        offspring.knowledge[self.agent_id] = KnownAgent(
            agent_id=self.agent_id,
            name=self.name,
            sex=self.sex,
            last_seen_position=self.position,
            last_seen_time=offspring.sim_time,
            affinity=0.9,
            dominance_felt=-0.8,
            relationship_type="kin",
            familiarity=0.9,
            memory_confidence=1.0,
            position_confidence=1.0,
        )
        if father is not None:
            offspring.knowledge[father.agent_id] = KnownAgent(
                agent_id=father.agent_id,
                name=father.name,
                sex=father.sex,
                last_seen_position=father.position,
                last_seen_time=offspring.sim_time,
                affinity=0.7,
                dominance_felt=-0.6,
                relationship_type="kin",
                familiarity=0.7,
                memory_confidence=1.0,
                position_confidence=1.0,
            )

        self.knowledge[offspring.agent_id] = KnownAgent(
            agent_id=offspring.agent_id,
            name=offspring.name,
            sex=offspring.sex,
            last_seen_position=self.position,
            last_seen_time=self.sim_time,
            affinity=0.9,
            relationship_type="kin",
            familiarity=0.9,
        )
        if father is not None:
            father.knowledge[offspring.agent_id] = KnownAgent(
                agent_id=offspring.agent_id,
                name=offspring.name,
                sex=offspring.sex,
                last_seen_position=father.position,
                last_seen_time=father.sim_time,
                affinity=0.8,
                relationship_type="kin",
                familiarity=0.8,
            )
        self._link_birth_kinship(offspring, father)
        return offspring

    def _make_initial_heat_cycle(self) -> HeatCycle:
        """Seed a mature female cycle from this agent's RNG; ``HeatCycle()`` stays at 0."""
        cycle = HeatCycle()
        cycle._elapsed = float(self._rng.uniform(0.0, cycle.cycle_length_s))
        cycle.update(0.0)
        return cycle

    def _agent_is_living(self, agent: "ChinchillaAgent") -> bool:
        mortality = getattr(agent, "mortality_system", None)
        is_dead = getattr(mortality, "is_dead", None)
        if callable(is_dead) and is_dead():
            return False
        if getattr(agent, "is_alive", True) is False:
            return False
        return True

    def _parent_id_tuple(self, parents: object) -> tuple[str, ...]:
        ids: list[str] = []
        if not isinstance(parents, (tuple, list)):
            return ()
        for raw in parents:
            value = str(raw or "").strip()
            if value:
                ids.append(value)
        return tuple(ids)

    def _share_a_parent(
        self,
        left: tuple[str | None, str | None] | tuple[str, ...],
        right: tuple[str | None, str | None] | tuple[str, ...],
    ) -> bool:
        left_ids = self._parent_id_tuple(left)
        right_ids = self._parent_id_tuple(right)
        for parent_id in left_ids:
            if parent_id in right_ids:
                return True
        return False

    def _mark_kin_pair(self, left: "ChinchillaAgent", right: "ChinchillaAgent") -> None:
        if left.agent_id == right.agent_id:
            return
        known_lr = left._ensure_known(right.agent_id, right.get_public_state())
        known_lr.relationship_type = "kin"
        known_lr.familiarity = max(known_lr.familiarity, 0.45)
        known_lr.affinity = max(known_lr.affinity, 0.20)
        known_rl = right._ensure_known(left.agent_id, left.get_public_state())
        known_rl.relationship_type = "kin"
        known_rl.familiarity = max(known_rl.familiarity, 0.45)
        known_rl.affinity = max(known_rl.affinity, 0.20)

    def _link_birth_kinship(
        self,
        offspring: "ChinchillaAgent",
        father: "ChinchillaAgent" | None,
    ) -> None:
        """Mark living siblings and grandparents as kin, in colony then litter order."""
        seen_ids: list[str] = [offspring.agent_id]
        candidates: list[ChinchillaAgent] = []
        for agent in self.colony:
            candidates.append(agent)
        for agent in self.pending_offspring_list:
            candidates.append(agent)
        for other in candidates:
            other_id = str(getattr(other, "agent_id", "") or "")
            if not other_id or other_id in seen_ids:
                continue
            seen_ids.append(other_id)
            if not self._agent_is_living(other):
                continue
            if self._share_a_parent(offspring.parents, getattr(other, "parents", (None, None))):
                self._mark_kin_pair(offspring, other)

        grandparent_ids: list[str] = []
        for parent_id in self._parent_id_tuple(self.parents):
            if parent_id not in grandparent_ids:
                grandparent_ids.append(parent_id)
        if father is not None:
            for parent_id in self._parent_id_tuple(getattr(father, "parents", (None, None))):
                if parent_id not in grandparent_ids:
                    grandparent_ids.append(parent_id)
        for grandparent_id in grandparent_ids:
            grandparent = self._find_agent_by_id(grandparent_id)
            if grandparent is None or not self._agent_is_living(grandparent):
                continue
            self._mark_kin_pair(offspring, grandparent)

    def _inherit_nowa_from(
        self,
        mother: "ChinchillaAgent",
        father: "ChinchillaAgent | None",
    ) -> None:
        """Mendelian genome plus the kit's own starting physiology.

        Each gene is copied whole from one parent (uniform crossover), then
        mutated. Momentary neuromodulator levels, affective decay, and the
        parents' current social drive are not copied: decay and drive
        baselines are written from the recombined genome, and levels stay at
        the constructor baselines. Energy is the rested neonatal start, not
        the mean of the parents' current balance.
        """
        paternal_genome = _father_genome_for_birth(mother, father)
        if mother.genome is not None and paternal_genome is not None:
            try:
                recombined, _ = mother.genome.crossover(
                    paternal_genome,
                    mode="uniform",
                    rng=self._rng,
                )
                pre_genes = dict(getattr(recombined, "genes", {}) or {})
                child_genome = recombined.mutate(rate=0.05, rng=self._rng)
                self.genome = child_genome
                self.mortality_system.max_lifespan_age_s = _colony_max_lifespan_age_s(self.genome)
                mother_id = str(getattr(mother, "agent_id", "") or "")
                father_id = str(
                    getattr(father, "agent_id", "")
                    or getattr(mother, "_conception_father_id", "")
                    or ""
                )
                mother_name = str(getattr(mother, "name", "") or mother_id)
                father_name = str(
                    getattr(father, "name", "")
                    or getattr(mother, "_conception_father_name", "")
                    or father_id
                )
                eps = 1e-9
                midpoint_abs_shift_sum = 0.0
                mother_weight_sum = 0.0
                father_weight_sum = 0.0
                reconstructed_genes = 0
                per_gene_shift: list[tuple[str, float]] = []
                mother_genes = getattr(mother.genome, "genes", {}) or {}
                father_genes = getattr(paternal_genome, "genes", {}) or {}
                for key, child_val in (getattr(child_genome, "genes", {}) or {}).items():
                    m_val = float(mother_genes.get(key, child_val))
                    f_val = float(father_genes.get(key, child_val))
                    c_val = float(child_val)
                    allele = float(pre_genes.get(key, c_val))
                    midpoint = (m_val + f_val) / 2.0
                    shift = c_val - midpoint
                    midpoint_abs_shift_sum += abs(shift)
                    per_gene_shift.append((str(key), shift))
                    span = f_val - m_val
                    if abs(span) <= eps:
                        continue
                    mother_weight = max(0.0, min(1.0, (f_val - allele) / span))
                    father_weight = 1.0 - mother_weight
                    mother_weight_sum += mother_weight
                    father_weight_sum += father_weight
                    reconstructed_genes += 1
                top_shifted = sorted(per_gene_shift, key=lambda item: abs(float(item[1])), reverse=True)[:8]
                mother_distance = float(child_genome.distance(mother.genome))
                father_distance = float(child_genome.distance(paternal_genome))
                self.genome_inheritance_meta = {
                    "mode": "recombined",
                    "mother_id": mother_id,
                    "father_id": father_id,
                    "mother_name": mother_name,
                    "father_name": father_name,
                    "lineage_id": str(getattr(child_genome, "lineage_id", "") or ""),
                    "crossover_mode": "uniform",
                    "mutation_rate": 0.05,
                    "gene_count": int(len((getattr(child_genome, "genes", {}) or {}))),
                    "reconstructed_genes": int(reconstructed_genes),
                    "mother_contrib_mean": (
                        float(mother_weight_sum / reconstructed_genes) if reconstructed_genes > 0 else 0.5
                    ),
                    "father_contrib_mean": (
                        float(father_weight_sum / reconstructed_genes) if reconstructed_genes > 0 else 0.5
                    ),
                    "mean_abs_midpoint_shift": (
                        float(midpoint_abs_shift_sum / max(1, len(per_gene_shift)))
                    ),
                    "distance_to_mother": mother_distance,
                    "distance_to_father": father_distance,
                    "top_shifted_genes": [
                        {"gene": key, "midpoint_shift": float(shift)}
                        for key, shift in top_shifted
                    ],
                }

                params = child_genome.to_agent_params()
                from agent_factory import AgentConfig as LocalAgentConfig
                from agent_factory import AgentFactory as LocalAgentFactory

                with initializing():
                    # Constructor already built a default runtime because the
                    # kit is born before recombination. Drop it so genome
                    # thresholds initialize a fresh body, as before.
                    drop_runtime = getattr(self, "_drop_autonomous_runtime", None)
                    if callable(drop_runtime):
                        drop_runtime()
                    LocalAgentFactory(
                        LocalAgentConfig(actions=list(self.base_abilities))
                    )._apply_genome_to_agent(
                        self, params
                    )
            except (TypeError, ValueError, AttributeError, ArithmeticError, RuntimeError) as exc:
                logger.warning(
                    "genome recombination failed for offspring of %s: %s",
                    getattr(mother, "agent_id", ""),
                    exc,
                    exc_info=True,
                )
        else:
            logger.warning(
                "offspring of %s born without a recombined genome "
                "(mother_genome=%s, father_genome=%s, father_id=%s)",
                getattr(mother, "agent_id", ""),
                getattr(mother, "genome", None) is not None,
                paternal_genome is not None,
                getattr(father, "agent_id", None) or getattr(mother, "_conception_father_id", None),
            )
        self.energy = NEWBORN_ENERGY

    def _inherit_from(self, mother: "ChinchillaAgent", father: "ChinchillaAgent" | None) -> None:
        """Backward-compatible alias for older colony code."""
        self._inherit_nowa_from(mother, father)

    def _find_agent_by_id(self, agent_id: str | None) -> "ChinchillaAgent" | None:
        if agent_id is None:
            return None
        snapshot = self._zone_snapshot
        if snapshot is not None:
            found = snapshot.by_id.get(str(agent_id))
            if found is not None:
                return found
        for agent in self.colony:  # no snapshot, or born during this tick
            if agent.agent_id == agent_id:
                return agent
        return None

    def _apply_frustration(self, reason: str) -> None:
        self.frustration_events.append(reason)
        self._apply_affect_impulse(stress=0.1, arousal=0.1, intensity=0.8)

    def _try_acquire_resource(self, resource: str) -> bool:
        if self.resources is None:
            return False
        if (self.is_sleeping or self.current_action == "sleep") and resource in {"food_pellets", "water"}:
            return False
        if resource in {"wheel", "dustbath"}:
            acquired = self.resources.acquire_exclusive(resource, self.agent_id)
            if not acquired:
                last_feedback = float(self._resource_block_feedback_at.get(resource, -1e9))
                if (self.sim_time - last_feedback) >= RESOURCE_BLOCK_FEEDBACK_COOLDOWN_S:
                    self._apply_frustration(f"{resource}_blocked")
                    self._resource_block_feedback_at[resource] = float(self.sim_time)
            return acquired
        if resource == "food_pellets":
            # A full sip every tick empties the shared bowl when the step is
            # shorter than the need. Drink and eat only when there is a deficit.
            # A held meal keeps taking its rate slice after hunger falls
            # through the availability line; otherwise the bout stops near
            # 0.50 and never delivers EAT_RELIEF.
            held_meal = (
                self.action_hold
                and self._in_sim_step
                and isinstance(self._hold_commit, dict)
                and str(self._hold_commit.get("action") or "") == "eat"
            )
            if self.physiology_as_policy and not self._needs_eat_action() and not held_meal:
                return False
            # The bite comes from the bowl underfoot. 0.05 is that bowl's
            # stock, not the sum, and the other bowl is not a backup.
            here = self._food_source_here()
            if here is not None and self._food_stock(here) > FOOD_BITE_STOCK_FLOOR:
                scale = self._hold_consumption_scale()
                bite = 0.003 * RESOURCE_CONSUMPTION_MULTIPLIER * scale
                if bite <= 1e-15:
                    return False
                consumed = self.resources.consume_food(
                    bite,
                    primary=here,
                    strict=True,
                )
                if not consumed:
                    return False
                self.hunger = _clamp(self.hunger - (EAT_RELIEF * scale), 0.0, 1.0)
                self._meal_relieved_this_second = True
                self._food_acquired_this_tick = True
                return True
            # On the way to a bowl that still has food. A path, not a refusal,
            # so the "no food" impulse stays off.
            if self._food_availability() > 0.05:
                return False
            self._apply_affect_impulse(stress=0.2, valence=-0.3, intensity=0.8)
            return False
        if resource == "water":
            held_drink = (
                self.action_hold
                and self._in_sim_step
                and isinstance(self._hold_commit, dict)
                and str(self._hold_commit.get("action") or "") == "drink"
            )
            if self.physiology_as_policy and not self._needs_drink_action() and not held_drink:
                return False
            if str(self.position) != "waterer":
                return False
            if self.resources.water > WATER_SIP_STOCK_FLOOR:
                scale = self._hold_consumption_scale()
                bite = 0.003 * RESOURCE_CONSUMPTION_MULTIPLIER * scale
                if bite <= 1e-15:
                    return False
                self.resources.water = max(
                    0.0,
                    self.resources.water - bite,
                )
                self.thirst = _clamp(self.thirst - (DRINK_RELIEF * scale), 0.0, 1.0)
                self._meal_relieved_this_second = True
                self._water_acquired_this_tick = True
                return True
            self._apply_affect_impulse(stress=0.1, valence=-0.1, intensity=0.6)
            return False
        return False

    def _release_resource(self, resource: str) -> None:
        if self.resources is not None:
            self.resources.release_exclusive(resource, self.agent_id)

    def _set_position(self, zone: str) -> None:
        zone_name = str(zone)
        if not zone_name or zone_name == self.position:
            return
        if self.position == "wheel" and zone_name != "wheel":
            self._release_resource("wheel")
        if self.position == "dustbath" and zone_name != "dustbath":
            self._release_resource("dustbath")
        self.position = zone_name
        self._last_position_change_time = float(self.sim_time)

    def _move_towards_any(
        self,
        target_zones: list[str],
        *,
        force: bool = False,
        allow_random_neighbor: bool = False,
        relocate_within_targets: bool = False,
    ) -> bool:
        if not target_zones:
            return False
        if (not force) and (self.sim_time - self._last_position_change_time) < MIN_ACTION_MOVE_INTERVAL_S:
            return False
        normalized_targets = [str(zone) for zone in target_zones if str(zone)]
        if not normalized_targets:
            return False
        neighbors = list(NEIGHBOURS.get(self.position, ()))
        random_neighbors = self._random_move_zones(neighbors)
        if self.position in normalized_targets:
            if not relocate_within_targets:
                return False
            normalized_targets = [zone for zone in normalized_targets if zone != self.position]
            if not normalized_targets:
                if allow_random_neighbor and random_neighbors:
                    self._set_position(self._rng.choice(random_neighbors))
                    return True
                return False
        if neighbors:
            next_hops = self._next_hops_towards_targets(
                source=self.position,
                target_zones=normalized_targets,
            )
            # Directed hops skip a tray another animal holds. The dust_bath
            # owner and a claimant walking to a free tray still pass, because
            # `_dustbath_lock_blocks_visit` is false for them.
            next_hops = self._random_move_zones(next_hops)
            if next_hops:
                self._set_position(self._rng.choice(next_hops))
                return True
        if allow_random_neighbor and random_neighbors:
            self._set_position(self._rng.choice(random_neighbors))
            return True
        return False

    def _next_hops_towards_targets(self, source: str, target_zones: list[str]) -> list[str]:
        source_zone = str(source)
        if source_zone not in ADJACENT_ZONES:
            return []
        targets = {str(zone) for zone in target_zones if str(zone)}
        if not targets:
            return []

        direct_neighbors = list(NEIGHBOURS.get(source_zone, ()))
        direct_hits = [zone for zone in direct_neighbors if zone in targets]
        if direct_hits:
            return direct_hits

        distances: dict[str, int] = {}
        queue: list[str] = []
        for target in sorted(targets):
            if target in ADJACENT_ZONES:
                distances[target] = 0
                queue.append(target)

        cursor = 0
        while cursor < len(queue):
            zone = queue[cursor]
            cursor += 1
            zone_distance = distances[zone]
            for neighbor in NEIGHBOURS.get(zone, ()):
                if neighbor in distances:
                    continue
                distances[neighbor] = zone_distance + 1
                queue.append(neighbor)

        source_distance = distances.get(source_zone)
        if source_distance is None:
            return []
        return [
            neighbor
            for neighbor in direct_neighbors
            if distances.get(neighbor, source_distance + 10_000) < source_distance
        ]

    def _unstick_position(self) -> None:
        if self.is_sleeping or self.current_action in {"sleep", "dead", "mount_display", "allogroom", "nurse"}:
            return
        # A held meal stays at the bowl or the waterer on purpose. Walking
        # the animal off after STUCK_MOVE_TIMEOUT_S drops the rest of the
        # rate relief. A walk that has not reached the resource still uses
        # the stuck timer.
        if self._stationary_hold_in_progress():
            return
        if self.current_action == "run_wheel":
            wheel_owner = None if self.resources is None else self.resources.wheel_lock
            if self.position == "wheel" and wheel_owner == self.agent_id:
                return
        if (self.sim_time - self._last_position_change_time) < STUCK_MOVE_TIMEOUT_S:
            return
        self._maybe_move_position(force=True)

    def _maybe_move_position(self, *, force: bool = False) -> None:
        if (not force) and (self.sim_time - self._last_position_change_time) < MIN_ACTION_MOVE_INTERVAL_S:
            return
        neighbors = self._random_move_zones(list(NEIGHBOURS.get(self.position, ())))
        if neighbors:
            self._set_position(self._rng.choice(neighbors))
            return
        zones = self._random_move_zones(list(ZONES))
        if zones:
            self._set_position(self._rng.choice(zones))
