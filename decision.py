"""Decision module: chooses which room to search next.

The rule:  score(r) = P(find | r) / path_cost(r)

  P(find | r)   chance of finding the item on a trip to room r
                = P(item in r) * (1 - P(r's door is locked))
                (always-open rooms have no lock term)
  path_cost(r)  steps to walk to r, plus the S2 penalty: +1 for each
                already-searched room the walk passes through

The agent goes to the highest-scoring room and recomputes every score after
each room, because its position and the probabilities have changed.
"""
import heapq
import house

# Fixed chance that an unvisited private door is locked (20%). Not adjustable.
P_LOCK = 0.2

# Mug prior: how likely the mug starts in each room, as weights.
# Weights are normalized to probabilities in probs().
MUG_PRIOR = {"Kitchen": 35, "Living Room": 20, "Dining Room": 15, "Study": 10, "Bedroom": 10,
             "Hallway": 5, "Bathroom": 3, "Garage": 2, "Laundry Room": 4, "Guest Room": 3}


def probs(candidates, prior=None):
    """P(item in r) for every room still worth searching.

    This is the Bayes update with a perfect observation: rooms already searched
    are left out of `candidates` (their probability is 0), and the remaining
    weights are rescaled so they add up to 1.

    Args:
        candidates: rooms not yet searched.
        prior:      {room: weight}, or None for a uniform prior (used for the key,
                    which has no prior in the design).
    Returns:
        {room: probability}.
    """
    w = {r: (prior[r] if prior else 1) for r in candidates}
    total = sum(w.values())
    return {r: w[r] / total for r in candidates}


def p_locked(room, locked, searched):
    """Probability that trying `room` finds its door locked.

    0 when the room is always open, when the agent has already been inside it,
    or when a lock has already been found anywhere (at most one lock per house). 
    Otherwise P_LOCK (20%).
    """
    if room not in house.PRIVATE or room in searched or locked:
        return 0.0
    return P_LOCK


def path_cost(start, goal, searched, locked):
    """Cheapest walking cost from `start` to `goal` as the Decision module sees it.

    Dijkstra's algorithm on the map:
      * each step costs 1,
      * stepping into an already-searched room on the way costs +1 more (S2 penalty;
        the destination itself is never penalized),
      * rooms behind known-locked doors are not entered.
    This number is used only to rank rooms; the real trip is planned (and paid for)
    by the Planner with the true action costs.
    Returns infinity if the goal cannot be reached.
    """
    best, pq = {start: 0}, [(0, start)]
    while pq:
        c, r = heapq.heappop(pq)
        if r == goal:
            return c
        if c > best[r]:
            continue                                  # stale queue entry
        for n in house.ADJACENT[r]:
            if n in locked:
                continue
            nc = c + 1 + (1 if n in searched and n != goal else 0)
            if nc < best.get(n, float("inf")):
                best[n] = nc
                heapq.heappush(pq, (nc, n))
    return float("inf")


def choose_next(agent_room, candidates, searched, locked, prior=None):
    """Pick the next room to search.

    Args:
        agent_room: where the agent is now.
        candidates: unsearched rooms that are not known to be locked.
        searched:   rooms already searched (used for the lock risk and S2 penalty).
        locked:     rooms known to be locked.
        prior:      MUG_PRIOR for the mug, None (uniform) for the key.

    Returns:
        (best_room, scores), where scores maps every candidate to its score so the
        Coordinator can log why the room was chosen. Equal scores are broken by
        the fixed room order, so the choice is deterministic.
    """
    pr = probs(candidates, prior)
    scores = {}
    for r in candidates:
        find = pr[r] * (1 - p_locked(r, locked, searched))      # P(find | r)
        scores[r] = find / path_cost(agent_room, r, searched, locked)
    best = max(candidates, key=lambda r: (scores[r], -house.ROOMS.index(r)))
    return best, scores
