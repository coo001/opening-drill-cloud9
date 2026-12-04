#!/usr/bin/env python3
"""Check the shared time-window wording in the menu, state and scrim export."""

from serve import build_state, render_page
from state import DEFAULTS
from synthetic import demo_data


def main():
    data = demo_data()
    page = render_page()
    labels = {"pre": "Before Aug 30 cutoff", "late": "From Aug 30 cutoff"}
    cards_checked = 0
    for period, label in labels.items():
        assert f'<option value="{period}">{label}</option>' in page, f"Series window needs the shared date: {label}"
        for opponent in ("NRG", "Sentinels", "Leviatán Esports"):
            state = build_state(data, DEFAULTS | {"opponent": opponent, "period": period}, "synthetic")
            assert state["period_label"] == label, state["period_label"]
            if state["card"]:
                assert label in state["card"]
                assert "Aug 30, 2025 (UTC)" in state["card"]
                cards_checked += 1
    assert cards_checked
    assert "Every opponent uses the Cloud9–NRG Lotus map start on Aug 30, 2025 (UTC)" in page
    print("Shared cutoff labels and export context verified across all three opponents.")


if __name__ == "__main__":
    main()
