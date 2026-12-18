# HomeBot: household cleaning agent
## by Arshmaan Chahal and Jonathan Castronovo

CS-370 final project. HomeBot does one chore per run in a ten-room house. It does not know which doors are locked or where the key is, and for the mug chore it also does not know where the mug is. It searches for what it needs, plans with A* or LCFS, checks each plan against the house rules, and replans when something surprises it.

## Installation

Dependencies: Python 3 (tested on 3.13). Only the standard library is used, so there are no packages to install.

Download the code and move into its top folder:

```bash
git clone <repository URL>
```

```bash
cd <repository folder>
```

Run every command below from this top folder, the one that holds `src/`, `tests.py` and this README.

## Running the agent

```bash
python3 src/main.py "Put a clean mug in the cabinet"
```

```bash
python3 src/main.py "Bring the book to the desk"
```

If you leave out the request, the agent asks for one:

```bash
python3 src/main.py
```

At the `Request:` prompt, type the request and any options on one line, for example:

```
"Put a clean mug in the cabinet" --obj Study --locked Study
```

To see the built-in help:

```bash
python3 src/main.py -h
```

## Requests

The agent accepts two chores, one per run. It matches key words, so the exact wording can vary.

| Chore | Example request | Words it must contain |
|---|---|---|
| Clean the mug and put it away | `"Put a clean mug in the cabinet"` | mug and cabinet |
| Return the book | `"Bring the book to the desk"` | book and desk |

Any other request prints `REJECTED: unknown request phrasing`.

## Options

Put options after the closing quote of the request. Options placed inside the quotes are treated as part of the sentence and ignored.

| Option | What it sets | Default |
|---|---|---|
| `--obj ROOM` | room the mug or book starts in | Living Room (mug), Bedroom (book) |
| `--locked ROOM` | locks a private room's door; repeat it to lock more than one | no locked doors |
| `--key ROOM` | room the key starts in, or `none` for no key | Garage |
| `--algo NAME` | `astar` or `lcfs` | `astar` |
| `--known` | tells the agent where the object and key are, so it skips searching | off |
| `--budget N` | soft step budget (S2) | 40 |

Room names: Kitchen, Dining Room, Living Room, Hallway, Garage, Laundry Room, Bedroom, Bathroom, Guest Room, Study. Put two-word names in quotes, for example `--obj "Living Room"`. Only Bedroom, Bathroom, Guest Room and Study can be locked. A misspelled room name is refused with an error that lists the valid choices.

### Examples

Mug hidden in a locked Study:

```bash
python3 src/main.py "Put a clean mug in the cabinet" --obj Study --locked Study
```

Book chore with the Study locked and the key in the Laundry Room, planned with LCFS:

```bash
python3 src/main.py "Bring the book to the desk" --locked Study --key "Laundry Room" --algo lcfs
```

A setup that cannot be finished (locked room, no key):

```bash
python3 src/main.py "Put a clean mug in the cabinet" --obj Study --locked Study --key none
```

## Reading the output

The agent prints a decision log, one line per event, and ends with `RESULT: SUCCESS` or `RESULT: REJECTED`.

| Line starts with | Meaning |
|---|---|
| `PERCEPT` | what the agent sees at the start |
| `DECIDE LOCATE(...)` | the next room to search, with the top candidates' scores (chance of finding the item divided by the walk cost) |
| `PLAN astar` / `PLAN lcfs` | the plan found, its cost, and how many search nodes were expanded |
| `CHECK invalid` / `CHECK warning` | the Constraint Checker rejected the plan (H1 to H4), or the run went over the step budget (S2) |
| `[t=N]` | command number N, the action taken, and what the agent saw after it |
| `SEEN` | the agent spotted the object or the key |
| `REPLAN #N` | the agent walked into a locked door it didn't know about and is planning again |
| `NO PLAN` | the chore is impossible, for example a locked door with no reachable key |
| `SUCCESS` | number of commands, total cost, and number of replans |

Going over the step budget never stops a run. It adds a `CHECK warning: S2` line and a score penalty, and the total cost stays the same.

### Expected output

`python3 src/main.py "Put a clean mug in the cabinet"` prints (room exits shortened here):

```
PERCEPT You are in the Kitchen. Exits: ... You see: nothing.
DECIDE LOCATE(mug): Dining Room 0.21, Living Room 0.14, Hallway 0.07 -> Dining Room
PLAN astar: cost 1, 2 nodes expanded: go(Dining Room)
[t=1] go(Dining Room) -> OK: go(Dining Room). You are in the Dining Room. ... You see: nothing.
DECIDE LOCATE(mug): Living Room 0.35, Study 0.07, Bedroom 0.05 -> Living Room
PLAN astar: cost 1, 2 nodes expanded: go(Living Room)
[t=2] go(Living Room) -> OK: go(Living Room). You are in the Living Room. ... You see: mug (dirty).
SEEN mug in the Living Room
PLAN astar: cost 7, 7 nodes expanded: take(mug), go(Hallway), go(Kitchen), clean(mug), open(cabinet), put(mug, cabinet)
[t=3] take(mug) -> OK: ...
...
[t=8] put(mug, cabinet) -> OK: ...
SUCCESS: 8 commands, cost 9, 0 replan(s)
RESULT: SUCCESS
```

Results for the other examples above:

| Example | Result |
|---|---|
| mug in the locked Study | `SUCCESS: 26 commands, cost 28, 1 replan(s)` |
| book, Study locked, key in the Laundry Room, LCFS | `RESULT: SUCCESS` |
| locked Study, `--key none` | `NO PLAN: Study door locked and no key in any reachable room`, then `RESULT: REJECTED` |

## Running the tests

```bash
python3 tests.py
```

It runs every test and prints a pass line for each one. A failure stops the run with an `AssertionError` that names the failing check.

## Files

| File | Role |
|---|---|
| `src/main.py` | command line, Request Parser and Coordinator (the control loop) |
| `src/house.py` | map, action costs, the single rules function `apply()`, and the A* heuristic |
| `src/world.py` | the simulated house: hidden truth, and the percept after each action |
| `src/planner.py` | turns a chore into a search problem and runs A* or LCFS |
| `src/decision.py` | picks which room to search next |
| `src/checker.py` | Constraint Checker: hard rules H1 to H4, soft rules S1 (cost) and S2 (step budget) |
| `src/lab/` | AIPython Lab 2 and Lab 3 code, trimmed to what this project uses |
| `tests.py` | automated tests |

## Known issues

- **One chore per request.** "Clean the mug and get the book" is not split into two chores; run each one separately.
- **At most one locked door is modeled.** Once the agent finds a lock, it assumes every other door is open. With two locked doors and one key, some setups end in REJECTED because the key gets used on a door that didn't need it (for example, mug in the Study with the Study and Bedroom both locked).
- **Requests are matched by key words only.** Any sentence containing mug and cabinet, or book and desk, is accepted, even "Don't put the mug in the cabinet".
- **`--known` doesn't reveal locks.** It tells the agent where the object and key are, but the agent still finds locked doors by walking into them.
- **The example in `python3 src/main.py -h` puts the options inside the quotes**, where they are ignored. Put options after the closing quote, as in the examples above.
