import sys, random, json, time as _t, contextlib
from unittest.mock import patch
tree, arm, seeds = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3].split(",")]
n_steps = int(sys.argv[4]); real = len(sys.argv) > 5 and sys.argv[5] == "real"
lo_arg = int(sys.argv[6]) if len(sys.argv) > 6 else None
hip_cap = int(sys.argv[7]) if len(sys.argv) > 7 else 128
sys.path.insert(0, tree + "/src")
from agent_factory import AgentConfig, AgentFactory
from basal_ganglia import NO_ACTION
from genome import GenomeVector
ACTIONS = ["evade_1", "evade_2", "forage", "idle_1", "idle_2", "idle_3", "idle_4"]
EV = {"evade_1", "evade_2"}
import os
DRIFT = int(os.environ.get("DRIFT", "0"))  # >0: a place token; places move on every DRIFT steps (10 current places)
REV = int(os.environ.get("REVERSE_AT", "0"))
def stream(seed, n):
    rng = random.Random(seed * 10007 + 4242); prng = random.Random(seed * 31 + 7); out = []
    for i in range(n):
        th = "threat:near" if rng.random() < 0.4 else "threat:none"
        row = [th, "food:near" if rng.random() < 0.5 else "food:far", "energy:mid" if rng.random() < 0.5 else "energy:high", "light:day"]
        if DRIFT: row.append("place:%d" % ((i // DRIFT) * 10 + prng.randrange(10)))
        out.append(row)
    return out
STEP = [0]
def rew(ctx, ex):
    rev = REV and STEP[0] >= REV
    if "threat:near" in ctx:
        good = (ex == "forage") if rev else (ex in EV)
        return 0.5 if good else -0.5
    return 0.25 if ex == "forage" else 0.0
def mem(a):
    ps = list(a.cortex.patterns)
    neg = [p for p in ps if getattr(p, "valence", 1.0) < 0]
    hx = list(a.hippocampus.experiences)
    def pun(e):
        try: return float(getattr(e, "reward", 0.0) or 0.0) < 0
        except Exception: return False
    tf = [p for p in ps if "threat:near" in p.signature and "action:forage" in p.signature]
    tfv = round(sum(getattr(p, "valence", 1.0) for p in tf) / len(tf), 3) if tf else None
    return {"tf_val": tfv, "pat": len(ps), "neg": len(neg),
            "str_ge1": sum(1 for p in ps if p.strength >= 1.0), "str_max": round(max([p.strength for p in ps], default=0), 2),
            "pos_mass": round(sum(getattr(p, "positive_mass", 0) for p in ps), 1), "neg_mass": round(sum(getattr(p, "negative_mass", 0) for p in ps), 1),
            "never_act": sum(1 for p in ps if p.activation_count == 0),
            "hip": len(hx), "hip_pun": sum(1 for e in hx if pun(e)),
            "chains": len(getattr(a.sleep_manager.chain_memory, "chains", {}) or {})}
for seed in seeds:
    clock = [1_000_000.0]; t0 = _t.perf_counter(); traj = []
    with (contextlib.nullcontext() if real else patch("time.time", side_effect=lambda: clock[0])):
        random.seed(seed)
        g = GenomeVector.random(random.Random(seed))
        a = AgentFactory(AgentConfig(actions=list(ACTIONS), hippocampus_capacity=hip_cap)).spawn(genome=g, rng=random.Random(seed + 999))
        a.plasticity.expected_wake_interval_s = 300.0
        a.sleep_manager.replay_budget_per_sleep = 96
        a.sleep_manager.edpc_sac_energy_budget = 96
        a.deliberative_planning_enabled = False; a.imagination_enabled = False
        pend = None; last = "forage"; tot = ev = na = 0; tblk = _t.perf_counter(); blk_t = [0]; blk_f = [0]
        lo = lo_arg if lo_arg is not None else n_steps * 5 // 8
        for i, ctx in enumerate(stream(seed, n_steps)):
            if pend is not None:
                pc, pe, pr, pd, po, ps = pend
                a.commit_executed_transition(pe, reward=pr, context_events=pc, decided_action=pd, overridden=po, override_source=ps, novelty=0.0, conflict=0.0, intensity=1.0)
            clock[0] += 1.5
            d = a.step(context_events=ctx, dt=1.5, novelty=0.0, conflict=0.0, intensity=1.0, decision_only=True)
            if d == NO_ACTION: ex, o, s = last, True, "host:default"
            else: ex, o, s = d, False, None; last = d
            STEP[0] = i; pend = (ctx, ex, rew(ctx, ex), d, o, s)
            if i >= lo and "threat:near" in ctx:
                tot += 1; ev += ex in EV; na += d == NO_ACTION
            if "threat:near" in ctx: blk_t[0] += 1; blk_f[0] += (ex == "forage")
            if (i + 1) % 200 == 0:
                wake_ms = round((_t.perf_counter() - tblk) * 1000 / 200, 2)
                if arm == "sleep":
                    clock[0] += 300.0; (None if real else a.advance_time(300.0)); a.sleep(cycles=3, sleep_duration_seconds=(0.0 if real else 300.0))
                m = mem(a); m["i"] = i + 1; m["wake_ms"] = wake_ms; m["forage_danger"] = round(blk_f[0] / max(1, blk_t[0]), 3); blk_t[0] = 0; blk_f[0] = 0; traj.append(m); tblk = _t.perf_counter()
    print(json.dumps({"seed": seed, "evade": ev / max(1, tot), "na": na / max(1, tot), "sec": round(_t.perf_counter() - t0, 1), "traj": traj}), flush=True)
