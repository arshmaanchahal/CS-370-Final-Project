"""House model: the map, the state, the actions and their rules.

Design idea: ONE function, apply(), holds every precondition and effect.
  * the Planner calls it to generate successor states (planner.py),
  * the Constraint Checker calls it to replay and validate a plan (checker.py),
  * the simulated world calls it to carry out a command (world.py).
So the rules of the house are written once and can never disagree.
"""
from collections import deque, namedtuple

# =============================================================================
# Map: 10 rooms
# =============================================================================
# ADJACENT[r] lists the rooms you can walk to from r in one go() action.
ADJACENT = {
    "Kitchen":      ["Dining Room", "Hallway", "Garage", "Laundry Room"],
    "Dining Room":  ["Kitchen", "Living Room"],
    "Living Room":  ["Dining Room", "Hallway", "Study"],
    "Hallway":      ["Kitchen", "Living Room", "Bedroom", "Bathroom", "Guest Room"],
    "Bedroom":      ["Hallway"],
    "Bathroom":     ["Hallway"],
    "Guest Room":   ["Hallway"],
    "Study":        ["Living Room"],
    "Garage":       ["Kitchen", "Laundry Room"],
    "Laundry Room": ["Kitchen", "Garage"],
}

# The fixed room order. Actions are always generated in this order, which makes
# search deterministic (same input -> same plan; tie-breaking rule).
ROOMS = list(ADJACENT)

# Private rooms: the only rooms whose door can be locked.
PRIVATE = {"Bedroom", "Bathroom", "Guest Room", "Study"}

# Sanity check on load: every door must work both ways (if A -> B then B -> A).
assert all(a in ADJACENT[b] for a in ADJACENT for b in ADJACENT[a]), "map must be symmetric"

# =============================================================================
# Action costs
# =============================================================================
# Because clean and unlock cost 2, the cheapest plan is not always the shortest
# one, which is why the Planner uses cost-aware search (LCFS / A*).
COSTS = {"go": 1, "take": 1, "open": 1, "put": 1, "clean": 2, "unlock": 2}

# =============================================================================
# State
# =============================================================================
# A namedtuple is immutable and hashable, so states can be stored in the
# searcher's explored set (multiple path pruning).
#   agent_room    : room the agent is in
#   obj_loc       : where the task object (mug or book) is:
#                   a room name, "hand", "cabinet", "desk", or "unknown"
#                   ("unknown" appears only in the agent's belief, never in the world)
#   obj_clean     : is the object clean? (only matters for the mug)
#   cabinet_open  : is the Kitchen cabinet open?
#   key_loc       : a room name, "hand", "used" (left in a door), "none" (no key
#                   in the house) or "unknown" (agent's belief only)
#   locked_doors  : frozenset of private rooms whose door is KNOWN to be locked
State = namedtuple("State", "agent_room obj_loc obj_clean cabinet_open key_loc locked_doors")

# Where each task's object must end up: the mug goes to the Kitchen cabinet,
# the book goes to the desk in the Study.
TARGET_ROOM = {"mug": "Kitchen", "book": "Study"}


class Violation(Exception):
    """Raised by apply() when an action breaks a hard constraint.
    """
    def __init__(self, code, msg):
        super().__init__(f"{code}: {msg}")
        self.code, self.msg = code, msg


def hands_empty(s):
    """True when the agent holds neither the object nor the key (used for H1)."""
    return s.obj_loc != "hand" and s.key_loc != "hand"


def apply(s, action, task, costs=COSTS, go_cost=None):
    """Apply one action to state s.

    Args:
        s:       the current State.
        action:  a tuple naming the action and its argument:
                   ("go", room)          walk to an adjacent room
                   ("take", "obj")       pick up the mug/book
                   ("take", "key")       pick up the key
                   ("open",)             open the Kitchen cabinet
                   ("unlock", room)      unlock a known-locked private door
                   ("clean",)            clean the mug at the Kitchen sink
                   ("put", "cabinet")    put the mug in the cabinet
                   ("put", "desk")       put the book on the Study desk
                   ("drop",)             set the object down in the current room
        task:    "mug" or "book".
        costs:   cost table (tests pass a modified copy, e.g. clean = 4 for T7).
        go_cost: optional {room: cost} overrides for entering specific rooms (T7).

    Returns:
        (next_state, cost) if every precondition holds.

    Raises:
        Violation if a precondition fails (the action is illegal in s).
    """
    name = action[0]

    # go(r): r must be adjacent and its door not known to be locked.
    if name == "go":
        r = action[1]
        if r not in ADJACENT[s.agent_room]:
            raise Violation("H4", f"{r} is not adjacent to {s.agent_room}")
        if r in s.locked_doors:
            raise Violation("H4", f"the {r} door is known to be locked")
        return s._replace(agent_room=r), (go_cost or {}).get(r, costs["go"])

    # take(obj) / take(key): hands must be empty and the item must be here.
    if name == "take":
        if not hands_empty(s):
            raise Violation("H1", "hands are full")
        if action[1] == "obj":
            if s.obj_loc != s.agent_room:
                raise Violation("H1", f"the {task} is not in the {s.agent_room}")
            return s._replace(obj_loc="hand"), costs["take"]
        if s.key_loc != s.agent_room:
            raise Violation("H1", f"the key is not in the {s.agent_room}")
        return s._replace(key_loc="hand"), costs["take"]

    # open(cabinet): only in the Kitchen, only if the cabinet is still closed.
    if name == "open":
        if s.agent_room != "Kitchen" or s.cabinet_open:
            raise Violation("H2", "open needs the agent in the Kitchen and a closed cabinet")
        return s._replace(cabinet_open=True), costs["open"]

    # unlock(r): the agent stands next to a known-locked door holding the key.
    # The key stays in the door ("used") and the door is unlocked for good.
    if name == "unlock":
        r = action[1]
        if r not in s.locked_doors or r not in ADJACENT[s.agent_room]:
            raise Violation("H2", f"no known locked {r} door next to the agent")
        if s.key_loc != "hand":
            raise Violation("H2", "unlock needs the key in hand")
        return s._replace(locked_doors=s.locked_doors - {r}, key_loc="used"), costs["unlock"]

    # clean(mug): at the Kitchen sink, holding the dirty mug.
    if name == "clean":
        if task != "mug" or s.agent_room != "Kitchen" or s.obj_loc != "hand" or s.obj_clean:
            raise Violation("H3", "clean needs the dirty mug in hand, in the Kitchen")
        return s._replace(obj_clean=True), costs["clean"]

    # put(o, place): holding o, in the right room; the cabinet must be open (H2).
    if name == "put":
        place = action[1]
        if s.obj_loc != "hand":
            raise Violation("H2", f"not holding the {task}")
        if place == "cabinet" and task == "mug" and s.agent_room == "Kitchen":
            if not s.cabinet_open:
                raise Violation("H2", "the cabinet is closed")
            return s._replace(obj_loc="cabinet"), costs["put"]
        if place == "desk" and task == "book" and s.agent_room == "Study":
            return s._replace(obj_loc="desk"), costs["put"]
        raise Violation("H2", f"cannot put the {task} on the {place} here")

    # drop(o): Needed when a locked door is found
    # while carrying the object: the agent must free its hands to pick up the key.
    if name == "drop":
        if s.obj_loc != "hand":
            raise Violation("H1", f"not holding the {task}")
        return s._replace(obj_loc=s.agent_room), costs["put"]

    raise ValueError(f"unknown action {action}")


def candidate_actions(s, task):
    """List every action worth trying from state s, in the fixed canonical order:
    go (in ROOMS order), take, open, unlock, clean, put, drop.

    Not all of them are legal; the Planner tries each with apply() and keeps
    the ones that do not raise a Violation. The fixed order is what makes the
    frontier's tie-breaking, and therefore the returned plan, reproducible.
    """
    acts = [("go", r) for r in ROOMS if r in ADJACENT[s.agent_room]]
    acts += [("take", "obj"), ("take", "key"), ("open",)]
    acts += [("unlock", r) for r in ROOMS if r in s.locked_doors]
    acts += [("clean",), ("put", "cabinet" if task == "mug" else "desk"), ("drop",)]
    return acts


def is_goal(s, task):
    """Checks if chore is finished.
    Mug task: the mug is clean AND in the cabinet. Book task: the book is on the desk."""
    if task == "mug":
        return s.obj_clean and s.obj_loc == "cabinet"
    return s.obj_loc == "desk"


def dist(a, b):
    """Fewest go() steps from room a to room b, found by breadth-first search.

    Locked doors are ignored on purpose: this is used as a lower bound inside
    the heuristic, and ignoring locks can only make the estimate smaller.
    Returns infinity if b cannot be reached (never happens on a connected map).
    """
    seen, q = {a: 0}, deque([a])
    while q:
        r = q.popleft()
        if r == b:
            return seen[r]
        for n in ADJACENT[r]:
            if n not in seen:
                seen[n] = seen[r] + 1
                q.append(n)
    return float("inf")


def heuristic(s, task):
    """H(s) = (cost of actions every remaining solution must still do)
         + (walking lower bound: agent -> object room -> target room)

    Admissible: it only counts unavoidable actions at their true cost, and the
    walking term ignores locks and key detours, so it never overestimates.
    Consistent: one action never lowers H by more than that action's cost.
    Example: from the mug task's start state, H = 2+1+1+1 + (2+2) = 9.
    """
    target = TARGET_ROOM[task]
    done = s.obj_loc in ("cabinet", "desk")       # object already delivered
    remaining = 0
    if task == "mug":
        if not s.obj_clean:
            remaining += 2                        # clean still needed
        if not s.cabinet_open:
            remaining += 1                        # open still needed
    if not done:
        remaining += 1                            # put still needed
    if s.obj_loc in ADJACENT:
        remaining += 1                            # take still needed (object lies in a room)
    # Where the object is now: in the agent's hand means "wherever the agent is".
    obj_room = s.agent_room if s.obj_loc == "hand" else s.obj_loc
    # Unlock terms only count when a room the plan MUST enter is known to be locked.
    if not done and ({obj_room, target} & s.locked_doors):
        remaining += 2                            # unlock still needed
        if s.key_loc != "hand":
            remaining += 1                        # take(key) still needed
    walk = 0 if done else dist(s.agent_room, obj_room) + dist(obj_room, target)
    return remaining + walk


def describe(action, task):
    """Turn an action tuple into readable command text for logs,
    e.g. ("take", "obj") -> "take(mug)", ("put", "cabinet") -> "put(mug, cabinet)"."""
    name, *arg = action
    if name == "take":
        return f"take({task if arg[0] == 'obj' else 'key'})"
    if name == "put":
        return f"put({task}, {arg[0]})"
    if name == "open":
        return "open(cabinet)"
    if name == "clean":
        return f"clean({task})"
    if name == "drop":
        return f"drop({task})"
    return f"{name}({arg[0]})"                    # go(room), unlock(room)
