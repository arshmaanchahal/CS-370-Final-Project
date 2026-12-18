"""Planner: the chore posed as a Lab 3 search problem, solved by LCFS or A*.

How it reuses the labs:
  * HouseChore subclasses the lab's Search_problem (start_node, is_goal,
    neighbors, heuristic), exactly like the Lab 3 search problems.
  * A* is the lab's SearcherMPP: A* with multiple path pruning. Its frontier is
    the lab's FrontierPQ, which breaks ties in favor of the most recently added path.
  * LCFS (lowest cost first) is the same searcher with the frontier ordered by
    path cost g only, i.e. A* with the heuristic switched off.
"""
import sys, os
# The lab files live in ./lab; put that folder on the import path.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lab"))

from searchProblem import Search_problem, Arc
from searchMPP import SearcherMPP
import house


class HouseChore(Search_problem):
    """The house chore as a search problem.

    Two kinds of goal:
      * goal_room=None -> the full chore (mug clean in the cabinet / book on the desk).
      * goal_room=r    -> a trip that ends in room r. Used while searching for the
                          mug/book or the key; the trip may include fetching the key and
                          unlocking a door if r is behind a known lock.
    """
    def __init__(self, start, task, costs=house.COSTS, go_cost=None, goal_room=None):
        """
        start: the State to plan from (the agent's belief).
        task: "mug" or "book". 
        costs/go_cost: cost overrides used by test T7."""
        self.start, self.task, self.costs, self.go_cost = start, task, costs, go_cost
        self.goal_room = goal_room

    def start_node(self):
        """The search starts from the agent's current belief state."""
        return self.start

    def is_goal(self, s):
        """Trip: the agent is in goal_room. Chore: the task's goal test holds."""
        if self.goal_room:
            return s.agent_room == self.goal_room
        return house.is_goal(s, self.task)

    def neighbors(self, s):
        """One Arc per legal action from s, in the fixed canonical order.
        Each arc stores the action so the plan can be read back from the path."""
        arcs = []
        for a in house.candidate_actions(s, self.task):
            try:
                nxt, cost = house.apply(s, a, self.task, self.costs, self.go_cost)
            except house.Violation:
                continue                       # preconditions do not hold: not a neighbor
            arcs.append(Arc(s, nxt, cost, a))
        return arcs

    def heuristic(self, s):
        """Trip: walking distance to goal_room (a lower bound).
        Chore: heuristic H(s) from house.py."""
        if self.goal_room:
            return house.dist(s.agent_room, self.goal_room)
        return house.heuristic(s, self.task)


class LCFSSearcher(SearcherMPP):
    """Lowest cost first search (Lab 3B).

    Inherits the whole search loop and multiple path pruning from SearcherMPP;
    the only change is the frontier priority: g (cost so far) instead of g + h.
    """
    def add_to_frontier(self, path):
        self.frontier.add(path, path.cost)


# Algorithm names accepted by plan() and by the --algo command-line option.
SEARCHERS = {"astar": SearcherMPP, "lcfs": LCFSSearcher}


def plan(start, task, algo="astar", **kw):
    """Find the cheapest plan from state `start`.

    Args:
        start: the State to plan from.
        task:  "mug" or "book".
        algo:  "astar" or "lcfs".
        **kw:  passed to HouseChore: costs, go_cost, goal_room.

    Returns:
        (actions, cost, nodes_expanded)
        actions is a list of action tuples in execution order, or None when no
        plan exists (e.g. the target is behind a locked door and the key is unknown).
        nodes_expanded is the search metric compared between LCFS and A*.
    """
    searcher = SEARCHERS[algo](HouseChore(start, task, **kw))
    searcher.max_display_level = -1            # silence the lab's trace printing
    path = searcher.search()
    if path is None:
        return None, None, searcher.num_expanded
    # A lab Path is linked backwards (each path points to the shorter path before
    # it), so walk back to the start collecting actions, then reverse them.
    actions = []
    p = path
    while p.arc is not None:
        actions.append(p.arc.action)
        p = p.initial
    return actions[::-1], path.cost, searcher.num_expanded
