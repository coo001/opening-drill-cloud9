# JetBrains evidence

In PyCharm Community 2025.2.6.4 (PC-252.28539.168) with Python 3.14.10, I ran **Find Usages** on `PERIOD_LABELS` in `state.py`. PyCharm located the references in the page renderer, the API and the exported card. [Find Usages](pycharm-find-usages.png)

I used the shared **Opening Drill · series window labels** configuration. The first run showed `AssertionError: Series window needs the shared date: Before Aug 30 cutoff` and exited with code 1. I edited the two Python labels in the PyCharm editor, saved the file and ran the same configuration again. It confirmed the shared labels and export context across all three opponents and exited with code 0. The check uses a small fictional data fixture to exercise the menu and export wording. [Failed run](pycharm-test-failed.png) · [Edit](pycharm-edited-labels.png) · [Passing run](pycharm-test-passed.png) · commit `bf08078`

The historical analysis retains the same cutoff, the Cloud9–NRG Lotus map start on August 30, 2025 (UTC). The public demo uses the historical GRID aggregates. I checked the actual labels with Leviatán selected in the offline browser.

The IDE ran on an isolated Linux ARM64 display using the SHA-256-verified official Community release. The IDE container held project source and the fictional test fixture. The official hackathon rules mention All Products Pack and AI Ultimate codes for registered participants, subject to availability. This session used Community for the editor and checks. [Official rules, section 4](https://cloud9.devpost.com/rules)

## Seeded scrim schedule

I ran **Opening Drill · seeded scrim schedule** in PyCharm Community 2025.2.6.4 with Python 3.14.10. The test uses fictional rounds and first failed at the missing seed in the card header (exit 1). I edited and saved the Python scheduler in PyCharm, then ran the same configuration to verify five pairs, ten assignments, a record for every round and repeatable order (exit 0). In the debugger I stopped in `round_assignments` on Pair 1 and inspected the seed and the variant and control routes. [Failing run](pycharm-schedule-failed.png) · [Editor](pycharm-schedule-edit.png) · [Debugger](pycharm-schedule-debug.png) · [Passing run](pycharm-schedule-passed.png)

The regression test and shared run configuration are in commit `d5f8ffb`. The static app uses the same generated card as the Python app. Chromium checks the historical export at desktop and mobile widths, including repeated .txt downloads, clipboard parity and hold guidance. The PyCharm session used the Community editor, Run and Debugger.
