"""Constraint Checker.

validate() replays a plan step by step from a starting state, WITHOUT touching
the world, and reports:
  * hard-constraint violations (H1-H4): any one makes the plan invalid,
  * the soft score: S1 total action cost, plus the S3 budget penalty,
  * soft warnings: the plan goes past the step budget (S3).

The step budget is SOFT going past it is allowed, but it is reported as a
warning and each extra command adds 1 to the plan's score.
"""
import house

BUDGET = 40   # soft step budget


def validate(start, actions, task, steps_so_far=0, budget=BUDGET):
    """Check a plan before it is executed.

    Args:
        start:        the State the plan starts from (the agent's belief).
        actions:      list of action tuples, in order.
        task:         "mug" or "book".
        steps_so_far: commands already executed this episode (counts toward S3).
        budget:       the soft step budget.

    Returns:
        (valid, violations, score, warnings)
        valid:      True if no hard constraint is broken.
        violations: list of (step_number, code, message) for hard constraints.
        score:      S1 total cost + 1 per command past the budget (lower is better).
        warnings:   list of S3 messages; they never make a plan invalid.
    """
    violations, warnings, s, score = [], [], start, 0
    for i, a in enumerate(actions, 1):
        try:
            s, cost = house.apply(s, a, task)
            score += cost
        except house.Violation as v:
            # Record the violation and keep replaying from the unchanged state,
            # so one bad step does not hide later ones.
            violations.append((i, v.code, f"{house.describe(a, task)}: {v.msg}"))
    over = steps_so_far + len(actions) - budget
    if over > 0:
        score += over
        warnings.append(f"S3: {steps_so_far + len(actions)} commands is {over} over the "
                        f"soft budget of {budget}")
    return not violations, violations, score, warnings
