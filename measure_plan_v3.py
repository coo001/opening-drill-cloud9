#!/usr/bin/env python3
"""Reproduce Opening Drill v3. Emits aggregates only; no per-round records."""

import argparse
from collections import Counter
import json
import math
from fractions import Fraction
from pathlib import Path
from statistics import median
import subprocess
import sys

if sys.version_info < (3, 14):
    sys.exit("Python 3.14+ is required for compression.zstd. Try /opt/homebrew/bin/python3.14 --version.")

from measure_plan_v2 import C9, C_SIDE_CELL, NRG, PILOT, SECOND_CAST_CELL
from measure_plan_v2 import grid_cell, measure_game, selected_games

COMMIT = "af2355877299e99b27e247951415e6fb5a40fc82"
PATCH = "11.00"
EARLY_SECONDS = 20
LANES = ("A", "B/Mid", "C")
# Lotus landmark reference points in the v2 1024px coordinate system.
SITE_ANCHORS = {"A": (875, 369), "B": (515, 470), "C": (151, 448)}
CASE_LABELS = ("C only", "B only", "C and B", "other origin", "event without origin", "no event")


def map_pixels(point):
    x, y = point
    return 1024 * (0.454789 + 0.000072 * y), 1024 * (0.917752 - 0.000072 * x)


def lane(point, cuts):
    if point is None:
        return "Unknown"
    u, _ = map_pixels(point)
    c_edge, a_edge = cuts
    if u < c_edge:
        return "C"
    return "B/Mid" if u < a_edge else "A"


def plant_site(rnd, radius_m=20):
    if not rnd.plant_observed:
        return "No plant event"
    if rnd.plant_location is None:
        return "Unknown"
    point = map_pixels(rnd.plant_location)
    distance, name = min((math.dist(point, anchor), name) for name, anchor in SITE_ANCHORS.items())
    return name if distance <= radius_m * 100 * 0.000072 * 1024 else "Unknown"


def cast_case(rnd, bounds):
    cells = {grid_cell(point, bounds[0]) for point, _ in rnd.casts}
    c, b = C_SIDE_CELL in cells, SECOND_CAST_CELL in cells
    if c and b:
        return "C and B"
    if c:
        return "C only"
    if b:
        return "B only"
    if cells:
        return "other origin"
    return "event without origin" if rnd.buy_cast_events else "no event"


def counts(values, labels):
    tally = Counter(values)
    return {label: tally[label] for label in labels}


def describe(rows, cuts=(370, 650), plant_radius=20):
    damages, kills, plants = [], [], []
    damage_to_plant = {name: Counter() for name in (*LANES, "Unknown", "No early event")}
    for _, _, rnd in rows:
        damage = "No early event"
        if rnd.first_damage and rnd.first_damage[0] < EARLY_SECONDS:
            damage = lane(rnd.first_damage[1], cuts)
        damages.append(damage)
        kills.append(
            lane(rnd.first_kill_location, cuts) if rnd.first_kill else "No kill event"
        )
        plant = plant_site(rnd, plant_radius)
        plants.append(plant)
        transition = plant
        if (rnd.plant_seconds is not None and damage in LANES
                and rnd.plant_seconds <= rnd.first_damage[0]):
            transition = "Plant before or at contact"
        damage_to_plant[damage][transition] += 1
    rounds = [rnd for _, _, rnd in rows]
    return {
        "series": len({sid for sid, _, _ in rows}),
        "rounds": len(rows),
        "early_first_damage": counts(damages, (*LANES, "Unknown", "No early event")),
        "first_kill_location": counts(kills, (*LANES, "Unknown", "No kill event")),
        "early_first_kill_rounds": sum(
            rnd.first_kill_seconds is not None and rnd.first_kill_seconds < EARLY_SECONDS for rnd in rounds
        ),
        "first_kill_attack": sum(rnd.first_kill == rnd.attack for rnd in rounds),
        "plant_site": counts(plants, ("A", "B", "C", "Unknown", "No plant event")),
        "attack_wins": sum(rnd.winner == rnd.attack for rnd in rounds),
        "early_damage_to_plant": {
            name: counts(tally.elements(), ("A", "B", "C", "Unknown", "No plant event", "Plant before or at contact"))
            for name, tally in damage_to_plant.items()
        },
    }


def timing(rows):
    gaps = [gap for _, _, rnd in rows for _, gap in rnd.casts]
    cases = Counter(cast_case(rnd, bounds) for _, bounds, rnd in rows)
    return {
        "rounds": len(rows), "series": len({sid for sid, _, _ in rows}),
        "C origin rounds": cases["C only"] + cases["C and B"],
        "B origin rounds": cases["B only"] + cases["C and B"],
        "located cast events": len(gaps),
        "median_gap_ms": median(gaps) if gaps else None,
        "cast_events_at_most_500ms": sum(gap <= 500 for gap in gaps),
    }


def select(rows, cases):
    return [row for row in rows if cast_case(row[2], row[1]) in cases]


def origin_cells(rows):
    totals = Counter()
    for _, bounds, rnd in rows:
        totals.update({grid_cell(point, bounds[0]) for point, _ in rnd.casts})
    return {f"{i},{j}": count for (i, j), count in sorted(totals.items())}


def contact_summary(result):
    damage = result["early_first_damage"]
    plant = result["plant_site"]
    return {
        "rounds": result["rounds"], "series": result["series"],
        "known_early_contacts": sum(damage[name] for name in LANES),
        "A_contacts": damage["A"], "B_Mid_contacts": damage["B/Mid"], "C_contacts": damage["C"],
        "known_plants": sum(plant[name] for name in ("A", "B", "C")),
        "A_plants": plant["A"], "B_plants": plant["B"], "C_plants": plant["C"],
    }


def route_summary(result, site):
    opening = "B/Mid" if site == "B" else site
    damage = result["early_first_damage"]
    transitions = result["early_damage_to_plant"]
    off_site = [name for name in LANES if name != opening]
    return {
        "off_site_early_contacts": sum(damage[name] for name in off_site),
        "known_early_contacts": sum(damage[name] for name in LANES),
        "off_site_contact_then_plant_here": sum(transitions[name][site] for name in off_site),
        "off_site_contact_then_known_plant": sum(
            transitions[name][plant] for name in off_site for plant in ("A", "B", "C")
        ),
        "here_contact_then_plant_here": transitions[opening][site],
        "here_early_contacts": damage[opening],
    }


def drill_options(nrg_by_site, c9_summary, cuts=(370, 650), radius=20):
    options = []
    for site, rows in nrg_by_site.items():
        opponent = route_summary(describe(rows, cuts, radius), site)
        self_scout = route_summary(c9_summary, site)
        repeat_series = sum(
            route_summary(describe([r for r in rows if r[0] == sid], cuts, radius), site)[
                "off_site_contact_then_plant_here"
            ] > 0
            for sid in {sid for sid, _, _ in rows}
        )
        same_n = self_scout["here_early_contacts"]
        off_n = self_scout["off_site_early_contacts"]
        difference = (
            Fraction(self_scout["here_contact_then_plant_here"], same_n)
            - Fraction(self_scout["off_site_contact_then_plant_here"], off_n)
        ) if same_n and off_n else None
        eligible = (
            opponent["off_site_early_contacts"] * 2 > opponent["known_early_contacts"]
            and repeat_series >= 2 and difference is not None and difference > 0
        )
        options.append((eligible, difference, {
            "site": site, "opponent": opponent, "self_scout": self_scout,
            "opponent_off_site_to_plant_support_series": repeat_series,
            "self_scout_gap_pp": round(float(difference) * 100, 1) if difference is not None else None,
            "eligible": eligible,
        }))
    # Sort on exact fractions; preserve equal scores as a coach choice.
    ranked = sorted(options, key=lambda option: (option[0], option[1] or Fraction(0)), reverse=True)
    leader, gap, option = ranked[0]
    tied = sum(eligible and difference == gap for eligible, difference, _ in ranked) > 1
    return {
        "first_drill": option["site"] if leader and not tied else None,
        "options": [option for _, _, option in ranked],
    }


def aggregate(games):
    nrg = [(game["series_id"], bounds, rnd) for game, bounds, rounds in games
           for rnd in rounds if rnd.defense == NRG]
    c9 = [(game["series_id"], bounds, rnd) for game, bounds, rounds in games
          for rnd in rounds if rnd.attack == C9]
    c_origin = select(nrg, ("C only", "C and B"))
    b_origin = select(nrg, ("B only", "C and B"))
    scenarios = {"C": c_origin, "B": b_origin}
    c9_all = describe(c9)
    c9_without_match = describe([row for row in c9 if row[0] != PILOT])
    match = [row for row in c9 if row[0] == PILOT]
    c9_sids = list(dict.fromkeys(sid for sid, _, _ in c9))
    nrg_sids = list(dict.fromkeys(sid for sid, _, _ in nrg))
    split = nrg_sids.index(PILOT)
    pre, post = nrg_sids[:split], nrg_sids[split + 1:]
    return {
        "dataset_commit": COMMIT, "patch": PATCH, "series": len(games),
        "all_rounds": sum(len(rounds) for _, _, rounds in games),
        "nrg_defense": describe(nrg),
        "drill_selection": drill_options(scenarios, c9_all),
        "drill_selection_without_head_to_head": drill_options(
            {site: [row for row in rows if row[0] != PILOT] for site, rows in scenarios.items()},
            c9_without_match,
        ),
        "same_round_routes": {
            "NRG C origin, C finish": route_summary(describe(c_origin), "C"),
            "NRG B origin, B finish": route_summary(describe(b_origin), "B"),
            "NRG no C origin, C finish": route_summary(describe(select(nrg, ("B only", "other origin", "event without origin", "no event"))), "C"),
            "C9 attack, C finish": route_summary(c9_all, "C"),
            "C9 attack, B finish": route_summary(c9_all, "B"),
            "C9 attack excluding direct match, C finish": route_summary(c9_without_match, "C"),
            "Direct match C origin, C finish": route_summary(describe(select(match, ("C only", "C and B"))), "C"),
        },
        "c9_C_routes_by_series": {
            sid: route_summary(describe([row for row in c9 if row[0] == sid]), "C") for sid in c9_sids
        },
        "nrg_by_origin": {name: describe(select(nrg, (name,))) for name in CASE_LABELS},
        "nrg_C_origin": describe(c_origin), "nrg_B_origin": describe(b_origin),
        "nrg_without_C_origin": describe(select(nrg, tuple(n for n in CASE_LABELS if n not in ("C only", "C and B")))),
        "c9_attack": c9_all,
        "c9_attack_without_match": c9_without_match,
        "direct_match": describe(match),
        "direct_match_C_origin": describe(select(match, ("C only", "C and B"))),
        "nrg_by_series": {
            sid: {
                "timing": timing(rows), "origin_cells": origin_cells(rows),
                "C_origin_contact": contact_summary(describe([r for r in c_origin if r[0] == sid])),
                "B_origin_contact": contact_summary(describe([r for r in b_origin if r[0] == sid])),
                "C_origin_route_to_C": route_summary(describe([r for r in c_origin if r[0] == sid]), "C"),
            }
            for sid in nrg_sids
            if (rows := [row for row in nrg if row[0] == sid])
        },
        "nrg_periods": {
            name: {
                "timing": timing(period),
                "C_origin_contact": contact_summary(describe(select(period, ("C only", "C and B")))),
                "B_origin_contact": contact_summary(describe(select(period, ("B only", "C and B")))),
                "drill_selection_fixed_c9_baseline": drill_options(
                    {site: [row for row in rows if row[0] in sids] for site, rows in scenarios.items()},
                    c9_all,
                ),
            }
            for name, sids in (("pre", pre), ("pilot", [PILOT]), ("post", post), ("pilot_and_post", [PILOT, *post]))
            if (period := [row for row in nrg if row[0] in sids])
        },
        "nrg_C_origin_leave_one_series_out": {
            sid: contact_summary(describe([row for row in c_origin if row[0] != sid]))
            for sid in nrg_sids
        },
        "sensitivity": {
            name: {
                "nrg_C_origin": contact_summary(describe(c_origin, cuts, radius)),
                "nrg_B_origin": contact_summary(describe(b_origin, cuts, radius)),
                "c9_attack": contact_summary(describe(c9, cuts, radius)),
                "drill_selection": drill_options(scenarios, describe(c9, cuts, radius), cuts, radius),
            }
            for name, cuts, radius in (
                ("C_and_A_wider", (410, 610), 20),
                ("C_and_A_narrower", (330, 690), 20),
                ("plant_15m", (370, 650), 15),
            )
        },
        "nrg_C_origin_fast_only": contact_summary(describe([
            (sid, bounds, rnd) for sid, bounds, rnd in c_origin
            if any(grid_cell(point, bounds[0]) == C_SIDE_CELL and gap <= 500 for point, gap in rnd.casts)
        ])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Absolute path to the pinned GRID checkout")
    args = parser.parse_args()
    if not args.data.is_absolute():
        parser.error("--data requires an absolute path")
    try:
        revision = subprocess.check_output(
            ["git", "-C", str(args.data), "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        parser.error("--data must refer to the GRID git checkout and git must be available")
    if revision != COMMIT:
        parser.error(f"expected GRID commit {COMMIT}, found {revision}")
    games = []
    for game, index, vyse in selected_games(args.data):
        if game["patch"] != PATCH:
            continue
        bounds, rounds = measure_game(args.data, game, index, vyse)
        games.append((game, bounds, rounds))
    if len({bounds for _, bounds, _ in games}) != 1:
        raise ValueError("Expected one shared Lotus map extent across the selected games")
    print(json.dumps(aggregate(games), indent=2))


if __name__ == "__main__":
    main()
