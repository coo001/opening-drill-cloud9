#!/usr/bin/env python3
"""Verify the checked-in offline artifact against local aggregates and its public field set."""

import argparse
from itertools import product
import json
from pathlib import Path
import re

from export_preview import build_preview, render_preview
from serve import HERE, build_state
from state import DEFAULTS, FILTERS

OUTCOME_FIELDS = {
    "rounds", "series", "wins", "plants_by_050", "first_kill_attack", "first_kill_defense", "first_kill_unknown",
}
OFFER_FIELDS = {"rounds", "series", "wins", "plants_by_050"}
DISPLAY_FIELDS = {
    "finding", "periods", "cloud9", "opponents", "outcomes", "casts", "decisions", "maps",
    "predictability", "bootstrap", "draws", "c_contact_to_c", "away_contact_to_c", "c_gap_pp",
    "attack_rounds", "attack_series", "blind_hits", "contact_cue_hits", "same_zone_hits",
    "cue_minus_blind_pp", "c_gap", "gain", "interval_95_pp", "valid_draws", "decision",
    "focus", "card", "hold_options", "opponent_rounds", "selected", "reason", "tied_routes", "warnings",
    "opening", "site", "opponent_route", "plant_clock_unknown", "attackers", "team", "title", "detail",
    "label", "origin_filter", "origins", "zone", "contact", "plants", "routes", "away_contacts",
    "contacts", "c_after_away", "known_plants_after_away",
    "home_to_site", "away_to_site", "away_to_other_site", "away_without_plant",
} | OUTCOME_FIELDS | set().union(*FILTERS.values()) | {"Cloud9"}

RAW_MARKERS = re.compile(
    r"\b(?:player_id|playerId|series_id|seriesId|round_id|roundId|character_id|"
    r"plant_clock_seconds|validation_cases|dataset_commit)\b|\.jsonl|\.zst|"
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


def check_fields(data):
    if isinstance(data, dict):
        assert set(data) <= DISPLAY_FIELDS, set(data) - DISPLAY_FIELDS
        for value in data.values():
            check_fields(value)
    elif isinstance(data, list):
        for value in data:
            check_fields(value)
    elif isinstance(data, str):
        assert not RAW_MARKERS.search(data), data


def check_state(preview, expected, filters):
    period = preview["periods"][filters["period"]]
    opponent = filters["opponent"]
    sample = period["opponents"][opponent]
    selected = sample["decisions"][filters["opening"]]
    assert selected["focus"] in ("A", "B", "C"), filters
    assert selected["card"] == expected["card"], filters
    assert selected["hold_options"] == expected["hold_options"], filters
    assert selected["opponent_rounds"] == expected["opponent_rounds"], filters
    assert sum(len(row["decisions"]) for row in period["opponents"].values()) == 12
    decision, actual = selected["decision"], expected["decision"]
    for key in ("selected", "reason", "warnings"):
        assert decision[key] == actual[key], (filters, key)
    route_fields = OFFER_FIELDS | {"site", "opening"}
    assert decision["tied_routes"] == [
        {key: route[key] for key in route_fields} for route in actual["tied_routes"]
    ], filters
    if decision["selected"]:
        raw = actual["opponent_route"]
        route = decision["opponent_route"]
        assert {key: value for key, value in route.items() if key != "attackers"} == {
            key: raw[key] for key in OFFER_FIELDS | {"plant_clock_unknown"}
        }, filters
        assert route["attackers"] == [
            {key: row[key] for key in OFFER_FIELDS | {"team"}} for row in raw["attackers"]
        ], filters

    if filters["source"] == "cloud9":
        mapped = period["cloud9"]
    else:
        origin = filters["origin"] if opponent == "NRG" else "any"
        mapped = sample["maps"][origin]
    for key in ("label", "rounds", "series", "routes", "origins", "origin_filter"):
        assert mapped[key] == expected["map"][key], (filters, key)
    for key in ("plants", "contact"):
        assert all(value == expected["map"][key][zone] for zone, value in mapped[key].items()), (filters, key)

    focus = selected["focus"] if filters["finish"] == "auto" else filters["finish"]
    assert focus == expected["focus"], filters
    for kind, counts in period["outcomes"][focus].items():
        assert counts == {key: expected["cloud9_outcomes"][kind][key] for key in OUTCOME_FIELDS}, filters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    if not args.results.is_absolute():
        parser.error("--results requires an absolute path")
    data = json.loads(args.results.read_text(encoding="utf-8"))
    page = (HERE / "public" / "index.html").read_text(encoding="utf-8")
    preview = json.loads(page.split('id="opening-drill-data" type="application/json">', 1)[1].split("</script>", 1)[0])
    assert render_preview(build_preview(data)) == page, "Rebuild the checked-in page from the current sources"
    check_fields(preview)
    for values in product(*(FILTERS[key] for key in DEFAULTS)):
        filters = dict(zip(DEFAULTS, values))
        check_state(preview, build_state(data, filters, "grid"), filters)
    for team, row in preview["finding"]["predictability"].items():
        raw = data["attack_predictability"][team]
        assert all(value == raw[key] for key, value in row.items() if key != "bootstrap")
        for metric, fields in row["bootstrap"].items():
            assert all(value == raw["bootstrap"][metric][key] for key, value in fields.items())
    cloud9 = preview["finding"]["predictability"]["Cloud9"]
    assert (cloud9["c_contact_to_c"], cloud9["away_contact_to_c"], cloud9["c_gap_pp"]) == ([9, 10], [4, 27], 75.2)
    assert preview["finding"]["bootstrap"]["draws"] == data["bootstrap"]["draws"]
    for name, period in preview["periods"].items():
        raw_casts = build_state(data, DEFAULTS | {"period": name}, "grid")["cast_comparison"]
        assert len(period["casts"]) == len(raw_casts)
        for row, raw in zip(period["casts"], raw_casts, strict=True):
            assert all(value == raw[key] for key, value in row.items())

    # Representative nested feed fields must not leak even when present in the input.
    data["attack_predictability"]["Cloud9"]["player_id"] = "private-player"
    data["attack_predictability"]["Cloud9"]["bootstrap"]["c_gap"]["series_id"] = 2843069
    data["periods"]["all"]["cloud9"]["sites"]["C"]["home_to_site"]["first_damage"] = [4, 123, 456]
    assert build_preview(data) == preview
    print("Public field set, nested-field exclusion, and 1,152 filter tuples verified against the GRID app.")


if __name__ == "__main__":
    main()
