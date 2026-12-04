import { drawFlow, renderFlow, zones } from "./flow.js";

const byId = id => document.getElementById(id);
const controls = Object.fromEntries([...document.querySelectorAll("select")].map(control => [control.name, control]));
const filters = { finish: "auto" };
const embedded = byId("opening-drill-data");
const preview = embedded ? JSON.parse(embedded.textContent) : null;
let requestId = 0;
let current = null;
const ratio = (a, b) => b ? `${a}/${b}` : "—";
const pp = value => value == null ? "—" : `${value > 0 ? "+" : ""}${value.toFixed(1)}`.replace("-", "−");
const interval = bounds => bounds ? `${pp(bounds[0])} to ${pp(bounds[1])} pp` : "—";
const escape = value => String(value).replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);

function withAliases(state, text) {
  for (const [name, alias] of Object.entries(state.aliases)) text = text.replaceAll(name, alias);
  return text;
}

function inspectOpenings(openings) {
  return `<div class="actions">${[...new Set(openings)].map(zone =>
    `<button class="secondary" type="button" data-opening="${escape(zone)}">Inspect ${escape(zone)}</button>`).join("")}</div>`;
}

function table(headers, rows) {
  const head = headers.map(value => `<th scope="col">${escape(value)}</th>`).join("");
  const body = rows.map(([label, ...values]) => `<tr class="${label === "Cloud9" ? "cloud9" : ""}">
    <th scope="row">${escape(label)}</th>${values.map(value => `<td>${escape(value)}</td>`).join("")}</tr>`).join("");
  return `<div class="table-scroll" tabindex="0" role="region" aria-label="${escape(headers[0])} table"><table>
    <thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function renderFinding(state) {
  const { predictability, bootstrap } = state;
  const own = predictability.Cloud9;
  const [local, localN] = own.c_contact_to_c;
  const [away, awayN] = own.away_contact_to_c;
  byId("local-rate").textContent = ratio(local, localN);
  byId("away-rate").textContent = ratio(away, awayN);
  byId("local-bar").style.width = `${localN ? 100 * local / localN : 0}%`;
  byId("away-bar").style.width = `${awayN ? 100 * away / awayN : 0}%`;
  byId("c-gap").textContent = `${pp(own.c_gap_pp)} pp`;
  byId("c-interval").textContent = interval(own.bootstrap.c_gap.interval_95_pp);
  byId("sample-note").textContent = withAliases(state, `Full Lotus 11.00 window · ${localN + awayN} located first contacts in ${own.attack_rounds} attack rounds · ${own.attack_series} series. Denominators include rounds without a plant.`);
  byId("compare").innerHTML = withAliases(state, `
    <h3>C plants by first-contact zone</h3>
    ${table(["Attack team", "At C", "Outside C", "Gap", "95% series interval", "Valid draws"],
      Object.entries(predictability).map(([team, row]) => [
        team, ratio(...row.c_contact_to_c), ratio(...row.away_contact_to_c), `${pp(row.c_gap_pp)} pp`,
        interval(row.bootstrap.c_gap.interval_95_pp), row.bootstrap.c_gap.valid_draws,
      ]))}
    <h3>Plant-site accuracy on held-out series</h3>
    ${table(["Attack team", "Frequency", "Uses contact", "Same zone", "Gain", "95% series interval"],
      Object.entries(predictability).map(([team, row]) => [
        team, ratio(row.blind_hits, row.rounds), ratio(row.contact_cue_hits, row.rounds), ratio(row.same_zone_hits, row.rounds),
        `${pp(row.cue_minus_blind_pp)} pp`, interval(row.bootstrap.gain.interval_95_pp),
      ]))}
    <p class="subtext">First contact uses the attacking player’s location at first cross-team damage within 20 seconds of barrier drop. Accuracy uses located contacts followed by a known plant. The gain interval resamples existing held-out predictions.</p>
    <p class="subtext">${bootstrap.draws.toLocaleString("en-US")} draws of whole series per team. Cloud9’s C gap was the largest of its three observed site gaps. The interval uses ${own.attack_series} Cloud9 series and does not adjust for choosing C. ${state.mode === "grid" ? " NRG shows a similar association, with an overlapping interval." : ""}</p>`);
}

function routeRows(entries) {
  return entries.map(entry => [
    entry.team ?? `${entry.opening} → ${entry.site}`, entry.series,
    ratio(entry.wins, entry.rounds), ratio(entry.plants_by_050, entry.rounds),
  ]);
}

function renderOutcomes(state) {
  const { focus, cloud9_outcomes: history, cast_comparison: casts } = state;
  const rows = [
    ["Same-side contact → target plant", history.home_to_site],
    ["Away contact → target plant", history.away_to_site],
    ["Away contact → another site", history.away_to_other_site],
    ["Away contact → no observed plant", history.away_without_plant],
  ].filter(([, sample]) => sample);
  const castTable = controls.source.value === "opponent" && casts.length ? table(
    ["NRG Shear sample", "Defense rounds", "Away contacts / located", "C plants / known plants after away"],
    casts.map(row => [row.label, row.rounds, ratio(row.away_contacts, row.contacts), ratio(row.c_after_away, row.known_plants_after_away)]),
  ) : "";
  byId("site-outcomes").innerHTML = withAliases(state, `<p class="subtext">Cloud9 outcomes for ${focus} Site in the selected window.</p>
    ${table(["Cloud9 combination", "Rounds", "Series", "Attack wins", "Plants by 0:50", "First kill A / D / unknown"],
        rows.map(([label, data]) => [label, data.rounds, data.series, ratio(data.wins, data.rounds),
          ratio(data.plants_by_050, data.rounds), ["attack", "defense", "unknown"].map(key => data[`first_kill_${key}`] ?? "—").join(" / ")]))}
    ${castTable}
    <p class="subtext">First contact is the attacker's zone on the first enemy damage within the first 20 seconds. Site totals include plants without a linked early contact. The diamond marks a pre-round Shear caster origin.</p>`);
}

function renderDecision(state) {
  const { decision, card_history: history, hold_options: options } = state;
  const { selected, tied_routes: ties, opponent_route: route } = decision;
  const badge = byId("decision-badge");
  badge.textContent = selected ? "Pair ready" : "On hold";
  badge.classList.toggle("hold", !selected);
  const block = byId("decision-content");

  if (!selected) {
    let next;
    if (ties.length) {
      next = `<p class="escape">Choose an opening to review the pair before exporting.</p>
        ${inspectOpenings(ties.map(row => row.opening))}`;
    } else if (options.length) {
      next = `<p class="escape"><strong>Closest routes:</strong> ${options.map(row =>
        `${escape(row.opening)} → ${row.site} (${row.series} series, ${row.rounds} round${row.rounds === 1 ? "" : "s"})`).join(" · ")}.</p>
        ${controls.opening.value === "Any" ? inspectOpenings(options.map(row => row.opening)) : ""}`;
    } else {
      const openingAdvice = controls.opening.value === "Any" ? "" : " or choose any opening";
      next = `<p class="escape">Broaden the series window${openingAdvice} to look for more support.</p>`;
    }
    block.innerHTML = withAliases(state, `<div class="warning"><h3>Hold the drill</h3>${escape(decision.reason)}</div>
      ${ties.length ? table(["Route", "Series", "Attack wins", "Plants by 0:50"], routeRows(ties)) : ""}
      ${next}${controls.period.value !== "all" ? '<button class="secondary" type="button" data-all-window>Inspect all 11.00</button>' : ""}`);
    return;
  }

  const { site, opening } = selected;
  const away = history.away_to_site;
  const local = history.home_to_site;
  block.innerHTML = withAliases(state, `
    <div class="variants">
      <div class="variant"><span>Variant</span><strong>${escape(opening)} → ${site}</strong><p>Open ${escape(opening)}, finish ${site} Site</p></div>
      <div class="variant control-variant"><span>Control</span><strong>${zones[site]} → ${site}</strong><p>Open ${zones[site]}, finish ${site} Site</p></div>
    </div>
    <p class="evidence">Attackers vs <strong>${escape(controls.opponent.value)}</strong> reached a plant on the variant in <strong>${route.rounds} rounds across ${route.series} series</strong>.</p>
    <p class="evidence"><strong>${ratio(route.wins, route.rounds)} attack wins</strong> · <strong>${ratio(route.plants_by_050, route.rounds)} plants by 0:50</strong> remaining</p>
    ${decision.warnings.map(note => `<div class="warning"><strong>${escape(note.title)}.</strong> ${escape(note.detail)}</div>`).join("")}
    <div class="pilot">
      <h3>What to measure</h3>
      <p>Target site planted by <strong>0:50 remaining</strong> per assigned round. Other sites and no plant count as misses.</p>
      <p class="subtext">Cloud9’s historical ${site} plants: ${ratio(away.wins, away.rounds)} attack wins from away contact, ${ratio(local.wins, local.rounds)} from same-side contact.</p>
    </div>
    <details class="disclosure"><summary>Attacker results &amp; drill instructions</summary>
      ${table(["Attacking team", "Series", "Attack wins", "Plants by 0:50"], routeRows(route.attackers))}
      <p class="subtext">${route.plant_clock_unknown} missing plant clocks. Keep the same buy, lineup and defensive setup within each pair. Follow the exported order and conceal it from defense. Record first contact, plant site and time (or no plant), first-kill side and the round result.</p>
    </details>`);
}

function filterQuery() {
  const selections = Object.fromEntries(Object.entries(controls).map(([name, control]) => [name, control.value]));
  return new URLSearchParams({ ...selections, ...filters });
}

function staticState(query) {
  const period = preview.periods[query.get("period")];
  const opponent = query.get("opponent");
  const sample = period.opponents[opponent];
  const selection = sample.decisions[query.get("opening")];
  const finish = query.get("finish");
  const focus = finish === "auto" ? selection.focus : finish;
  const origin = opponent === "NRG" ? query.get("origin") : "any";
  const map = query.get("source") === "cloud9" ? period.cloud9 : sample.maps[origin];
  return {
    ...preview.finding, ...selection, focus, map,
    cloud9_outcomes: period.outcomes[focus],
    card_history: selection.decision.selected ? period.outcomes[selection.decision.selected.site] : null,
    cast_comparison: opponent === "NRG" ? period.casts : [],
    mode: "grid", aliases: {},
  };
}

async function fetchState(query) {
  const response = await fetch(`/api/state?${query}`);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

async function load() {
  const id = ++requestId;
  current = null;
  byId("copy").disabled = byId("download").disabled = true;
  byId("export-status").textContent = "";
  byId("request-error").hidden = true;
  const query = filterQuery();
  try {
    const state = preview ? staticState(query) : await fetchState(query);
    if (id !== requestId) return;
    current = state;
    if (id === 1 || byId("local-rate").textContent === "—") renderFinding(state);
    const originApplicable = controls.source.value === "opponent" && controls.opponent.value === "NRG";
    byId("origin-control").hidden = !originApplicable;
    renderFlow(state, controls.opponent.value);
    renderOutcomes(state);
    renderDecision(state);
    byId("copy").disabled = byId("download").disabled = !state.card;
  } catch (error) {
    if (id !== requestId) return;
    current = null;
    byId("decision-badge").textContent = "Unavailable";
    const notice = byId("request-error");
    notice.textContent = `Unable to load the current selection (${error.message}). Retry by changing a filter or reloading.`;
    notice.hidden = false;
  }
}

for (const [name, control] of Object.entries(controls)) {
  control.addEventListener("change", () => {
    if (["opening", "opponent", "period"].includes(name)) filters.finish = "auto";
    if (controls.source.value !== "opponent" || controls.opponent.value !== "NRG") controls.origin.value = "any";
    load();
  });
}
for (const button of document.querySelectorAll("[data-site]")) {
  button.addEventListener("click", () => { filters.finish = button.dataset.site; load(); });
}
byId("decision-content").addEventListener("click", event => {
  const opening = event.target.closest("[data-opening]");
  const allWindow = event.target.closest("[data-all-window]");
  if (opening) controls.opening.value = opening.dataset.opening;
  else if (allWindow) controls.period.value = "all";
  else return;
  filters.finish = "auto";
  load();
  (opening ? controls.opening : controls.period).focus();
});
byId("compare-button").addEventListener("click", event => {
  const expanded = byId("compare").hidden;
  byId("compare").hidden = !expanded;
  event.currentTarget.setAttribute("aria-expanded", String(expanded));
});
byId("copy").addEventListener("click", async () => {
  const state = current;
  if (!state?.card) return;
  try {
    await navigator.clipboard.writeText(state.card);
    if (state === current) byId("export-status").textContent = "Both drills copied.";
  } catch {
    if (state === current) byId("export-status").textContent = "Clipboard unavailable. Download both drills.";
  }
});
byId("download").addEventListener("click", () => {
  if (!current?.card) return;
  const link = document.createElement("a");
  const file = new Blob([current.card, "\n"], { type: "text/plain;charset=utf-8" });
  link.href = URL.createObjectURL(file);
  link.download = "opening-drill-scrim-pair.txt";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  byId("export-status").textContent = "Download requested.";
});
new ResizeObserver(() => { if (current) drawFlow(current); }).observe(byId("flow-board"));
load();
