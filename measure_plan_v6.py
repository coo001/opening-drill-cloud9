#!/usr/bin/env python3
"""Compare four Lotus attacks and reproduce Opening Drill v6 aggregates."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
from random import Random
from statistics import quantiles
import subprocess

from measure_plan_v4 import (
    C9, COMMIT, CUTS, LANES, NRG, PERIODS, PILOT, SITES, SITE_ZONES,
    aggregate, contact, load_games, plant_site, profile,
)

BOOTSTRAP_DRAWS = 2_000
BOOTSTRAP_SEED = 20261203


def accuracy(rows):
    """Score both trained rules and the same-zone rule on identical held-out rounds."""
    folds = defaultdict(list)
    for sid, rnd in rows:
        zone, site = contact(rnd, CUTS), plant_site(rnd)
        if zone in LANES and site in SITES and rnd.first_damage[0] < rnd.plant_seconds:
            folds[sid].append((zone, site))

    def mode(counts):
        return min(counts, key=lambda site: (-counts[site], site)) if counts else None

    hits = {}
    for held_out, testing in folds.items():
        training = [route for sid, routes in folds.items() if sid != held_out for route in routes]
        blind = mode(Counter(site for _, site in training))
        by_zone = {
            zone: mode(Counter(site for start, site in training if start == zone)) or blind
            for zone in LANES
        }
        hits[held_out] = (
            sum(site == blind for _, site in testing),
            sum(site == by_zone[zone] for zone, site in testing),
            sum(zone == SITE_ZONES[site] for zone, site in testing),
            len(testing),
        )

    blind_hits, cue_hits, same_zone_hits, n = map(sum, zip(*hits.values())) if hits else (0, 0, 0, 0)
    return {
        "rounds": n, "series": len(folds), "attack_rounds": len(rows),
        "attack_series": len({sid for sid, _ in rows}),
        "blind_hits": blind_hits, "contact_cue_hits": cue_hits, "same_zone_hits": same_zone_hits,
        "cue_minus_blind_pp": round(100 * (cue_hits - blind_hits) / n, 1) if n else None,
        "cue_minus_same_zone_pp": round(100 * (cue_hits - same_zone_hits) / n, 1) if n else None,
    }, hits


def bootstrap(rows, hits, rng):
    """Resample whole series, retaining their original out-of-fold scores."""
    by_series = defaultdict(list)
    for sid, rnd in rows:
        by_series[sid].append((sid, rnd))
    clusters = []
    for sid, series in sorted(by_series.items()):
        blind, cue, _, scored = hits.get(sid, (0, 0, 0, 0))
        history = profile(series)["sites"]["C"]
        clusters.append((
            cue - blind, scored, history["home_to_site"]["rounds"], history["home_contacts"],
            history["away_to_site"]["rounds"], history["away_contacts"],
        ))

    gains, c_gaps = [], []
    for _ in range(BOOTSTRAP_DRAWS if clusters else 0):
        gain, scored, local, local_n, away, away_n = map(sum, zip(*rng.choices(clusters, k=len(clusters))))
        if scored:
            gains.append(100 * gain / scored)
        if local_n and away_n:
            c_gaps.append(100 * (local / local_n - away / away_n))

    def interval(values):
        bounds = quantiles(values, n=40, method="inclusive") if len(values) >= 2 else []
        return {
            "interval_95_pp": [round(bounds[0], 1), round(bounds[-1], 1)] if bounds else None,
            "valid_draws": len(values),
        }

    return {"gain": interval(gains), "c_gap": interval(c_gaps)}


def select_drill(own, defense, opening):
    """Rank eligible routes by Cloud9 gap, then opponent series and rounds."""
    ranked, candidates = [], {}
    for site, home in SITE_ZONES.items():
        baseline = own["sites"][site]
        local = baseline["home_to_site"]
        home_n, away_n = baseline["home_contacts"], baseline["away_contacts"]
        home_plants, away_plants = local["rounds"], baseline["away_to_site"]["rounds"]
        gap = Fraction(home_plants, home_n) - Fraction(away_plants, away_n) if home_n and away_n else None
        routes = {zone: sample for zone, sample in defense["sites"][site]["routes_from"].items() if zone != home}
        openers = [zone for zone, sample in routes.items() if sample["series"] >= 2 and opening in ("Any", zone)]
        if home_n < 5 or away_n < 5 or local["series"] < 2:
            status = "Thin Cloud9 baseline"
        elif gap <= 0:
            status = "No positive gap"
        elif not openers:
            status = "No repeated opponent route"
        else:
            status = "Eligible"
            for zone in openers:
                sample = routes[zone]
                ranked.append(((gap, sample["series"], sample["rounds"]), site, zone))
        candidates[site] = {
            "home_rate": [home_plants, home_n], "away_rate": [away_plants, away_n],
            "gap_pp": round(100 * float(gap), 1) if gap is not None else None,
            "opponent_support_by_zone": {zone: sample["series"] for zone, sample in routes.items()},
            "status": status,
        }

    decision = {"selected": None, "reason": "", "candidates": candidates, "tied_routes": []}
    if not ranked:
        qualifying = [c for c in candidates.values() if c["status"] == "No repeated opponent route"]
        if qualifying:
            support = max((series for c in qualifying for zone, series in c["opponent_support_by_zone"].items()
                           if opening in ("Any", zone)), default=0)
            decision["reason"] = f"Eligible Cloud9 finishes have at most {support} opponent series per away route (need 2)."
        elif all(c["status"] == "Thin Cloud9 baseline" for c in candidates.values()):
            decision["reason"] = (
                f"The Cloud9 baseline is too thin ({own['rounds']} attack rounds across {own['series']} series). "
                "A finish needs at least 5 contacts in each group and local plants in at least 2 series."
            )
        else:
            decision["reason"] = "No Cloud9 finish meets both the sample thresholds and a positive local–away gap."
        return decision

    best = max(rank for rank, _, _ in ranked)
    winners = [{"site": site, "opening": zone} for rank, site, zone in ranked if rank == best]
    if len(winners) == 1:
        decision["selected"] = winners[0]
    else:
        decision["reason"] = "The top openings have equal opponent support. Review both routes before choosing a drill."
        decision["tied_routes"] = [
            {**route, **defense["sites"][route["site"]]["routes_from"][route["opening"]]}
            for route in winners
        ]
    return decision


def decision_for(data, period, opponent, opening):
    context = data["periods"][period]
    own, defense = context["cloud9"], context["opponents"][opponent]
    decision = select_drill(own, defense, opening)
    decision["warnings"] = []
    if not decision["selected"]:
        return decision

    zone, site = (decision["selected"][key] for key in ("opening", "site"))
    routes = defense["sites"][site]["routes_from"]
    current = routes[zone]
    decision["opponent_route"] = {
        **current,
        "attackers": context["attacker_outcomes"][opponent][site][zone],
    }
    if opponent == "NRG":
        filtered = data["without_cloud9_nrg_series"][period]
        without_direct = select_drill(filtered["cloud9"], filtered["nrg"], opening)["selected"]
        if without_direct != decision["selected"]:
            support = filtered["nrg"]["sites"][site]["routes_from"][zone]["series"]
            result = ("The drill then goes on hold." if without_direct is None else
                      f"The drill then switches to {without_direct['opening']} → {without_direct['site']}.")
            decision["warnings"].append({
                "title": "Head-to-head sensitive",
                "detail": f"{zone} → {site} has {current['series']} supporting series, and {support} "
                          f"when Cloud9–NRG series are removed from both samples. {result}",
            })

    return decision


def build_results(games, opponent_ids):
    data = aggregate(games, opponent_ids)
    data["version"] = 6
    data["bootstrap"] = {"draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED}
    team_ids = {"Cloud9": C9, **opponent_ids}
    labels = {
        game[f"{key}_id"]: game[f"{key}_name"]
        for game, _, _ in games for key in ("team1", "team2")
    } | {team_id: name for name, team_id in team_ids.items()}
    attack = defaultdict(list)
    for game, _, rounds in games:
        for rnd in rounds:
            attack[rnd.attack].append((game["series_id"], rnd))
    rng = Random(BOOTSTRAP_SEED)
    data["attack_predictability"] = {}
    for team, team_id in team_ids.items():
        rows = attack[team_id]
        history = profile(rows)["sites"]["C"]
        point, hits = accuracy(rows)
        local, local_n = history["home_to_site"]["rounds"], history["home_contacts"]
        away, away_n = history["away_to_site"]["rounds"], history["away_contacts"]
        data["attack_predictability"][team] = {
            **point,
            "c_contact_to_c": [local, local_n],
            "away_contact_to_c": [away, away_n],
            "c_gap_pp": round(100 * (local / local_n - away / away_n), 1) if local_n and away_n else None,
            "bootstrap": bootstrap(rows, hits, rng),
        }

    pivot = next(game["started_at"] for game, _, _ in games if game["series_id"] == PILOT)
    direct = {
        game["series_id"] for game, _, _ in games if {game["team1_id"], game["team2_id"]} == {C9, NRG}
    }
    data["without_cloud9_nrg_series"] = {}
    team_to_opponent = {team_id: name for name, team_id in opponent_ids.items()}
    for period in PERIODS:
        versus = {name: defaultdict(list) for name in opponent_ids}
        c9_without_direct, nrg_without_direct = [], []
        for game, _, rounds in games:
            before = game["started_at"] < pivot
            if (period == "pre" and not before) or (period == "late" and before):
                continue
            sid = game["series_id"]
            for rnd in rounds:
                opponent = team_to_opponent.get(rnd.defense)
                if opponent:
                    versus[opponent][rnd.attack].append((sid, rnd))
                if sid not in direct:
                    if rnd.attack == C9:
                        c9_without_direct.append((sid, rnd))
                    if rnd.defense == NRG:
                        nrg_without_direct.append((sid, rnd))

        data["without_cloud9_nrg_series"][period] = {
            "cloud9": profile(c9_without_direct), "nrg": profile(nrg_without_direct),
        }
        splits = data["periods"][period]["attacker_outcomes"] = {}
        for opponent, attackers in versus.items():
            splits[opponent] = {site: {zone: [] for zone in LANES} for site in SITES}
            for team_id in sorted(attackers, key=labels.__getitem__):
                for site, entry in profile(attackers[team_id])["sites"].items():
                    for zone, route in entry["routes_from"].items():
                        if route["rounds"]:
                            label = labels[team_id]
                            splits[opponent][site][zone].append({"team": "MIBR" if label == "MIBR (1)" else label, **route})

    data["decisions"] = {
        period: {
            team: {zone: decision_for(data, period, team, zone) for zone in ("Any", *LANES)}
            for team in opponent_ids
        }
        for period in PERIODS
    }
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Absolute path to the pinned GRID checkout")
    args = parser.parse_args()
    if not args.data.is_absolute():
        parser.error("--data requires an absolute path")
    revision = subprocess.check_output(["git", "-C", str(args.data), "rev-parse", "HEAD"], text=True).strip()
    if revision != COMMIT:
        parser.error(f"expected GRID commit {COMMIT}, found {revision}")
    print(json.dumps(build_results(*load_games(args.data)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
