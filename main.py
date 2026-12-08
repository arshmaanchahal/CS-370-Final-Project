"""Command-line interface, Request Parser and Coordinator.

What the agent knows and does not know:
  * It knows the map (house.ADJACENT).
  * It does NOT know which doors are locked, where the key is, or (for the mug
    task) where the mug is. It searches, choosing rooms with the Decision module,
    and replans whenever something surprising happens.
  * The book's location is known

HOW TO USE:
Requests (one per run; any other wording is REJECTED):
  "Put a clean mug in the cabinet"   needs the words mug + cabinet
  "Bring the book to the desk"       needs the words book + desk

Options:
  --obj ROOM     where the mug/book is (default: Living Room / Bedroom)
  --locked ROOM  lock Bedroom, Bathroom, Guest Room or Study (repeatable)
  --key ROOM     where the key is (default: Garage; "none" = no key)
  --algo NAME    astar (default) or lcfs
  --known        tell the agent where everything is

Rooms: Kitchen, Dining Room, Living Room, Hallway, Garage, Laundry Room,
       Bedroom, Bathroom, Guest Room, Study  (quote two-word names)

Example:
  "Put a clean mug in the cabinet --obj Study --locked Study"
"""
import argparse, shlex
import house, planner, checker, decision
from world import HouseWorld


def parse_request(text):
    """Request Parser: turn the user's sentence into a task name.

    Returns "mug" for "...mug...cabinet...", "book" for "...book...desk...",
    or None for any other phrasing (the Coordinator then rejects the request).
    """
    t = text.lower()
    if "mug" in t and "cabinet" in t:
        return "mug"
    if "book" in t and "desk" in t:
        return "book"
    return None


def coordinator(task, world, algo="astar", known=False, budget=checker.BUDGET):
    """The top-level control loop

    Each pass of the loop:
      1. Choose a target: if the object's location is unknown, ask the Decision
         module for the next room to search (LOCATE); otherwise plan the full chore.
      2. Plan with LCFS or A*. If a known locked door blocks the plan and the key's
         location is unknown, search for the key instead (LOCATE(key)).
      3. Validate the plan with the Constraint Checker before running anything.
      4. Run the plan one command at a time, updating the belief from each percept.
         Stop early and replan on a surprise: a locked door, or the object/key seen.

    Args:
        task:   "mug" or "book".
        world:  the HouseWorld to act in.
        algo:   "astar" or "lcfs".
        known:  True tells the agent where the object and key are (no searching).
        budget: soft step budget (S3); the run continues past it and logs the overrun.

    Returns:
        (result, log, steps, total_cost)
        result is "SUCCESS", "REJECTED" (impossible request) or "FAILED"
        (a plan broke a hard constraint; the planner never produces one).
    """
    log, searched = [], set()                    # searched = rooms the agent has seen
    truth = world.state
    # Belief State: start from the true state but hide what the agent cannot know.
    belief = truth._replace(
        obj_loc=truth.obj_loc if (known or task == "book") else "unknown",
        key_loc=truth.key_loc if known else "unknown",
        locked_doors=frozenset())                # no lock is known at the start
    steps = replans = total = 0

    def observe(percept):
        """Update the belief from a percept.

        Marks the current room as searched, and records the object or key if it is
        seen for the first time. Returns True when something new was found, which
        tells the loop to stop and replan with the new information.
        """
        nonlocal belief
        room = percept["room"]
        searched.add(room)
        found = False
        if task in percept["see"] and belief.obj_loc == "unknown":
            belief, found = belief._replace(obj_loc=room), True
            log.append(f"SEEN {task} in the {room}")
        if "key" in percept["see"] and belief.key_loc == "unknown":
            belief, found = belief._replace(key_loc=room), True
            log.append(f"SEEN key in the {room}")
        return found

    def search_target(item):
        """Ask the Decision module which room to search next for `item`
        ("obj" uses the mug prior, "key" uses a uniform prior).

        Candidates are rooms not yet searched and not known to be locked.
        Logs the top three scores and returns the chosen room, or None when no
        candidate is left.
        """
        cands = [r for r in house.ROOMS if r not in searched and r not in belief.locked_doors]
        if not cands:
            return None
        prior = decision.MUG_PRIOR if item == "obj" else None
        room, scores = decision.choose_next(belief.agent_room, cands, searched,
                                            belief.locked_doors, prior)
        top = sorted(scores.items(), key=lambda kv: -kv[1])[:3]
        log.append(f"DECIDE LOCATE({task if item == 'obj' else 'key'}): "
                   + ", ".join(f"{r} {s:.2f}" for r, s in top) + f" -> {room}")
        return room

    # The agent observes its starting room before doing anything.
    log.append(f"PERCEPT {world.initial_percept()['text']}")
    observe(world.initial_percept())

    while not house.is_goal(belief, task):
        # ---- 1. Choose a target ------------------------------------------------
        goal_room = None                         # None = plan the full chore
        if belief.obj_loc == "unknown":          # LOCATE(object)
            goal_room = search_target("obj")
            if goal_room is None:
                # Every open room is searched. The object can only be behind a
                # locked door that has not been searched yet.
                hidden = [r for r in belief.locked_doors if r not in searched]
                if not hidden:
                    log.append(f"NO PLAN: the {task} is in no room of the house")
                    return "REJECTED", log, steps, total
                # Unlock the locked room most likely to hold the mug (ties: fixed room
                # order), so the choice is the same on every run. The planner fetches
                # the key if its location is known.
                goal_room = max(hidden, key=lambda r: (decision.MUG_PRIOR[r], -house.ROOMS.index(r)))

        # ---- 2. Plan -------------------------------------------------------------
        actions, cost, expanded = planner.plan(belief, task, algo, goal_room=goal_room)
        if actions is None:
            # No plan: a needed room is behind a known locked door and the key is not
            # in hand or known. Search for the key; if there is nowhere left, give up.
            room = search_target("key") if belief.key_loc == "unknown" else None
            if room is None:
                log.append(f"NO PLAN: {', '.join(sorted(belief.locked_doors))} door locked "
                           f"and no key in any reachable room")
                return "REJECTED", log, steps, total
            actions, cost, expanded = planner.plan(belief, task, algo, goal_room=room)
        log.append(f"PLAN {algo}: cost {cost}, {expanded} nodes expanded: "
                   + ", ".join(house.describe(a, task) for a in actions))

        # ---- 3. Validate before acting --------------------------------------------
        valid, violations, _, warnings = checker.validate(belief, actions, task, steps, budget)
        if not valid:                            # hard constraints only (H1-H4)
            log.append(f"CHECK invalid: {violations}")
            return "FAILED", log, steps, total
        for w in warnings:                       # soft budget (S3): warn, keep going
            log.append(f"CHECK warning: {w}")

        # ---- 4. Execute one command at a time ---------------------------------------
        for a in actions:
            percept = world.do(a)
            steps += 1
            log.append(f"[t={steps}] {house.describe(a, task)} -> {percept['text']}")
            if percept["locked"]:
                # Surprise: the door was locked. The attempt still costs a step.
                # Record the lock in the belief and go back to the top to replan.
                total += house.COSTS["go"]
                belief = belief._replace(locked_doors=belief.locked_doors | {percept["locked"]})
                replans += 1
                log.append(f"REPLAN #{replans}: {percept['locked']} door recorded as locked")
                break
            # The action worked: apply the same deterministic effect to the belief.
            belief, c = house.apply(belief, a, task)
            total += c
            if observe(percept):                 # object or key just found: replan
                break

    over = f", {steps - budget} over the soft budget of {budget}" if steps > budget else ""
    log.append(f"SUCCESS: {steps} commands, cost {total}, {replans} replan(s){over}")
    return "SUCCESS", log, steps, total


def main():
    """Command-line entry point: build the episode from the options and run the agent.

    The options describe the TRUE house (where things are, which door is locked);
    the agent itself is not told any of it unless --known is given.
    """
    # -h / --help prints the HOW TO USE guide from the top of this file.
    ap = argparse.ArgumentParser(description=__doc__[__doc__.index("HOW TO USE"):],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("request", nargs="*", help='e.g. "Put a clean mug in the cabinet"')
    # choices= makes argparse reject anything that is not a real room name, with a clear error.
    ap.add_argument("--obj", choices=house.ROOMS, metavar="ROOM",
                    help="room holding the mug/book (default: Living Room / Bedroom)")
    ap.add_argument("--key", default="Garage", choices=house.ROOMS + ["none"], metavar="ROOM",
                    help='room holding the key (default: Garage; "none" for no key)')
    ap.add_argument("--locked", action="append", default=[], choices=sorted(house.PRIVATE), metavar="ROOM",
                    help="private room whose door is locked: Bedroom, Bathroom, Guest Room or Study")
    ap.add_argument("--algo", choices=planner.SEARCHERS, default="astar")
    ap.add_argument("--known", action="store_true", help="tell the agent where the object and key are")
    ap.add_argument("--budget", type=int, default=checker.BUDGET, help="soft step budget (S3)")
    args = ap.parse_args()
    if not args.request:
        # No request on the command line: ask for it, and read any options typed
        # with it (e.g. --obj Bedroom) the same way. Quote two-word rooms: --obj "Living Room".
        line = input("Request: ")
        try:
            args = ap.parse_args(shlex.split(line))
        except ValueError:
            # Unbalanced quotes (e.g. "Bob's mug"): use the whole line as the request, no options.
            args = ap.parse_args([])
            args.request = [line]
    request = " ".join(args.request)
    task = parse_request(request)
    if task is None:
        print("REJECTED: unknown request phrasing")
        return
    obj = args.obj or ("Living Room" if task == "mug" else "Bedroom")
    key = None if args.key == "none" else args.key
    world = HouseWorld(task, obj, key, args.locked)
    result, log, steps, cost = coordinator(task, world, args.algo, args.known, args.budget)
    print("\n".join(log))                              # the Decision Log
    print(f"RESULT: {result}")


if __name__ == "__main__":
    main()
