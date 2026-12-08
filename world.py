"""The simulated house and the Environment Interface (sensor + actuator).

HouseWorld follows the Lab 2 Environment pattern: initial_percept() and do(action).
It holds the TRUE state of the house, including doors that are locked but that
the agent has not discovered yet. The agent never reads this state directly;
it only gets back a percept describing the room it is standing in.
"""
import sys, os
# The lab files live in ./lab; put that folder on the import path.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lab"))

from agents import Environment
import house


class HouseWorld(Environment):
    """The real house for one episode."""

    def __init__(self, task, obj_room, key_room=None, locked=(), start_room="Kitchen"):
        """Set up the episode.

        Args:
            task:       "mug" or "book".
            obj_room:   room where the mug/book really is.
            key_room:   room where the key really is, or None for no key in the house.
            locked:     private rooms whose door is really locked.
            start_room: where the agent starts (Kitchen).
        The mug starts dirty; the book starts "clean" because cleaning does not apply.
        """
        assert set(locked) <= house.PRIVATE, "only private rooms can be locked"
        self.task = task
        self.state = house.State(start_room, obj_room, task == "book", False,
                                 key_room or "none", frozenset(locked))

    def initial_percept(self):
        """What the agent sees before its first command (the starting room)."""
        return self.percept("")

    def do(self, action):
        """Actuator: carry out one command and return the resulting percept.

        * Walking into a truly locked door fails: the agent does not move and the
          percept reports the lock (this is how the agent discovers locks).
        * Any other illegal command fails with the broken constraint's reason.
        * A failed command still counts as a step for the Coordinator.
        """
        s = self.state
        if action[0] == "go" and action[1] in s.locked_doors:
            return self.percept(f"The {action[1]} door is locked.", locked=action[1])
        try:
            self.state, _ = house.apply(s, action, self.task)
            return self.percept(f"OK: {house.describe(action, self.task)}.")
        except house.Violation as v:
            return self.percept(f"Failed ({v.code}): {v.msg}.", failed=True)

    def percept(self, msg, locked=None, failed=False):
        """Sensor: describe only what is visible from the agent's current room.

        Returns a dict:
            room:   the agent's room
            locked: the room whose door was just found locked, else None
            failed: True if the last command failed
            see:    items visible here, as names ("mug"/"book", "key")
            text:   the same information as a readable sentence for the log
        """
        s = self.state
        see = ([self.task] if s.obj_loc == s.agent_room else []) + \
              (["key"] if s.key_loc == s.agent_room else [])
        shown = [f"{x} (dirty)" if x == self.task and not s.obj_clean else x for x in see]
        text = (f"{msg} You are in the {s.agent_room}. Exits: {', '.join(house.ADJACENT[s.agent_room])}. "
                f"You see: {', '.join(shown) or 'nothing'}.").strip()
        return {"room": s.agent_room, "locked": locked, "failed": failed, "see": see, "text": text}
