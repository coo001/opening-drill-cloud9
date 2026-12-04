# Opening Drill

Opening Drill helps Cloud9 coaches turn a historical Lotus opening pattern into a five-pair scrim plan. Cloud9 planted C after 9 of 10 first contacts at C and 4 of 27 first contacts elsewhere. Use the route diagram to inspect that sample, then compare a cross-site opening with a same-site control.

## Run the demo

Open [public/index.html](public/index.html) in a current browser. On macOS, run the command below with `OPENING_DRILL` set to the checkout’s absolute path.

```bash
open "$OPENING_DRILL/public/index.html"
```

The HTML contains the code, styling and historical aggregates. It works over HTTPS and as a local file with JavaScript enabled. It has no runtime package, GRID checkout, web API or network dependency. For static hosting, use `"$OPENING_DRILL/public"` as the web root and serve `index.html`.

- With NRG selected, inspect C Site to see the **A → C** variant and **C → C** control. The historical variant reached a plant in seven rounds across four series, with four wins and five plants by 0:50 remaining.
- Use **Copy both drills** or **Download .txt** to get Pair 1–5 and Round 1–10. Each pair contains the variant and control. The seed shuffles which pairs start with the variant, with each starting order used in two or three pairs. The card header shows the seed, and every round has fields for observed contact, plant site and time, first-kill side and win. The same opponent, series window and resolved route reproduce the same assignments.
- Switch to **Opponent defense → C-side observed** to see 32 defense rounds, 27 located contacts and eight C plants. The origin filter applies to the diagram. The card uses the whole opponent window.
- Select **Leviatán Esports → Any opening** for an equal-support hold. Choose **Inspect A** to see the 0/3 timing warning, then download the card. The warning appears at the bottom of the text file.
- The **Before Aug 30 cutoff** and **From Aug 30 cutoff** windows use the same Cloud9–NRG Lotus map start for every opponent. Use **All 11.00** to return to the full sample.

The diagram groups events by zone and draws schematic routes. The sample predates the 12.05 map changes. The drill is a feasibility test and has yet to be run with a team.

## Rebuild the historical demo

Use Git with Git LFS and Python 3.14 or later. Set `OPENING_DRILL` to this repository’s absolute path and `STL_DATA_DIR` to an absolute path for a separate GRID checkout. The first four commands set up that checkout once. Keep the generated full aggregate local.

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone --no-checkout https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git "$STL_DATA_DIR"
git -C "$STL_DATA_DIR" sparse-checkout set meta val val-ability-supplements
GIT_LFS_SKIP_SMUDGE=1 git -C "$STL_DATA_DIR" checkout --detach af2355877299e99b27e247951415e6fb5a40fc82
git -C "$STL_DATA_DIR" lfs pull --include='meta/**,val/**,val-ability-supplements/**' --exclude=''
python3.14 -B "$OPENING_DRILL/measure_plan_v6.py" --data "$STL_DATA_DIR" > "$OPENING_DRILL/recomputed.json"
python3.14 -B "$OPENING_DRILL/export_preview.py" --results "$OPENING_DRILL/recomputed.json" --output "$OPENING_DRILL/public/index.html"
python3.14 -B "$OPENING_DRILL/verify_preview.py" --results "$OPENING_DRILL/recomputed.json"
```

The export validator checks the public field allowlist and compares the baked aggregates and card text against the local app across 1,152 filter tuples. It also injects representative private fields into the source object and verifies that they stay out of the bundle.

## Develop and verify

The server binds to loopback. Give it the absolute results path for local GRID mode, or omit `--results` for a clearly labeled fictional fixture. Stop it with Ctrl+C.

```bash
python3.14 -B "$OPENING_DRILL/serve.py" --results "$OPENING_DRILL/recomputed.json" --port 8772
python3.14 -B "$OPENING_DRILL/verify_window.py"
python3.14 -B "$OPENING_DRILL/verify_schedule.py"
```

For the offline browser check, install Playwright and Chromium, then run `node "$OPENING_DRILL/check_public.cjs"` with `OPENING_DRILL_PLAYWRIGHT` set to the absolute path of the installed Playwright package if it is outside the checkout. The browser check exercises the flow, filters, hold guidance, warning, clipboard and repeatable text downloads at desktop and mobile widths.

In PyCharm Community, run the shared **Opening Drill · seeded scrim schedule** configuration with a Python 3.14+ interpreter. It checks the card with fictional data. The evidence includes the failing run, the edited Python scheduler, a breakpoint in the first pair and the passing run. The **Opening Drill · series window labels** configuration checks the cutoff wording. [PyCharm evidence](evidence/jetbrains.md)

## License and data

The original project code is [MIT licensed](LICENSE). The public app embeds only the aggregates used by its charts, filters and drill cards. The GRID event feeds, ability supplements, metadata, extracted datasets and full local aggregate are kept outside Git. Retrieve the original data from the official starter repository under its hackathon terms. Those terms govern GRID data, including restrictions on redistribution and use beyond the hackathon. [GRID license](https://github.com/cloud9esports/stl-hackathon-2026-grid-starter/blob/main/LICENSE.md) · [GRID repository guidance](https://github.com/cloud9esports/stl-hackathon-2026-grid-starter#keep-the-data-out-of-your-project-repo)
