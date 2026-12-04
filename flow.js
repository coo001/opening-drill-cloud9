export const zones = { C: "C", B: "B/Mid", A: "A" };

const sitePositions = { C: [.19, .35], B: [.50, .42], A: [.81, .30] };
const contactPositions = { C: [.19, .79], B: [.50, .83], A: [.81, .75] };
const zoneLayer = document.getElementById("flow-zones");
const canvas = document.getElementById("flow-lines");

for (const site of Object.keys(zones)) {
  for (const [attribute, positions] of [["site", sitePositions], ["contact", contactPositions]]) {
    const node = zoneLayer.querySelector(`[data-${attribute}="${site}"]`);
    const [x, y] = positions[site];
    Object.assign(node.style, { left: `${100 * x}%`, top: `${100 * y}%` });
  }
}

export function drawFlow({ map, decision, focus }) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const context = canvas.getContext("2d");
  context.scale(dpr, dpr);
  context.lineCap = "round";
  context.lineJoin = "round";

  // Original zone schematic, independent of the event coordinate system.
  const outline = [
    [.07,.31],[.15,.21],[.30,.21],[.40,.30],[.44,.24],[.58,.24],[.63,.31],
    [.70,.18],[.89,.18],[.94,.28],[.89,.43],[.93,.62],[.91,.78],[.78,.87],
    [.66,.84],[.59,.94],[.41,.94],[.34,.86],[.16,.89],[.10,.79],[.12,.66],[.07,.52],
  ];
  context.beginPath();
  for (const [x, y] of outline) context.lineTo(x * width, y * height);
  context.closePath();
  context.fillStyle = "#172b38";
  context.strokeStyle = "#345467";
  context.lineWidth = 1.5;
  context.fill();
  context.stroke();

  const flows = [];
  for (const site of Object.keys(zones)) {
    for (const [start, zone] of Object.entries(zones)) {
      const count = map.routes[site][zone];
      if (!count) continue;
      const chosen = decision.selected;
      const emphasis = chosen?.site === site && chosen.opening === zone ? 2
        : chosen?.site === site && start === site ? 1 : 0;
      flows.push({ site, start, count, emphasis });
    }
  }
  flows.sort((a, b) => a.emphasis - b.emphasis);
  for (const { site, start, count, emphasis } of flows) {
    const plant = zoneLayer.querySelector(`[data-site="${site}"]`);
    const contact = zoneLayer.querySelector(`[data-contact="${start}"]`);
    const [fromX, fromY] = contactPositions[start];
    const [toX, toY] = sitePositions[site];
    let x1 = fromX * width;
    let y1 = fromY * height - contact.offsetHeight / 2;
    const x2 = toX * width;
    let y2 = toY * height + plant.offsetHeight / 2 + 3;
    context.strokeStyle = context.fillStyle = ["#92aabb", "#ffc380", "#71e2f1"][emphasis];
    context.globalAlpha = emphasis ? 1 : site === focus ? .76 : .30;
    context.lineWidth = 1 + .51 * count;
    context.setLineDash(emphasis === 1 ? [6, 5] : []);
    context.beginPath();
    let arrowDirection = -1;
    if (start === "A" && site === "C") {
      x1 += contact.offsetWidth / 2;
      y1 = fromY * height;
      y2 = toY * height - plant.offsetHeight / 2 - 4;
      const right = width * .893;
      const top = height * .247;
      context.moveTo(x1, y1);
      context.quadraticCurveTo(right, y1, right, y1 - 15);
      context.lineTo(right, top + 12);
      context.quadraticCurveTo(right, top, right - 12, top);
      context.bezierCurveTo(width * .71, top, width * .68, height * .334, width * .57, height * .33);
      context.bezierCurveTo(width * .40, height * .36, width * .39, height * .254, x2 + 12, top);
      context.quadraticCurveTo(x2, top, x2, y2 - 3);
      context.lineTo(x2, y2);
      arrowDirection = 1;
    } else {
      const edgeOffset = start === site ? 0 : (fromX < toX ? -12 : 12);
      const rise = (y1 - y2) * .7;
      context.moveTo(x1, y1);
      context.bezierCurveTo(x1, y1 - rise, x2 + edgeOffset, y2 + rise, x2 + edgeOffset, y2);
    }
    context.stroke();
    context.setLineDash([]);
    const endX = start === "A" && site === "C" || start === site ? x2 : x2 + (fromX < toX ? -12 : 12);
    context.beginPath();
    context.moveTo(endX, y2 + arrowDirection * 2);
    context.lineTo(endX - 3.6, y2 - arrowDirection * 5);
    context.lineTo(endX + 3.6, y2 - arrowDirection * 5);
    context.closePath();
    context.fill();
  }
}

export function renderFlow(state, opponent) {
  const { map, decision, focus, opponent_rounds: opponentRounds } = state;
  const originMap = Object.fromEntries(map.origins.map(origin => [origin.zone, origin.rounds]));
  const located = Object.values(zones).reduce((total, zone) => total + map.contact[zone], 0);
  const originOn = map.origin_filter !== "any";
  const summary = document.getElementById("flow-summary");
  summary.textContent = originOn
    ? `${map.label} · ${map.rounds} defense rounds · ${located} located first contacts · ${map.plants.C} C Site plants`
    : `${map.label} · ${map.rounds} rounds · ${map.series} series · ${located} located first contacts`;
  const scope = document.getElementById("flow-scope");
  scope.textContent = originOn
    ? `Diagram uses the ${map.rounds}-round origin filter. Scrim selection uses all ${opponentRounds} ${opponent} defense rounds in this window.`
    : "Schematic rotation lines connect observed contact and plant zones.";
  if (originOn) scope.textContent += " Routes are schematic.";
  for (const [name, alias] of Object.entries(state.aliases)) {
    summary.textContent = summary.textContent.replaceAll(name, alias);
    scope.textContent = scope.textContent.replaceAll(name, alias);
  }
  document.getElementById("origin-legend").hidden = !map.origins.length;

  for (const [site, zone] of Object.entries(zones)) {
    const plant = zoneLayer.querySelector(`[data-site="${site}"]`);
    plant.setAttribute("aria-pressed", site === focus);
    plant.setAttribute("aria-label", `${site} Site, ${map.plants[site]} plants`);
    plant.querySelector("strong").textContent = map.plants[site];
    zoneLayer.querySelector(`[data-contact="${site}"] strong`).textContent = map.contact[zone];
  }
  for (const site of ["C", "B"]) {
    const origin = document.getElementById(`origin-${site.toLowerCase()}`);
    origin.hidden = !originMap[site];
    origin.title = `${site}-side ${state.aliases.Shear ?? "Shear"} origin observed in ${originMap[site] ?? 0} rounds`;
    origin.setAttribute("role", "img");
    origin.setAttribute("aria-label", origin.title);
  }
  const selection = document.getElementById("route-summary");
  const title = document.createElement("strong");
  title.textContent = `Into ${focus} Site`;
  const routeRows = Object.entries(zones).map(([, zone]) => {
    const row = document.createElement("span");
    const tag = decision.selected?.site === focus
      ? decision.selected.opening === zone ? " · variant" : zones[focus] === zone ? " · control" : ""
      : "";
    row.textContent = `${zone} → ${focus} · ${map.routes[focus][zone]}${tag}`;
    return row;
  });
  selection.replaceChildren(title, ...routeRows);
  drawFlow(state);
}
