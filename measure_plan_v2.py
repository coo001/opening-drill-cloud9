#!/usr/bin/env python3
"""Reproduce Opening Drill v2 aggregates from the local GRID checkout (Python 3.14+)."""

import argparse
from collections import Counter, defaultdict
from compression import zstd
import csv
from dataclasses import dataclass, field
from datetime import datetime
import json
import math
from pathlib import Path
import statistics

C9, NRG = "79", "97"
PILOT = "2843069"
CELL_CM = 1500
DENSITY_CM = 200
C_SIDE_CELL = (3, 1)
SECOND_CAST_CELL = (4, 3)
Point = tuple[float, float]


@dataclass
class Round:
    started: str
    released: str | None = None
    attack: str | None = None
    defense: str | None = None
    winner: str | None = None
    first_damage: tuple[float, Point | None] | None = None
    first_kill: str | None = None
    casts: list[tuple[Point, int]] = field(default_factory=list)
    buy_cast_events: int = 0
    samples: set[Point] = field(default_factory=set)
    first_kill_location: Point | None = None
    first_kill_seconds: float | None = None
    plant_location: Point | None = None
    plant_seconds: float | None = None
    plant_observed: bool = False
    plant_clock_seconds: int | None = None


def read_csv(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def read_zstd(path):
    with zstd.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            yield json.loads(line)


def xy(value):
    if value and all(isinstance(value.get(k), (float, int)) and math.isfinite(value[k]) for k in ("x", "y")):
        return value["x"], value["y"]
    return None


def in_bounds(point, bounds):
    return point is not None and all(lo <= v <= hi for v, lo, hi in zip(point, *bounds))


def grid_cell(point, origin, size=CELL_CM):
    return tuple(math.floor((v - lo) / size) for v, lo in zip(point, origin))


def elapsed(start, end):
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def selected_games(data):
    games = [
        row for row in read_csv(data / "meta/games.csv")
        if row["title"] == "val" and row["map"] == "lotus"
        and row["finished"] == row["session_valid"] == "True"
        and (
            (row["patch"] == "11.00" and {C9, NRG} & {row["team1_id"], row["team2_id"]})
            or {row["team1_id"], row["team2_id"]} == {C9, NRG}
        )
    ]
    series = {row["series_id"]: row for row in read_csv(data / "val/series.csv")}
    roster = defaultdict(set)
    for row in read_csv(data / "meta/rosters.csv"):
        if row["title"] == "val" and row["character_name"].lower() == "vyse":
            roster[row["series_id"], row["session"], row["game_id"]].add(row["team_id"])
    for game in sorted(games, key=lambda row: row["started_at"]):
        sid, session, gid = (game[key] for key in ("series_id", "session", "game_id"))
        yield game, series[sid], roster[sid, session, gid]


def measure_game(data, game, index, vyse):
    gid, wanted_session = game["game_id"], int(game["session"])
    trial = {
        row["grid_event_id"]: row for row in read_zstd(data / index["ability_supplement"])
        if row["game_id"] == gid and row["in_grid"] and row["grid_event_id"]
    } if index["ability_supplement"] else {}
    session, active_game = 0, None
    bounds = None
    rounds, seen = {}, set()
    current = None
    density_enabled = game["patch"] == "11.00"
    for envelope in read_zstd(data / index["file"]):
        stamp = envelope["occurredAt"]
        for event in envelope["events"]:
            kind = event["type"]
            if kind == "grid-started-feed":
                session += 1
                active_game = None
                current = None
            if session != wanted_session or event["id"] in seen:
                continue
            seen.add(event["id"])
            actor, target = event["actor"], event["target"]
            if kind == "series-started-game":
                active_game = target["id"]
                if active_game == gid:
                    limits = target["state"]["map"]["bounds"]
                    bounds = xy(limits["min"]), xy(limits["max"])
                continue
            if kind == "series-!started-game" and target["id"] == gid:
                active_game = current = None
                bounds = None
                rounds.clear()
                continue
            if active_game != gid:
                continue
            if kind == "game-started-round":
                current = target["id"]
                rounds[current] = Round(stamp)
                continue
            if kind == "game-!started-round":
                rounds.pop(target["id"], None)
                current = None
                continue
            if kind == "series-ended-game":
                active_game = current = None
                continue
            if current is None:
                continue
            item = rounds[current]
            if kind == "round-ended-freezetime" and actor["id"] == current and event["includesFullState"]:
                snapshot = next(g for g in event["seriesState"]["games"] if g["id"] == gid)
                ids = {team["side"]: team["id"] for team in snapshot["teams"]}
                item.released, item.attack, item.defense = stamp, ids.get("attacker"), ids.get("defender")
                if density_enabled:
                    item.samples.update(
                        point for team in snapshot["teams"] for player in team["players"]
                        if in_bounds(point := xy(player.get("position")), bounds)
                    )
            if kind == "round-!ended-freezetime":
                item.released = item.attack = item.defense = None
                item.first_damage = item.first_kill = None
                item.first_kill_location = item.first_kill_seconds = None
                item.plant_location = item.plant_seconds = None
                item.plant_observed = False
                item.plant_clock_seconds = None
            if kind == "game-ended-round" and target["id"] == current:
                winners = [team["id"] for team in target["state"]["teams"] if team.get("won")]
                if len(winners) == 1 and item.released and item.started <= item.released <= stamp:
                    item.winner = winners[0]
                current = None
                continue

            if kind not in {
                "player-used-ability", "player-damaged-player", "player-killed-player",
                "player-completed-plantBomb",
            }:
                continue
            a, b = actor.get("state") or {}, target.get("state") or {}
            if kind == "player-completed-plantBomb":
                if (item.released and stamp >= item.released and item.attack
                        and a.get("teamId") == item.attack and not item.plant_observed):
                    item.plant_observed = True
                    item.plant_seconds = elapsed(item.released, stamp)
                    for game_state in (event.get("seriesState") or {}).get("games", []):
                        if game_state["id"] == gid:
                            clock = game_state.get("clock") or {}
                            seconds = clock.get("currentSeconds")
                            if (clock.get("type") == "gameClock" and clock.get("ticksBackwards")
                                    and type(seconds) is int and 0 <= seconds <= 100):
                                item.plant_clock_seconds = seconds
                            break
                    point = xy(a.get("game", {}).get("position"))
                    item.plant_location = point if in_bounds(point, bounds) else None
                continue
            if kind == "player-used-ability":
                joined = trial.get(event["id"])
                valid = joined and joined["player_id"] == actor["id"] and joined["occurred_at"] == stamp
                if density_enabled and valid and joined["quality"] == "ok":
                    offsets = (joined.get("frame_before"), joined.get("frame_after"))
                    item.samples.update(
                        point for frame in offsets if frame
                        if in_bounds(point := xy(frame["position"]), bounds)
                    )
                if target["id"] == "shear" and item.released is None and a.get("teamId") in vyse:
                    # At cast time the freeze-end role snapshot is still ahead of us.
                    if a.get("side") != "defender":
                        continue
                    item.buy_cast_events += 1
                    if valid and joined["quality"] == "ok":
                        point = xy((joined.get("interpolated") or {}).get("position"))
                        if in_bounds(point, bounds):
                            gap = joined["frame_after"]["offset_ms"] - joined["frame_before"]["offset_ms"]
                            item.casts.append((point, gap))
                continue
            if item.released is None or {a.get("teamId"), b.get("teamId")} != {item.attack, item.defense}:
                continue
            if item.attack is None or item.defense is None:
                continue
            if density_enabled:
                item.samples.update(
                    point for player in (a, b)
                    if in_bounds(point := xy(player.get("game", {}).get("position")), bounds)
                )
            dt = elapsed(item.released, stamp)
            if dt < 0:
                continue
            if kind == "player-damaged-player" and item.first_damage is None:
                attacker = a if a["teamId"] == item.attack else b
                point = xy(attacker.get("game", {}).get("position"))
                item.first_damage = dt, point if in_bounds(point, bounds) else None
            if kind == "player-killed-player" and item.first_kill is None:
                item.first_kill = a["teamId"]
                item.first_kill_seconds = dt
                attacker = a if a["teamId"] == item.attack else b
                point = xy(attacker.get("game", {}).get("position"))
                item.first_kill_location = point if in_bounds(point, bounds) else None
    if bounds is None:
        raise ValueError(f"Missing map bounds for {game['series_id']} {gid}")
    eligible = [r for r in rounds.values() if r.winner and r.attack and r.defense]
    expected = int(game["team1_score"]) + int(game["team2_score"])
    if len(eligible) != expected:
        raise ValueError(f"{game['series_id']} final rounds: feed={len(eligible)}, metadata={expected}")
    return bounds, eligible


def summary(games, role=None, team=None):
    rows = [
        (bounds, rnd) for _, bounds, rounds in games for rnd in rounds
        if not role or getattr(rnd, role) == team
    ]
    cast_cells, damage_cells = Counter(), Counter()
    comparisons = defaultdict(list)
    cast_focus = Counter()
    early_location_missing = 0
    matched_gaps = []
    for bounds, rnd in rows:
        occupied = {grid_cell(p, bounds[0]) for p, _ in rnd.casts}
        cast_cells.update(occupied)
        cast_focus["either_primary_cell"] += bool(occupied & {C_SIDE_CELL, SECOND_CAST_CELL})
        cast_focus["c_side_fast"] += any(
            grid_cell(point, bounds[0]) == C_SIDE_CELL and gap <= 500 for point, gap in rnd.casts
        )
        early = rnd.first_damage is not None and rnd.first_damage[0] < 20
        point = rnd.first_damage[1] if early else None
        early_location_missing += early and point is None
        if point is not None:
            damage_cells[grid_cell(point, bounds[0])] += 1
        if point is not None and rnd.casts:
            distance = min(math.dist(point, cast) for cast, _ in rnd.casts)
            comparisons["within15m" if distance <= 1500 else "outside15m"].append(rnd)
            if distance <= 2000:
                comparisons["within20m"].append(rnd)
            if any(gap <= 500 for _, gap in rnd.casts):
                comparisons["fast_interpolation_pairs"].append(rnd)
                if any(math.dist(point, cast) <= 1500 for cast, gap in rnd.casts if gap <= 500):
                    comparisons["fast_interpolation_within15m"].append(rnd)
        matched_gaps.extend(gap for _, gap in rnd.casts)
    return {
        "rounds": len(rows),
        "buy_shear_grid": sum(r.buy_cast_events > 0 for _, r in rows),
        "buy_shear_position": sum(bool(r.casts) for _, r in rows),
        "cast_focus": dict(cast_focus),
        "early_location_missing": early_location_missing,
        "first_damage_without_cast_position": sum(
            bool(r.first_damage and r.first_damage[0] < 20 and r.first_damage[1] is not None and not r.casts)
            for _, r in rows
        ),
        "buy_shear_cells": {str(cell): count for cell, count in cast_cells.most_common()},
        "first_damage_20s": sum(bool(r.first_damage and r.first_damage[0] < 20) for _, r in rows),
        "first_damage_cells": {str(cell): count for cell, count in damage_cells.most_common()},
        "paired": len(comparisons["within15m"]) + len(comparisons["outside15m"]),
        "paired_by_outcome": {
            name: {
                "rounds": len(bucket),
                "first_kills_known": sum(r.first_kill is not None for r in bucket),
                "attack_first_kills": sum(r.first_kill == r.attack for r in bucket),
                "attack_round_wins": sum(r.winner == r.attack for r in bucket),
            }
            for name, bucket in comparisons.items()
        },
        "median_shear_gap_ms": statistics.median(matched_gaps) if matched_gaps else None,
    }


def density(games):
    round_counts, series_counts = Counter(), Counter()
    for _, bounds, rounds in games:
        series_cells = set()
        for rnd in rounds:
            occupied = {grid_cell(p, bounds[0], DENSITY_CM) for p in rnd.samples}
            round_counts.update(occupied)
            series_cells.update(occupied)
        series_counts.update(series_cells)
    supported = {cell for cell in round_counts if round_counts[cell] >= 3 and series_counts[cell] >= 2}
    return round_counts, supported


def map_check(games, reference, supported, preview):
    bounds = games[0][1]
    lotus = next(m for m in json.loads(reference.read_text())["data"] if m["displayName"] == "Lotus")
    names = {"A Site", "A Main", "A Door", "A Rubble", "A Tree", "B Site", "B Main", "C Site", "C Main", "C Door"}
    locations = {
        f"{entry['superRegionName']} {entry['regionName']}": xy(entry["location"])
        for entry in lotus["callouts"]
    }
    for name in sorted(names):
        point = locations[name]
        u = point[1] * lotus["xMultiplier"] + lotus["xScalarToAdd"]
        v = point[0] * lotus["yMultiplier"] + lotus["yScalarToAdd"]
        world_cell = grid_cell(point, bounds[0], DENSITY_CM)
        nearest = min(math.dist(world_cell, cell) for cell in supported)
        print(f"{name:8} cm=({point[0]:7.0f},{point[1]:7.0f})  px=({1024*u:3.0f},{1024*v:3.0f})  "
              f"supported-cell distance={nearest:.1f}")
    nearest_cast = defaultdict(Counter)
    for _, _, rounds in games:
        for rnd in rounds:
            if rnd.defense != NRG:
                continue
            by_cell = defaultdict(set)
            for point, _ in rnd.casts:
                cell = grid_cell(point, bounds[0])
                if cell in {C_SIDE_CELL, SECOND_CAST_CELL}:
                    by_cell[cell].add(min(locations, key=lambda name: math.dist(point, locations[name])))
            for cell, labels in by_cell.items():
                nearest_cast[cell].update(labels)
    for cell, labels in nearest_cast.items():
        print(f"NRG cast cell {cell}, nearest anchors by round: {dict(labels.most_common())}")
    if preview:
        size = 540
        scale = min(size / (hi - lo) for lo, hi in zip(*bounds))
        def pixels(point):
            return 45 + scale * (point[1] - bounds[0][1]), 35 + scale * (bounds[1][0] - point[0])
        shapes = ['<rect width="640" height="590" fill="#122237"/>']
        for i, j in sorted(supported):
            x, y = pixels((bounds[0][0] + (i + 1) * DENSITY_CM, bounds[0][1] + j * DENSITY_CM))
            w = scale * DENSITY_CM
            shapes.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{w:.2f}" fill="#435c72"/>')
        for name in sorted(names):
            x, y = pixels(locations[name])
            shapes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2" fill="#8ce1db"/>')
            shapes.append(f'<text x="{x+4:.1f}" y="{y-3:.1f}" fill="white" font-size="10">{name}</text>')
        preview.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="590">'
                           + ''.join(shapes) + '</svg>\n', encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Absolute path to the GRID checkout")
    parser.add_argument("--reference", type=Path, help="Optional local Valorant-API /v1/maps JSON for label checks")
    parser.add_argument("--preview", type=Path, help="Optional local-only density SVG, requires --reference")
    args = parser.parse_args()
    for path in (args.data, args.reference, args.preview):
        if path and not path.is_absolute():
            parser.error(f"an absolute path is required: {path}")
    if args.preview and not args.reference:
        parser.error("--preview requires --reference")

    results = []
    for game, index, vyse in selected_games(args.data):
        print(f"Reading {game['series_id']} Lotus {game['patch']}", flush=True)
        bounds, rounds = measure_game(args.data, game, index, vyse)
        results.append((game, bounds, rounds))
    if len({bounds for _, bounds, _ in results}) != 1:
        raise ValueError("Lotus bounds differ across the maps; align each cohort before aggregating cells.")
    patch = [entry for entry in results if entry[0]["patch"] == "11.00"]
    nrg = [entry for entry in patch if NRG in (entry[0]["team1_id"], entry[0]["team2_id"])]
    c9 = [entry for entry in patch if C9 in (entry[0]["team1_id"], entry[0]["team2_id"])]
    h2h = [entry for entry in results if {entry[0]["team1_id"], entry[0]["team2_id"]} == {NRG, C9}]
    pilot_started = next(entry[0]["started_at"] for entry in h2h if entry[0]["series_id"] == PILOT)
    for label, cohort, role, team in (
        ("NRG defense, 11.00", nrg, "defense", NRG),
        ("C9 attack, 11.00", c9, "attack", C9),
        ("C9 vs NRG, all Lotus patches (sensitivity)", h2h, "attack", C9),
    ):
        print(f"\n{label}; shared bounds {cohort[0][1]}")
        for entry in cohort:
            game = entry[0]
            print(game["series_id"], game["patch"], json.dumps(summary([entry], role, team)))
        print("all series:", json.dumps(summary(cohort, role, team)))
        if label.startswith(("NRG defense", "C9 attack")):
            print("pre-pilot:", json.dumps(summary(
                [entry for entry in cohort if entry[0]["started_at"] < pilot_started], role, team)))
            print("without pilot:", json.dumps(summary(
                [entry for entry in cohort if entry[0]["series_id"] != PILOT], role, team)))

    round_counts, supported = density(patch)
    print(f"\nLotus 11.00 density, {len(patch)} series, {sum(len(entry[2]) for entry in patch)} rounds; "
          f"observed cells={len(round_counts)}, cells supported by >=3 rounds and >=2 series={len(supported)}.")
    if args.reference:
        map_check(patch, args.reference, supported, args.preview)


if __name__ == "__main__":
    main()
