#!/usr/bin/env python3
"""Check all filter states against a fresh local GRID aggregation and print the v6 comparison."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from serve import DEFAULTS, FILTERS, HERE, MIN_PRIMARY_SAMPLE
from synthetic import demo_data


def read_state(base, path, filters=None):
    url = base.rstrip("/") + path
    if filters:
        url += "?" + urlencode(filters)
    return urlopen(url, timeout=10)


def check_first_kills(sample, context):
    keys = ("first_kill_attack", "first_kill_defense", "first_kill_unknown")
    counts = [sample[key] for key in keys]
    assert all(type(count) is int and count >= 0 for count in counts), (context, counts)
    assert sum(counts) == sample["rounds"], (context, counts, sample["rounds"])


def check_states(base, data, mode):
    def check(values):
        filters = dict(zip(DEFAULTS, values))
        period, opponent, opening, origin, source, finish = values
        with read_state(base, "/api/state", filters) as response:
            state = json.load(response)
        assert state["mode"] == mode, (filters, state["mode"], mode)
        expected = data["decisions"][period][opponent][opening]
        for key in expected.keys() - {"warnings"}:
            assert state["decision"][key] == expected[key], (filters, key)
        assert state["decision"]["warnings"][:len(expected["warnings"])] == expected["warnings"], filters
        assert state["predictability"] == data["attack_predictability"], filters
        assert bool(state["card"]) == bool(expected["selected"]), filters

        context = data["periods"][period]
        own = context["cloud9"]
        defense = context["opponents"][opponent]
        effective_origin = origin if source == "opponent" and opponent == "NRG" else "any"
        if source == "cloud9":
            mapped = own
        elif effective_origin == "any":
            mapped = defense
        else:
            mapped = context["nrg_cast"][effective_origin]
        assert state["map"]["origin_filter"] == effective_origin, filters
        assert state["opponent_rounds"] == defense["rounds"], filters
        for key in ("rounds", "series", "plants", "contact"):
            assert state["map"][key] == mapped[key], (filters, key)
        for site, routes in state["map"]["routes"].items():
            for zone, count in routes.items():
                assert count == mapped["sites"][site]["routes_from"][zone]["rounds"], (filters, site, zone)
        if finish != "auto":
            assert state["focus"] == finish, filters
        outcomes = state["cloud9_outcomes"]
        assert outcomes == own["sites"][state["focus"]], filters
        for key in ("home_to_site", "away_to_site", "away_to_other_site", "away_without_plant"):
            check_first_kills(outcomes[key], (filters, key))
        route = state["decision"].get("opponent_route")
        if route:
            check_first_kills(route, filters)
            for team in route["attackers"]:
                check_first_kills(team, (filters, team["team"]))
            for field in ("rounds", "wins", "plants_by_050", "plant_clock_unknown",
                          "first_kill_attack", "first_kill_defense", "first_kill_unknown"):
                assert route[field] == sum(team[field] for team in route["attackers"]), (filters, field)
            warnings = {note["title"]: note["detail"] for note in state["decision"]["warnings"]}
            n, on_time = route["rounds"], route["plants_by_050"]
            assert ("No observed plant by 0:50" in warnings) == (n > 0 and on_time == 0), filters
            assert ("Small timing sample" in warnings) == (0 < n < MIN_PRIMARY_SAMPLE and on_time > 0), filters
            for title, detail in warnings.items():
                assert f"{title}: {detail}" in state["card"], (filters, title)

    combinations = list(product(*(FILTERS[key] for key in DEFAULTS)))
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(check, combinations))
    for path, status in (
        ("/api/state?finish=D", 400), ("/api/state?source=opponent&source=cloud9", 400),
        ("/api/state?extra=anything", 400), ("/recomputed.json", 404),
        ("/api/scrim.txt?opponent=Sentinels", 409),
    ):
        try:
            read_state(base, path).close()
        except HTTPError as error:
            assert error.code == status, path
        else:
            raise AssertionError(f"Unexpected success for {path}")
    with read_state(base, "/api/state") as response, read_state(base, "/api/scrim.txt") as attachment:
        assert attachment.headers["Content-Disposition"].endswith('filename="opening-drill-scrim-pair.txt"')
        assert attachment.read().decode() == json.load(response)["card"] + "\n"
    for opening, title in (("A", "No observed plant by 0:50"), ("B/Mid", "Small timing sample")):
        filters = {"opponent": "Leviatán Esports", "opening": opening}
        with read_state(base, "/api/state", filters) as response, read_state(base, "/api/scrim.txt", filters) as export:
            card = json.load(response)["card"]
            assert card.splitlines()[-1].startswith(title), (filters, title)
            assert export.read().decode() == card + "\n", filters
    return len(combinations)


def ratio(numerator, denominator):
    return f"{numerator}/{denominator}"


def points(value):
    return f"{value:+.1f}".replace("-", "−") if value else "0.0"


def bounds(values):
    return "~".join(map(points, values))


def compare(data, count, fresh, baseline):
    scope = " · ".join(str(data[name]) for name in ("series", "maps", "rounds"))
    rows = [("Lotus 11.00 시리즈 · 맵 · 라운드", "18 · 18 · 382", scope)]
    for team, c_plan, score_plan in (
        ("Cloud9", "9/10 · 4/27 · +75.2 · +49.5~+93.1", "9/30 · 20/30 · 19/30 · +36.7 · +13.6~+54.8"),
        ("NRG", "11/17 · 3/27 · +53.6 · +31.2~+67.2", "14/34 · 19/34 · 18/34 · +14.7 · −7.4~+31.0"),
        ("Sentinels", "2/9 · 5/26 · +3.0 · −16.7~+28.9", "11/22 · 12/22 · 13/22 · +4.5 · 0.0~+17.6"),
        ("Leviatán Esports", "5/10 · 5/22 · +27.3 · −29.5~+83.3", "10/22 · 10/22 · 11/22 · 0.0 · −30.8~+27.8"),
    ):
        item = data["attack_predictability"][team]
        boot = item["bootstrap"]
        c_values = [ratio(*item[k]) for k in ("c_contact_to_c", "away_contact_to_c")]
        c_values += [points(item["c_gap_pp"]), bounds(boot["c_gap"]["interval_95_pp"])]
        scores = [ratio(item[k], item["rounds"]) for k in ("blind_hits", "contact_cue_hits", "same_zone_hits")]
        scores += [points(item["cue_minus_blind_pp"]), bounds(boot["gain"]["interval_95_pp"])]
        rows.extend(((f"{team} C 설치 비교", c_plan, " · ".join(c_values)),
                     (f"{team} 시리즈 제외 적중 및 상승폭", score_plan, " · ".join(scores))))

    context = data["periods"]["all"]
    own = context["cloud9"]
    for site, published in (("A", "9/20 · 2/17 · +33.2"), ("B", "1/7 · 5/30 · −2.4")):
        sample = own["sites"][site]
        home, away = sample["home_to_site"]["rounds"], sample["away_to_site"]["rounds"]
        home_n, away_n = sample["home_contacts"], sample["away_contacts"]
        rows.append((f"Cloud9 {site} 설치 비교", published,
                     f"{ratio(home, home_n)} · {ratio(away, away_n)} · {points(100 * (home/home_n - away/away_n))}"))

    origin = context["nrg_cast"]["c"]
    origins = origin["rounds"], sum(origin["contact"][zone] for zone in ("A", "B/Mid", "C")), origin["plants"]["C"]
    clock = data["cloud9_plant_clock_check"]
    rows.extend((
        ("NRG C 원점 관측 · 위치 첫 접촉 · C 전체 설치", "32 · 27 · 8", " · ".join(map(str, origins))),
        ("NRG 전체 수비 라운드", "67", str(context["opponents"]["NRG"]["rounds"])),
        ("Cloud9 설치 시계 · 경과시각 기준과 판정 차이", "65/65 · 0",
         f"{clock['with_clock']}/{clock['observed']} · {clock['classification_differs_from_elapsed']}"),
    ))
    for opponent, opening, site, published in (
        ("NRG", "A", "C", "7 · 4 · 4/7 · 5/7"),
        ("NRG", "B/Mid", "A", "2 · 2 · 2/2 · 1/2"),
        ("Leviatán Esports", "A", "C", "3 · 3 · 2/3 · 0/3"),
        ("Leviatán Esports", "B/Mid", "C", "3 · 3 · 0/3 · 2/3"),
    ):
        route = context["opponents"][opponent]["sites"][site]["routes_from"][opening]
        n = route["rounds"]
        rows.append((f"{opponent} {opening}→{site} 라운드 · 시리즈 · 공격 승 · 0:50",
                     published, f"{n} · {route['series']} · {ratio(route['wins'], n)} · {ratio(route['plants_by_050'], n)}"))
    for label, key, published in (
        ("Cloud9 C 밖→C 공격 승 · 0:50", "away_to_site", "1/4 · 2/4"),
        ("Cloud9 C→C 공격 승 · 0:50", "home_to_site", "5/9 · 4/9"),
    ):
        route = own["sites"]["C"][key]
        rows.append((label, published, f"{ratio(route['wins'], route['rounds'])} · {ratio(route['plants_by_050'], route['rounds'])}"))
    decisions = [state for period in data["decisions"].values() for team in period.values() for state in team.values()]
    ready = sum(bool(state["selected"]) for state in decisions)
    rows.append(("36개 결정 중 카드 · 보류 (§7 판독)", "7 · 29", f"{ready} · {len(decisions) - ready}"))

    print("# Build v2 수치 대조")
    print(f"\nGRID SHA `{data['dataset_commit']}`. Python 3.14 v6 스트리밍 집계 재실행.")
    print(f"\n재계산 JSON SHA-256 `{sha256(fresh).hexdigest()}`. v6 기준 JSON과 "
          + ("바이트 일치." if fresh == baseline else "바이트 차이. 아래 대조 및 화면은 재계산 결과를 사용."))
    print(f"\n재표본 {data['bootstrap']['draws']:,}회, 시드 {data['bootstrap']['seed']}. 차이·구간 단위는 %p.")
    print("\n| 항목 | 구성안 v6 또는 독립 리뷰 | 코드 재계산 | 대조 |")
    print("| --- | --- | --- | --- |")
    for label, plan, result in rows:
        assert plan == result, (label, plan, result)
        print(f"| {label} | {plan} | {result} | {'일치' if plan == result else '코드 우선'} |")
    print(f"\nHTTP {count}개 유효 상태의 결정, 상대 지원, 표본, 사이트별 화살표, Cloud9 과거 결과를 검증했다. "
          "첫 킬 세 필드의 합, 공격팀별 소계, 주 지표 경고, 보류 및 첨부 본문도 확인했다.")
    print("\n상대 경로와 Cloud9 과거 경로의 결과 분모는 해당 경로로 설치에 도달한 라운드다. "
          "파일럿의 분모는 배정한 모든 라운드다. 주 지표의 0건 및 1–3라운드 표본 경고는 카드와 내보내기에 같은 문구를 사용한다.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8772/")
    parser.add_argument("--synthetic", action="store_true", help="Verify a synthetic demo server.")
    parser.add_argument("--browser", action="store_true", help="Additionally verify rendered columns and capture Chromium screenshots.")
    parser.add_argument("--baseline", type=Path, help="Optional independent v6 result for byte comparison.")
    args = parser.parse_args()
    if args.synthetic:
        count = check_states(args.base_url, demo_data(), "synthetic")
        print(f"Synthetic demo: {count} HTTP states passed.")
    else:
        fresh = (HERE / "recomputed.json").read_bytes()
        baseline_path = args.baseline or HERE.parent / "measure_plan_v6_results.json"
        baseline = baseline_path.read_bytes()
        assert fresh == baseline, "GRID aggregate differs from the v6 baseline"
        data = json.loads(fresh)
        compare(data, check_states(args.base_url, data, "grid"), fresh, baseline)
    if args.browser:
        env = dict(os.environ, OPENING_DRILL_URL=args.base_url)
        subprocess.run(["node", str(HERE / "check_browser.cjs")], env=env, check=True, stdout=sys.stderr)


if __name__ == "__main__":
    main()
