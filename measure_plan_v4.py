#!/usr/bin/env python3
"""Measure Lotus opening variation from the pinned local GRID checkout."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys

if sys.version_info < (3, 14):
    sys.exit("Python 3.14+ is required for compression.zstd.")

from measure_plan_v2 import C9, NRG, PILOT, measure_game, read_csv
from measure_plan_v3 import COMMIT, EARLY_SECONDS, LANES, PATCH, cast_case, lane, plant_site

SITES = ("A", "B", "C")
SITE_ZONES = dict(zip(SITES, LANES))
OPPONENTS = ("NRG", "Sentinels", "Leviatán Esports")
CUTS = (370, 650)
RADIUS_M = 20
# GRID game clock at the plant completion. Exactly 0:50 remaining qualifies.
PLANT_CLOCK_MIN = 50
PERIODS = ("all", "pre", "late")


def load_games(data):
    index = {row["series_id"]: row for row in read_csv(data / "val/series.csv")}
    games = [
        row for row in read_csv(data / "meta/games.csv")
        if row["title"] == "val" and row["map"] == "lotus" and row["patch"] == PATCH
        and row["finished"] == row["session_valid"] == "True"
        and index[row["series_id"]]["event"].startswith("VCT Americas - ")
    ]
    c9_games = [row for row in games if C9 in (row["team1_id"], row["team2_id"])]
    names = {}
    for row in c9_games:
        for team in ("team1", "team2"):
            if row[f"{team}_name"] in OPPONENTS:
                names[row[f"{team}_name"]] = row[f"{team}_id"]
    if names.get("NRG") != NRG or set(names) != set(OPPONENTS):
        raise ValueError("Expected the three named Cloud9 opponents in Lotus 11.00")
    teams = {C9, *names.values()}
    roster = defaultdict(set)
    for row in read_csv(data / "meta/rosters.csv"):
        if row["title"] == "val" and row["character_name"].lower() == "vyse":
            roster[row["series_id"], row["session"], row["game_id"]].add(row["team_id"])

    selected = []
    seen = set()
    for game in sorted(games, key=lambda row: (row["started_at"], row["series_id"])):
        if not teams.intersection((game["team1_id"], game["team2_id"])):
            continue
        key = tuple(game[field] for field in ("series_id", "session", "game_id"))
        if key in seen:
            raise ValueError("Duplicate valid map session")
        seen.add(key)
        bounds, rounds = measure_game(data, game, index[key[0]], roster[key])
        selected.append((game, bounds, rounds))
    if len({bounds for _, bounds, _ in selected}) != 1:
        raise ValueError("Expected one coordinate extent for Lotus 11.00")
    return selected, names


def contact(rnd, cuts):
    if rnd.first_damage and rnd.first_damage[0] < EARLY_SECONDS:
        return lane(rnd.first_damage[1], cuts)
    return "No early event"


def outcomes(rows):
    rounds = [rnd for _, rnd in rows]
    attack_kills = sum(rnd.first_kill == rnd.attack for rnd in rounds)
    defense_kills = sum(rnd.first_kill == rnd.defense for rnd in rounds)
    return {
        "rounds": len(rounds),
        "series": len({sid for sid, _ in rows}),
        "wins": sum(rnd.winner == rnd.attack for rnd in rounds),
        "plants_by_050": sum(rnd.plant_clock_seconds is not None and rnd.plant_clock_seconds >= PLANT_CLOCK_MIN
                             for rnd in rounds),
        "plant_clock_unknown": sum(rnd.plant_observed and rnd.plant_clock_seconds is None for rnd in rounds),
        "first_kill_attack": attack_kills,
        "first_kill_defense": defense_kills,
        "first_kill_unknown": len(rounds) - attack_kills - defense_kills,
    }


def profile(rows, cuts=CUTS, radius=RADIUS_M):
    by_zone = defaultdict(list)
    routes = defaultdict(list)
    plants = Counter()
    for sid, rnd in rows:
        zone = contact(rnd, cuts)
        site = plant_site(rnd, radius)
        by_zone[zone].append((sid, rnd))
        plants[site] += 1
        if zone in LANES and rnd.plant_seconds is not None and rnd.plant_seconds <= rnd.first_damage[0]:
            site = "Plant before or at contact"
        routes[zone, site].append((sid, rnd))

    candidates = {}
    for site, home in SITE_ZONES.items():
        away_zones = [zone for zone in LANES if zone != home]
        away = [entry for zone in away_zones for entry in by_zone[zone]]
        away_to_site = [entry for zone in away_zones for entry in routes[zone, site]]
        away_else = [
            entry for (zone, finish), entries in routes.items()
            if zone in away_zones and finish in SITES and finish != site for entry in entries
        ]
        away_no_plant = [entry for zone in away_zones for entry in routes[zone, "No plant event"]]
        candidates[site] = {
            "home_contacts": len(by_zone[home]),
            "away_contacts": len(away),
            "away_contacts_then_known_plant": len(away_to_site) + len(away_else),
            "home_to_site": outcomes(routes[home, site]),
            "away_to_site": outcomes(away_to_site),
            "away_to_other_site": outcomes(away_else),
            "away_without_plant": outcomes(away_no_plant),
            "away_unknown_or_out_of_order": len(away) - len(away_to_site) - len(away_else) - len(away_no_plant),
            "no_early_event_to_site": len(routes["No early event", site]),
            "routes_from": {zone: outcomes(routes[zone, site]) for zone in LANES},
        }
    return {
        "rounds": len(rows),
        "series": len({sid for sid, _ in rows}),
        "contact": {zone: len(by_zone[zone]) for zone in (*LANES, "Unknown", "No early event")},
        "plants": {site: plants[site] for site in (*SITES, "Unknown", "No plant event")},
        "sites": candidates,
    }


def accuracy(rows):
    """Leave an entire series out before estimating the blind and cue-based modes."""
    eligible = []
    for sid, rnd in rows:
        zone, site = contact(rnd, CUTS), plant_site(rnd)
        if zone in LANES and site in SITES and rnd.first_damage[0] < rnd.plant_seconds:
            eligible.append((sid, zone, site))

    def mode(sites):
        counts = Counter(sites)
        return min(counts, key=lambda site: (-counts[site], site)) if counts else None

    blind_hits = cue_hits = 0
    for sid in {sid for sid, _, _ in eligible}:
        training = [(zone, site) for series, zone, site in eligible if series != sid]
        blind = mode(site for _, site in training)
        by_zone = {z: mode(site for zone, site in training if zone == z) or blind for z in LANES}
        for series, zone, finish in eligible:
            if series == sid:
                blind_hits += finish == blind
                cue_hits += finish == by_zone[zone]
    return {
        "rounds": len(eligible), "series": len({sid for sid, _, _ in eligible}),
        "blind_hits": blind_hits, "contact_cue_hits": cue_hits,
    }


def aggregate(games, opponent_ids):
    pivot = next(game["started_at"] for game, _, _ in games if game["series_id"] == PILOT)
    scopes = {
        "all": games,
        "pre": [row for row in games if row[0]["started_at"] < pivot],
        "late": [row for row in games if row[0]["started_at"] >= pivot],
    }

    def team_rounds(scope, side, team):
        return [(game["series_id"], rnd) for game, _, rounds in scope
                for rnd in rounds if getattr(rnd, side) == team]

    full_own = team_rounds(games, "attack", C9)
    contexts = {}
    for name, entries in scopes.items():
        own = team_rounds(entries, "attack", C9)
        contexts[name] = {
            "cloud9": profile(own),
            "opponents": {name: profile(team_rounds(entries, "defense", tid))
                          for name, tid in opponent_ids.items()},
        }

    for period, entries in scopes.items():
        nrg_cast = defaultdict(list)
        for game, bounds, rounds in entries:
            for rnd in rounds:
                if rnd.defense != NRG:
                    continue
                case = cast_case(rnd, bounds)
                for group, cases in (
                    ("c", ("C only", "C and B")),
                    ("b", ("B only", "C and B")),
                    ("without_c", ("B only", "other origin", "event without origin", "no event")),
                ):
                    if case in cases:
                        nrg_cast[group].append((game["series_id"], rnd))
        contexts[period]["nrg_cast"] = {
            name: profile(nrg_cast[name]) for name in ("c", "b", "without_c")
        }
    without_match = [row for row in games if row[0]["series_id"] != PILOT]
    return {
        "dataset_commit": COMMIT, "patch": PATCH, "map": "Lotus",
        "series": len({game["series_id"] for game, _, _ in games}),
        "maps": len(games), "rounds": sum(len(rounds) for _, _, rounds in games),
        "periods": contexts, "cue_accuracy": accuracy(full_own),
        "cloud9_plant_clock_check": {
            "observed": sum(rnd.plant_observed for _, rnd in full_own),
            "with_clock": sum(rnd.plant_clock_seconds is not None for _, rnd in full_own),
            "classification_differs_from_elapsed": sum(
                (rnd.plant_clock_seconds >= PLANT_CLOCK_MIN) != (rnd.plant_seconds <= 50)
                for _, rnd in full_own if rnd.plant_clock_seconds is not None
            ),
        },
        "cloud9_without_nrg_match": profile([row for row in full_own if row[0] != PILOT]),
        "cloud9_sensitivity": {
            "wide_outer": profile(full_own, (410, 610)),
            "narrow_outer": profile(full_own, (330, 690)),
            "radius_15m": profile(full_own, radius=15),
        },
        "nrg_without_direct_match": profile(team_rounds(without_match, "defense", NRG)),
    }


def select_drill(own, opponent, opening="Any"):
    """Rank by Cloud9's historical gap, then find a lightly practiced supported opener."""
    ranked = []
    candidates = {}
    for site, home in SITE_ZONES.items():
        self_site = own["sites"][site]
        evidence = opponent["sites"][site]
        local = self_site["home_to_site"]
        away = self_site["away_to_site"]
        home_n, away_n = self_site["home_contacts"], self_site["away_contacts"]
        gap = Fraction(local["rounds"], home_n) - Fraction(away["rounds"], away_n) if home_n and away_n else None
        evidence_by_zone = {zone: route["series"] for zone, route in evidence["routes_from"].items() if zone != home}
        openers = [
            zone for zone, series in evidence_by_zone.items()
            if series >= 2 and (opening == "Any" or opening == zone)
        ]
        enough_cloud9 = home_n >= 5 and away_n >= 5 and local["series"] >= 2
        if not enough_cloud9:
            status = "Thin Cloud9 baseline"
        elif gap is None or gap <= 0:
            status = "No positive gap"
        elif not openers:
            status = "No repeated opponent route"
        else:
            status = "Eligible"
            for zone in openers:
                rank = (gap, -self_site["routes_from"][zone]["rounds"], evidence_by_zone[zone])
                ranked.append((rank, site, zone))
        candidates[site] = {
            "home_rate": [local["rounds"], home_n], "away_rate": [away["rounds"], away_n],
            "gap_pp": round(float(gap) * 100, 1) if gap is not None else None,
            "opponent_support_by_zone": evidence_by_zone, "status": status,
        }
    ranked.sort(reverse=True)
    if not ranked:
        return {"selected": None, "reason": "No eligible route", "candidates": candidates}
    rank, site, zone = ranked[0]
    if len(ranked) > 1 and rank == ranked[1][0]:
        return {"selected": None, "reason": "Routes tied; coach chooses", "candidates": candidates}
    return {"selected": {"site": site, "opening": zone}, "reason": "", "candidates": candidates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Absolute path to the pinned GRID checkout")
    args = parser.parse_args()
    if not args.data.is_absolute():
        parser.error("--data requires an absolute path")
    revision = subprocess.check_output(["git", "-C", str(args.data), "rev-parse", "HEAD"], text=True).strip()
    if revision != COMMIT:
        parser.error(f"expected GRID commit {COMMIT}, found {revision}")
    result = aggregate(*load_games(args.data))
    result["decisions"] = {
        period: {
            opponent: {zone: select_drill(context["cloud9"], evidence, zone)
                       for zone in ("Any", *LANES)}
            for opponent, evidence in context["opponents"].items()
        }
        for period, context in result["periods"].items()
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
