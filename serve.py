#!/usr/bin/env python3
"""Serve synthetic examples or local GRID aggregates over loopback."""

import argparse
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from measure_plan_v6 import COMMIT
from state import DEFAULTS, FILTERS, PERIOD_LABELS, PERIOD_REFERENCE, make_state
from synthetic import demo_data

HERE = Path(__file__).resolve().parent
MIN_PRIMARY_SAMPLE = 4
DEMO_ALIASES = {
    "Cloud9": "Blue Team", "NRG": "Red Team", "Sentinels": "Gold Team",
    "Leviatán Esports": "Green Team", "Lotus": "Three-site map",
    "Shear": "utility cast",
}

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/flow.js": ("flow.js", "text/javascript; charset=utf-8"),
}


def render_page():
    options = "\n              ".join(
        f'<option value="{period}">{escape(PERIOD_LABELS[period])}</option>' for period in FILTERS["period"]
    )
    return (HERE / "index.html").read_text(encoding="utf-8").replace("<!-- PERIOD OPTIONS -->", options).replace(
        "<!-- PERIOD REFERENCE -->", escape(PERIOD_REFERENCE),
    )


def build_state(data, filters, mode):
    state = make_state(data, filters)
    decision = state["decision"]
    opponent, period, opening = (filters[key] for key in ("opponent", "period", "opening"))
    defense = data["periods"][period]["opponents"][opponent]
    state["mode"] = mode
    state["aliases"] = DEMO_ALIASES if mode == "synthetic" else {}
    state["opponent_rounds"] = defense["rounds"]
    state["period_label"] = PERIOD_LABELS[period]
    state["hold_options"] = []
    selected = decision["selected"]

    if selected:
        notes = route_warnings(decision, defense, opening)
        decision["warnings"].extend(notes)
        for note in notes:
            state["card"] += f"\n{note['title']}: {note['detail']}"
        if mode == "synthetic":
            card = state["card"]
            for original, alias in DEMO_ALIASES.items():
                card = card.replace(original, alias)
            state["card"] = "SYNTHETIC DEMO — fictional rounds | " + card

    if not selected and not decision["tied_routes"]:
        for site, candidate in decision["candidates"].items():
            if candidate["status"] != "No repeated opponent route":
                continue
            for zone, series in candidate["opponent_support_by_zone"].items():
                if series and opening in ("Any", zone):
                    state["hold_options"].append({
                        "site": site, "opening": zone, "series": series,
                        "rounds": defense["sites"][site]["routes_from"][zone]["rounds"],
                    })
    return state


def route_warnings(decision, defense, opening):
    notes = []
    site = decision["selected"]["site"]
    sample = decision["opponent_route"]
    n = sample["rounds"]
    on_time = sample["plants_by_050"]
    if opening != "Any" and sample["wins"] == 0:
        detail = f"Attackers that reached a plant on this route won 0/{sample['rounds']}."
        alternatives = [
            (zone, route) for zone, route in defense["sites"][site]["routes_from"].items()
            if zone != opening and zone in decision["candidates"][site]["opponent_support_by_zone"]
            and route["series"] >= 2 and route["wins"] > 0
        ]
        if alternatives:
            zone, route = max(alternatives, key=lambda option: (option[1]["series"], option[1]["rounds"]))
            detail += (
                f" Compare {zone} → {site} ({route['wins']}/{route['rounds']} attack wins; "
                f"{route['plants_by_050']}/{route['rounds']} by 0:50)."
            )
        notes.append({"title": "Zero observed wins", "detail": detail})

    if n and not on_time:
        notes.append({
            "title": "No observed plant by 0:50",
            "detail": f"Primary metric: 0/{n} by 0:50 on this route. "
                      "Treat the pair as a timing feasibility test.",
        })
    elif 0 < n < MIN_PRIMARY_SAMPLE:
        notes.append({
            "title": "Small timing sample",
            "detail": f"Primary metric: {on_time}/{n} by 0:50 on this route. "
                      "A few observed rounds give limited timing evidence.",
        })
    return notes


class BuildHandler(BaseHTTPRequestHandler):
    def __init__(self, data, mode, *args):
        self.data = data
        self.mode = mode
        super().__init__(*args)

    def send_content(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path in ASSETS:
            filename, mime = ASSETS[request.path]
            payload = render_page().encode() if request.path == "/" else (HERE / filename).read_bytes()
            if request.path == "/" and self.mode == "synthetic":
                page = payload.decode().replace(
                    "VCT Americas <span aria-hidden=\"true\">/</span> VALORANT",
                    "Synthetic demo · fictional rounds",
                ).replace(
                    "Local GRID sample · VCT Americas Lotus 11.00",
                    "Synthetic demo · fictional rounds",
                ).replace(
                    "Before the 12.05 map changes · Current-patch validation pending",
                    "Example data for testing the workflow",
                )
                for original, alias in DEMO_ALIASES.items():
                    page = page.replace(original, alias).replace(f'value="{alias}"', f'value="{original}"')
                payload = page.encode()
            self.send_content(payload, mime)
            return
        if request.path not in ("/api/state", "/api/scrim.txt"):
            self.send_error(404)
            return

        query = parse_qs(request.query, keep_blank_values=True)
        if set(query) - DEFAULTS.keys() or any(len(values) != 1 for values in query.values()):
            self.send_error(400, "Unknown or repeated filter")
            return
        filters = DEFAULTS | {name: values[0] for name, values in query.items()}
        if any(value not in FILTERS[name] for name, value in filters.items()):
            self.send_error(400, "Unsupported filter value")
            return
        state = build_state(self.data, filters, self.mode)
        if request.path == "/api/state":
            self.send_content(json.dumps(state, ensure_ascii=False).encode(), "application/json; charset=utf-8")
            return
        if state["card"] is None:
            self.send_error(409, "No eligible scrim pair in the current selection")
            return
        body = (state["card"] + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Disposition", 'attachment; filename="opening-drill-scrim-pair.txt"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code="-", size="-"):
        if code != 200:
            super().log_request(code, size)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, help="Absolute path to the local GRID aggregate (default: synthetic demo)")
    parser.add_argument("--port", type=int, default=8772)
    args = parser.parse_args()
    if args.results is None:
        data, mode = demo_data(), "synthetic"
    else:
        if not args.results.is_absolute():
            parser.error("--results requires an absolute path.")
        try:
            data = json.loads(args.results.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            parser.error(f"Cannot read aggregate JSON: {error}")
        if data.get("version") != 6 or data.get("dataset_commit") != COMMIT:
            parser.error("Expected v6 aggregate results from the pinned GRID checkout.")
        mode = "grid"
    with ThreadingHTTPServer(("127.0.0.1", args.port), partial(BuildHandler, data, mode)) as server:
        print(f"Opening Drill · {mode} · http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
