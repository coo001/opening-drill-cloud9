# JetBrains evidence

In PyCharm Community 2025.2.6.4 (PC-252.28539.168) with Python 3.14.10, I ran **Find Usages** on `PERIOD_LABELS` in `state.py`. PyCharm located the references in the page renderer, the API and the exported card. [Find Usages](pycharm-find-usages.png)

I used the shared **Opening Drill · series window labels** configuration. The first run showed `AssertionError: Series window needs the shared date: Before Aug 30 cutoff` and exited with code 1. I edited the two Python labels in the PyCharm editor, saved the file and ran the same configuration again. It confirmed the shared labels and export context across all three opponents and exited with code 0. The check uses a small fictional data fixture to exercise the menu and export wording. [Failed run](pycharm-test-failed.png) · [Edit](pycharm-edited-labels.png) · [Passing run](pycharm-test-passed.png) · commit `bf08078`

The historical analysis retains the same cutoff, the Cloud9–NRG Lotus map start on August 30, 2025 (UTC). The public demo uses the historical GRID aggregates. I checked the actual labels with Leviatán selected in the offline browser.

The IDE ran on an isolated Linux ARM64 display using the SHA-256-verified official Community release. The IDE container held project source and the fictional test fixture. The official hackathon rules mention All Products Pack and AI Ultimate codes for registered participants, subject to availability. This session used Community for the editor and checks. [Official rules, section 4](https://cloud9.devpost.com/rules)
