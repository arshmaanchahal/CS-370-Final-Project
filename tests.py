"""Each function is one test. It uses plain asserts: an AssertionError means the
test failed, and the assert's second value shows what went wrong.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import itertools
import house, planner, checker, decision
from house import State
from main import coordinator, parse_request
from world import HouseWorld

# The Phase 2 mug-task start state: agent in the Kitchen, dirty mug in the Living
# Room (location known), cabinet closed, no key, no known lock.
MUG_START = State("Kitchen", "Living Room", False, False, "none", frozenset())


def run(task, obj, key=None, locked=()):
    """Helper: build a world and run the full agent on it.
    Returns the coordinator's (result, log, steps, total_cost)."""
    return coordinator(task, HouseWorld(task, obj, key, list(locked)))


def t1_baseline():
    """T1 Baseline: with the mug location known, LCFS and A* both return the
    optimal plan (cost 9, 8 actions) and the Constraint Checker accepts it."""
    for algo in ("astar", "lcfs"):
        acts, cost, _ = planner.plan(MUG_START, "mug", algo)
        assert cost == 9 and len(acts) == 8, (algo, cost, acts)
        assert checker.validate(MUG_START, acts, "mug")[0]
    print("T1 pass: both searches return cost 9 in 8 actions, plan validates")


def t2_hidden_mug():
    """T2 Partial observability: the mug's location is unknown. The agent must
    search, and it must see the mug before it takes it."""
    result, log, steps, cost = run("mug", "Living Room")
    assert result == "SUCCESS" and cost == 9, (cost, log)
    result, log, steps, _ = run("mug", "Study")
    seen = next(i for i, l in enumerate(log) if l.startswith("SEEN mug"))
    take = next(i for i, l in enumerate(log) if "take(mug) ->" in l)
    assert result == "SUCCESS" and steps <= checker.BUDGET and seen < take, log
    print(f"T2 pass: hidden mug found by search (Living Room: cost 9; Study: {steps} commands)")


def t3_impossible():
    """T3 Impossible request: the mug is in the locked Study and there is no key.
    The agent searches every reachable room, then returns REJECTED.
    Also: an unknown request phrasing is rejected by the parser."""
    result, log, steps, _ = run("mug", "Study", key=None, locked=["Study"])
    assert result == "REJECTED" and steps < checker.BUDGET, log
    assert all(f"go({r})" in "".join(log) for r in house.ROOMS if r not in ("Kitchen", "Study"))
    assert parse_request("make me a sandwich") is None
    print("T3 pass: locked Study, no key: every reachable room searched, then REJECTED")


def t4a_lock_not_needed():
    """T4a Uncertainty event: the Study is locked but the mug is in the Bedroom.
    The agent records the lock, keeps searching, and never needs the key."""
    result, log, _, _ = run("mug", "Bedroom", key="Garage", locked=["Study"])
    assert result == "SUCCESS" and any(l.startswith("REPLAN") for l in log), log
    assert not any("unlock(" in l for l in log)
    print("T4a pass: Study found locked, mug found in an open room, no key needed")


def t4b_locked_door_replan():
    """T4b Uncertainty event: the Study is locked and needed (mug inside, or the
    book's desk). The lock is found first, then the key is fetched and used."""
    for task, obj in (("mug", "Study"), ("book", "Bedroom")):
        result, log, steps, _ = run(task, obj, key="Garage", locked=["Study"])
        assert result == "SUCCESS" and any(l.startswith("REPLAN") for l in log), log
        lock = next(i for i, l in enumerate(log) if l.startswith("REPLAN"))
        unlock = next(i for i, l in enumerate(log) if "unlock(Study) ->" in l)
        assert lock < unlock and steps <= checker.BUDGET
    print("T4b pass: lock found first, then key fetched, Study unlocked, SUCCESS (mug and book)")


def t5_checker():
    """T5 Constraint violations: the Checker catches a put into a closed cabinet
    (H2) and a second take with full hands (H1), at the right step numbers.
    A legal but 42-command plan is only warned about (soft budget S2)."""
    closed = [("go", "Hallway"), ("go", "Living Room"), ("take", "obj"), ("go", "Hallway"),
              ("go", "Kitchen"), ("clean",), ("put", "cabinet")]
    ok, v, _, _ = checker.validate(MUG_START, closed, "mug")
    assert not ok and v[0][:2] == (7, "H2"), v
    s = State("Living Room", "Living Room", False, False, "Living Room", frozenset())
    ok, v, _, _ = checker.validate(s, [("take", "obj"), ("take", "key")], "mug")
    assert not ok and v[0][:2] == (2, "H1"), v
    long_walk = [("go", "Hallway"), ("go", "Kitchen")] * 21            # 42 legal commands
    ok, v, score, w = checker.validate(MUG_START, long_walk, "mug")
    assert ok and not v and w and score == 42 + 2, (v, score, w)        # soft: warned, +2 penalty
    print("T5 pass: H2 (closed cabinet) and H1 (two takes) caught; 42 commands only warned (S2)")


def t6_astar_vs_lcfs():
    """T6 Search comparison: over every object room x start room for both tasks,
    A* and LCFS return equal costs, the heuristic never overestimates at the start,
    and we count how often A* expands fewer nodes."""
    fewer = total = 0
    for task, obj, agent in itertools.product(("mug", "book"), house.ROOMS, house.ROOMS):
        start = State(agent, obj, task == "book", False, "none", frozenset())
        a, ca, na = planner.plan(start, task, "astar")
        l, cl, nl = planner.plan(start, task, "lcfs")
        assert ca == cl, (task, obj, agent, ca, cl)
        assert house.heuristic(start, task) <= cl            # admissible at the start state
        fewer += na < nl
        total += 1
    print(f"T6 pass: equal costs on {total} episodes; A* expanded fewer nodes on {fewer}/{total}")


def t7_costs():
    """T7 Different cost structure: (a) entering the Dining Room costs 3, so the
    plan switches to the Hallway route at cost 9; (b) clean costs 4, so the cost is 11."""
    acts, cost, _ = planner.plan(MUG_START, "mug", go_cost={"Dining Room": 3})
    assert cost == 9 and ("go", "Dining Room") not in acts, acts
    costs = dict(house.COSTS, clean=4)
    _, cost, _ = planner.plan(MUG_START, "mug", costs=costs)
    assert cost == 11, cost
    print("T7 pass: Dining Room cost 3 -> Hallway route, cost 9; clean cost 4 -> cost 11")


def t8_repeatable():
    """T8/T9 Repeatability: running the same search 5 times gives the identical
    plan, cost and node count (deterministic tie-breaking)."""
    runs = {tuple(map(str, planner.plan(MUG_START, "mug", "astar"))) for _ in range(5)}
    assert len(runs) == 1
    print("T8/T9 pass: same plan, cost and node count on every run")


def t_decision():
    """Section 8 worked example on the 10-room prior: in the Living Room after the
    Kitchen, Dining Room and Living Room were searched, the fixed 20% lock
    chance still leaves the Study as the best room."""
    searched = {"Kitchen", "Dining Room", "Living Room"}
    cands = [r for r in house.ROOMS if r not in searched]
    best, _ = decision.choose_next("Living Room", cands, searched, frozenset(), decision.MUG_PRIOR)
    assert best == "Study", best
    print("Decision pass: with a 20% lock chance the Study is tried first")


def t_soft_budget():
    """S2 Soft budget: with a budget of only 10 the run still finishes with
    SUCCESS; the overrun is logged as a warning, not treated as a failure."""
    world = HouseWorld("mug", "Study", "Garage", ["Study"])
    result, log, steps, _ = coordinator("mug", world, budget=10)
    assert result == "SUCCESS" and steps > 10, (result, steps)
    assert any(l.startswith("CHECK warning: S2") for l in log) and "over the soft budget" in log[-1]
    print(f"S2 pass: budget 10, run continued to SUCCESS in {steps} commands with warnings")


if __name__ == "__main__":
    for t in (t1_baseline, t2_hidden_mug, t3_impossible, t4a_lock_not_needed,
              t4b_locked_door_replan, t5_checker, t6_astar_vs_lcfs, t7_costs,
              t8_repeatable, t_decision, t_soft_budget):
        t()
    print("All checks passed.")
