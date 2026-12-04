#!/usr/bin/env python3
"""Check the scrim schedule exported by the app with a fictional fixture."""

import re

from serve import build_state
from state import DEFAULTS
from synthetic import demo_data


def read_schedule(card):
    assert re.search(r"\| Seed: [0-9]+$", card.splitlines()[0]), "Missing seed on the card header"
    pairs = re.split(r"(?m)^Pair (\d+)$", card)
    assert pairs[1::2] == list("12345"), "Expected Pair 1 through Pair 5"
    for number, pair in enumerate(pairs[2::2], 1):
        first = 2 * number - 1
        assignments = re.findall(r"(?m)^  Round (\d+): (.+)$", pair)
        assert [int(round_number) for round_number, _ in assignments] == [first, first + 1]
        assert {route for _, route in assignments} == {"Variant A→C", "Control C→C"}
        records = re.findall(
            r"(?m)^  Record R(\d+): contact ___ \| plant site/time ___ \| first-kill side ___ \| win ___$",
            pair,
        )
        assert records == [str(first), str(first + 1)], "Each round needs its own record fields"
    return pairs[1:]


def main():
    data = demo_data()
    card = build_state(data, DEFAULTS, "grid")["card"]
    schedule = read_schedule(card)
    repeated = build_state(data, DEFAULTS, "grid")["card"]
    assert repeated == card, "Repeated exports must agree"
    same_drill = build_state(data, DEFAULTS | {"opening": "A", "finish": "B"}, "grid")["card"]
    assert same_drill.splitlines()[0] == card.splitlines()[0]
    assert read_schedule(same_drill) == schedule, "The same drill and seed must retain its assignments"
    synthetic = build_state(data, DEFAULTS, "synthetic")["card"]
    assert synthetic.splitlines()[0].startswith("SYNTHETIC DEMO — fictional rounds | ")
    assert read_schedule(synthetic) == schedule
    held = build_state(data, DEFAULTS | {"opponent": "Leviatán Esports"}, "grid")
    assert held["card"] is None, "Held drills must remain unavailable for export"
    print("Seed, five pairs, ten assignments, round records, and held exports verified.")


if __name__ == "__main__":
    main()
