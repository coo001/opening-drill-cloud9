#!/usr/bin/env python3
"""Assemble the offline app from display aggregates and the shared browser assets."""

import argparse
import json
from pathlib import Path
import re

from measure_plan_v4 import LANES, OPPONENTS, PERIODS, SITES
from measure_plan_v6 import COMMIT
from serve import HERE, build_state, render_page
from state import DEFAULTS, FILTERS


def pick(row, *keys):
    return {key: row[key] for key in keys}


def finding_for(state):
    teams = {}
    for name in ("Cloud9", *OPPONENTS):
        row = state["predictability"][name]
        teams[name] = pick(
            row, "c_contact_to_c", "away_contact_to_c", "c_gap_pp", "attack_rounds", "attack_series",
            "blind_hits", "contact_cue_hits", "same_zone_hits", "rounds", "cue_minus_blind_pp",
        )
        teams[name]["bootstrap"] = {
            "c_gap": pick(row["bootstrap"]["c_gap"], "interval_95_pp", "valid_draws"),
            "gain": pick(row["bootstrap"]["gain"], "interval_95_pp"),
        }
    return {"predictability": teams, "bootstrap": pick(state["bootstrap"], "draws")}


def decision_for_display(state):
    decision = state["decision"]
    route_fields = ("rounds", "series", "wins", "plants_by_050")
    shown = {
        "selected": pick(decision["selected"], "opening", "site") if decision["selected"] else None,
        "reason": decision["reason"],
        "tied_routes": [pick(row, "opening", "site", *route_fields) for row in decision["tied_routes"]],
        "warnings": [pick(row, "title", "detail") for row in decision["warnings"]],
    }
    if shown["selected"]:
        route = decision["opponent_route"]
        shown["opponent_route"] = pick(route, *route_fields, "plant_clock_unknown")
        shown["opponent_route"]["attackers"] = [
            pick(row, "team", *route_fields) for row in route["attackers"]
        ]
    return {
        "decision": shown,
        "focus": state["focus"],
        "card": state["card"],
        "hold_options": [pick(row, "site", "opening", "series", "rounds") for row in state["hold_options"]],
        "opponent_rounds": state["opponent_rounds"],
    }


def map_for_display(state):
    data = state["map"]
    return pick(data, "label", "rounds", "series", "origin_filter") | {
        "origins": [pick(row, "zone", "rounds") for row in data["origins"]],
        "contact": pick(data["contact"], *LANES),
        "plants": pick(data["plants"], *SITES),
        "routes": {site: pick(data["routes"][site], *LANES) for site in SITES},
    }


def outcomes_for_display(state):
    counts = ("rounds", "series", "wins", "plants_by_050", "first_kill_attack", "first_kill_defense", "first_kill_unknown")
    return {
        group: pick(state["cloud9_outcomes"][group], *counts)
        for group in ("home_to_site", "away_to_site", "away_to_other_site", "away_without_plant")
    }


def build_preview(data):
    if (data.get("version"), data.get("dataset_commit"), data.get("map"), data.get("patch")) != (
        6, COMMIT, "Lotus", "11.00",
    ):
        raise ValueError("Expected v6 Lotus 11.00 aggregates from the pinned GRID checkout.")

    def state(**filters):
        return build_state(data, DEFAULTS | filters, "grid")

    periods = {}
    for period in PERIODS:
        periods[period] = {
            "cloud9": map_for_display(state(period=period)),
            "opponents": {
                opponent: {
                    "decisions": {
                        opening: decision_for_display(state(period=period, opponent=opponent, opening=opening))
                        for opening in FILTERS["opening"]
                    },
                    "maps": {
                        origin: map_for_display(state(period=period, opponent=opponent, source="opponent", origin=origin))
                        for origin in (FILTERS["origin"] if opponent == "NRG" else ("any",))
                    },
                } for opponent in OPPONENTS
            },
            "outcomes": {site: outcomes_for_display(state(period=period, finish=site)) for site in SITES},
            "casts": [
                pick(row, "label", "rounds", "away_contacts", "contacts", "c_after_away", "known_plants_after_away")
                for row in state(period=period)["cast_comparison"]
            ],
        }
    return {"finding": finding_for(state()), "periods": periods}


def render_preview(preview):
    style = (HERE / "style.css").read_text(encoding="utf-8")
    flow = (HERE / "flow.js").read_text(encoding="utf-8")
    app = (HERE / "app.js").read_text(encoding="utf-8")
    import_line, app = app.split("\n", 1)
    if import_line != 'import { drawFlow, renderFlow, zones } from "./flow.js";':
        raise ValueError("Update the standalone bundler after changing the shared module imports.")
    flow = re.sub(r"^export (?=const |function )", "", flow, flags=re.MULTILINE)
    js = f"{flow}\n{app}"
    # Escape HTML delimiters in the JSON so the script element can only end at our closing tag.
    payload = json.dumps(preview, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    page = render_page().replace('<link rel="stylesheet" href="style.css">', f"<style>\n{style}</style>")
    page = page.replace('  <script type="module" src="app.js"></script>\n', "")
    page = page.replace('href="./"', 'href="index.html"').replace("Local GRID sample", "GRID match aggregates")
    return page.replace("</body>", f'<script id="opening-drill-data" type="application/json">{payload}</script>\n'
                        f'<script type="module">\n{js}</script>\n</body>')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not args.results.is_absolute() or not args.output.is_absolute():
        parser.error("Use absolute paths for --results and --output.")
    data = json.loads(args.results.read_text(encoding="utf-8"))
    page = render_preview(build_preview(data))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")
    print(f"Wrote standalone GRID aggregate app ({len(page.encode()):,} bytes).")


if __name__ == "__main__":
    main()
