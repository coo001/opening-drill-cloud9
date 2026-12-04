"""Build browser and drill-export state from version-six aggregates."""

from measure_plan_v4 import LANES, OPPONENTS, PERIODS, SITES, SITE_ZONES
from measure_plan_v6 import decision_for

DEFAULTS = {"period": "all", "opponent": "NRG", "opening": "Any", "origin": "any",
            "source": "cloud9", "finish": "auto"}
FILTERS = {
    "period": PERIODS, "opponent": OPPONENTS, "opening": ("Any", *LANES),
    "origin": ("any", "c", "b", "without_c"), "source": ("cloud9", "opponent"),
    "finish": ("auto", *SITES),
}
ORIGIN_LABELS = {
    "any": "all defense rounds", "c": "C-side Shear origin observed",
    "b": "B-side Shear origin observed", "without_c": "C-side Shear origin unobserved",
}
PERIOD_LABELS = {
    "all": "All 11.00",
    "pre": "Before NRG head-to-head",
    "late": "NRG head-to-head and later",
}
PERIOD_REFERENCE = "Every opponent uses the Cloud9–NRG Lotus map start on Aug 30, 2025 (UTC) as the cutoff."



def make_state(data, filters):
    period, opponent, opening, origin, source, finish = (filters[name] for name in DEFAULTS)
    context = data["periods"][period]
    own = context["cloud9"]
    defense = context["opponents"][opponent]
    decision = decision_for(data, period, opponent, opening)
    selected = decision["selected"]
    suggested = selected or next(iter(decision["tied_routes"]), {"site": "C"})
    focus = suggested["site"] if finish == "auto" else finish
    origin = origin if source == "opponent" and opponent == "NRG" else "any"
    mapped = own if source == "cloud9" else context["nrg_cast"][origin] if origin != "any" else defense

    card, history = None, None
    if selected:
        site, zone = selected["site"], selected["opening"]
        home = SITE_ZONES[site]
        sample = decision["opponent_route"]
        history = own["sites"][site]
        candidate = decision["candidates"][site]
        usual, away = history["home_to_site"], history["away_to_site"]
        historical = (
            f"Cloud9 history at {site}: away contact {away['wins']}/{away['rounds']} attack wins "
            f"and {away['plants_by_050']}/{away['rounds']} plants by 0:50. Local contact "
            f"{usual['wins']}/{usual['rounds']} attack wins and {usual['plants_by_050']}/{usual['rounds']} plants by 0:50."
            if away["rounds"] else f"Cloud9 history at {site}: no away-contact plants in this window."
        )
        opponents = (
            f"Attackers vs {opponent}: {sample['rounds']} rounds that reached a plant on this route "
            f"across {sample['series']} series, "
            f"{sample['wins']}/{sample['rounds']} attack wins, "
            f"{sample['plants_by_050']}/{sample['rounds']} plants by 0:50."
        )
        attacker_split = ", ".join(
            f"{e['team']} ({e['wins']}/{e['rounds']} wins, {e['plants_by_050']}/{e['rounds']} by 0:50)"
            for e in sample["attackers"]
        )
        card = "\n".join((
            f"Lotus 11.00 | vs {opponent} | {PERIOD_LABELS[period]}",
            *((PERIOD_REFERENCE,) if period != "all" else ()),
            f"Practice {zone} early pressure, finish {site}.",
            f"Control: {home} early pressure, finish {site}.",
            f"Cloud9 {site} plants: {candidate['home_rate'][0]}/{candidate['home_rate'][1]} after local contact, "
            f"{candidate['away_rate'][0]}/{candidate['away_rate'][1]} after away contact.",
            opponents,
            f"Attack teams: {attacker_split}. Clock missing in {sample['plant_clock_unknown']} matching rounds.",
            *(f"{note['title']}: {note['detail']}" for note in decision["warnings"]),
            historical,
            "Rehearse this rarely used switch and measure its timing in a 10-round feasibility pilot.",
            "Run five pairs with the same loadout, buy and defensive plan within each pair.",
            "Randomize variant order within each pair and hide it from defense.",
            f"Primary: target {site} planted by 0:50 remaining per assigned round. Other sites or no plant count as misses.",
            "Record assignment, observed first contact, final site or no plant, first-kill side and round win.",
        ))

    cast_comparison = []
    if opponent == "NRG":
        for key in ("c", "without_c"):
            group = context["nrg_cast"][key]
            route = group["sites"]["C"]
            cast_comparison.append({
                "label": ORIGIN_LABELS[key], "rounds": group["rounds"], "series": group["series"],
                "away_contacts": route["away_contacts"],
                "contacts": route["away_contacts"] + route["home_contacts"],
                "c_after_away": route["away_to_site"]["rounds"],
                "known_plants_after_away": route["away_contacts_then_known_plant"],
            })
    origins = [
        {"zone": key.upper(), "rounds": context["nrg_cast"][key]["rounds"]}
        for key in ("c", "b") if source == "opponent" and opponent == "NRG" and origin in ("any", key)
    ]
    return {
        "decision": decision, "focus": focus, "card": card, "card_history": history,
        "predictability": data["attack_predictability"], "bootstrap": data["bootstrap"],
        "cloud9_rounds": own["rounds"], "cloud9_series": own["series"],
        "cloud9_outcomes": own["sites"][focus], "cast_comparison": cast_comparison,
        "map": {
            "label": "Cloud9 attack" if source == "cloud9" else f"Attackers vs {opponent} · {ORIGIN_LABELS[origin]}",
            "rounds": mapped["rounds"], "series": mapped["series"], "contact": mapped["contact"],
            "plants": mapped["plants"], "origins": origins, "origin_filter": origin,
            "routes": {site: {zone: mapped["sites"][site]["routes_from"][zone]["rounds"] for zone in LANES}
                       for site in SITES},
        },
    }

