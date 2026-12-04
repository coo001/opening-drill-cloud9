"""Handwritten fictional rounds for the standalone demo."""

from measure_plan_v2 import Round
from measure_plan_v3 import SITE_ANCHORS
from measure_plan_v6 import C9, NRG, PILOT, build_results

SENTINELS = "fixture-gold"
LEVIATAN = "fixture-green"
GUEST = "fixture-guest"
TEAMS = {
    C9: "Cloud9", NRG: "NRG", SENTINELS: "Sentinels",
    LEVIATAN: "Leviatán Esports", GUEST: "Guest Team",
}
BOUNDS = ((0, 0), (10_000, 10_000))


def point(site):
    """Choose a fictional position at the schematic zone's reference point."""
    u, v = SITE_ANCHORS["B" if site == "B/Mid" else site]
    return ((0.917752 - v / 1024) / 0.000072, (u / 1024 - 0.454789) / 0.000072)


def make_game(identifier, start, attack, defense, scenarios):
    game = {"series_id": identifier, "started_at": start, "team1_id": attack,
            "team2_id": defense, "team1_name": TEAMS[attack], "team2_name": TEAMS[defense]}
    rounds = []
    for index, (opening, finish, win, clock) in enumerate(scenarios):
        rounds.append(Round(
            started=start, attack=attack, defense=defense, winner=attack if win else defense,
            first_damage=(8, point(opening)) if opening else None,
            first_kill=(attack, defense, None)[index % 3],
            plant_location=point(finish) if finish else None,
            plant_seconds=100 - clock if clock is not None else None,
            plant_observed=finish is not None, plant_clock_seconds=clock,
            casts=[((5_000, 2_000), 0)] if defense == NRG and index % 2 == 0 else [],
        ))
    return game, BOUNDS, rounds


def demo_data():
    own = [
        ("C", "C", True, 66), ("C", "C", False, 58), ("C", None, False, None),
        ("A", "A", True, 51), ("A", "A", False, 47), ("A", "B", False, 40),
        ("B/Mid", "B", True, 54), ("B/Mid", None, False, None),
    ]
    games = [make_game(f"blue-{i}", f"fixture-1{i}", C9, GUEST, own) for i in range(3)]
    games.append(make_game(PILOT, "fixture-20", C9, NRG, [
        ("A", "C", False, 49), ("C", "C", True, 64), ("B/Mid", "A", True, 51),
        ("C", "C", False, 46),
    ]))
    for i in range(3):
        games.append(make_game(f"red-{i}", f"fixture-1{i}", GUEST, NRG, [
            ("A", "C", i != 1, 55), ("A", "C", False, 49), (None, "C", False, 38),
            ("C", "C", True, 58),
        ]))
        games.append(make_game(f"green-{i}", f"fixture-1{i}", GUEST, LEVIATAN, [
            ("A", "C", i != 2, 46), ("B/Mid", "C", False, 52 if i != 0 else 43),
        ]))
    games.append(make_game("gold-0", "fixture-12", GUEST, SENTINELS, [
        ("B/Mid", "A", False, 46), ("A", "C", False, 47),
    ]))
    return build_results(games, {TEAMS[team]: team for team in (NRG, SENTINELS, LEVIATAN)})
