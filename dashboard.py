"""Dark NOC dashboard on top of the existing API. Run: python dashboard.py"""
from app import app

PAGE = """<!doctype html>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>NETWATCH</title>
<style>
body{margin:0;display:flex;min-height:100vh;background:#0b1220;color:#e6ecf8;font:14px system-ui,sans-serif}
nav{width:180px;background:#111a2e;padding:20px 12px}
nav h2{color:#5b9dff;margin:0 8px 20px}
nav button{display:block;width:100%;text-align:left;margin-bottom:6px;border:0;background:none}
button,input,select{padding:9px 12px;border-radius:6px;border:1px solid #2a3858;background:#17223b;color:#e6ecf8;cursor:pointer}
nav button.on{background:#2457c5}
main{flex:1;padding:24px;min-width:0}
.page{display:none}.page.on{display:block}
#cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.box{background:#131d33;border:1px solid #22304f;border-radius:10px;padding:16px;margin-bottom:16px;overflow:auto}
.box b{display:block;font-size:26px;margin-top:6px;color:#7fb2ff}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:8px;border-bottom:1px solid #22304f}
#grid{display:grid;grid-template-columns:repeat(30,1fr);gap:3px}
#grid div{aspect-ratio:1;border-radius:3px;cursor:pointer}
#slider{width:100%}
</style>
<nav><h2>NETWATCH</h2>
<button data-page="overview" class="on">Overview</button>
<button data-page="incidents">Incidents</button>
<button data-page="monitor">Cell Monitor</button>
<button data-page="sleeping">Sleeping Cells</button></nav>
<main>
<section id="overview" class="page on"><h1>Network overview, 48 hours</h1><div id="cards"></div>
<div class="box"><h3>Average cell load (%)</h3><canvas id="chart" width="1100" height="220" style="width:100%"></canvas></div></section>
<section id="incidents" class="page"><h1>Incidents (UTC)</h1>
<p><select id="type"><option>All</option><option>Planned</option><option>Unplanned</option></select>
<input id="site" placeholder="Search site ID"></p><div class="box"><table id="itable"></table></div></section>
<section id="monitor" class="page"><h1>Cell monitor</h1>
<p>Green: working. Red: down. Grey: missing. Yellow: sleeping suspect.</p>
<input id="slider" type="range" min="0" max="575" value="0"><h3 id="time"></h3>
<div class="box" id="detail">Click a square for details.</div><div class="box"><div id="grid"></div></div></section>
<section id="sleeping" class="page"><h1>Sleeping-cell suspects</h1><div class="box"><table id="stable"></table></div></section>
</main>
<script>
const $ = id => document.getElementById(id);
const get = name => fetch("/api/" + name).then(r => r.json());
const when = s => s.slice(5, 16).replace("T", " ");
document.querySelectorAll("nav button").forEach(b => b.onclick = () => {
  document.querySelectorAll("nav button, .page").forEach(e => e.classList.remove("on"));
  b.classList.add("on"); $(b.dataset.page).classList.add("on");
});
function table(id, heads, rows) {
  $(id).textContent = "";
  [heads, ...rows].forEach((values, n) => {
    const tr = $(id).insertRow();
    values.forEach(v => {
      const c = document.createElement(n ? "td" : "th");
      c.textContent = v ?? "-"; tr.appendChild(c);
    });
  });
}
Promise.all(["summary", "incidents", "suspects", "heatmap"].map(get)).then(([sum, inc, sus, map]) => {
  const names = Object.keys(map.cells);
  [["Total cells", names.length], ["Traffic (GB)", sum.total_traffic_gb],
   ["Unplanned incidents", sum.unplanned_incidents], ["Planned incidents", sum.planned_incidents],
   ["Sleeping suspects", sum.sleeping_cells.length], ["Mean PRB (%)", sum.mean_prb_percent]
  ].forEach(([label, value]) => {
    const card = document.createElement("div"), b = document.createElement("b");
    card.className = "box"; card.textContent = label; b.textContent = value;
    card.appendChild(b); $("cards").appendChild(card);
  });

  function showIncidents() {
    const type = $("type").value, text = $("site").value.trim().toUpperCase();
    table("itable", ["Site", "Cells", "Start", "End", "Type", "Ticket"], inc.incidents
      .filter(i => (type === "All" || i.classification === type) && i.site_id.includes(text))
      .map(i => [i.site_id, i.cells.join(", "), when(i.start), when(i.end), i.classification, i.ticket]));
  }
  $("type").onchange = $("site").oninput = showIncidents;
  showIncidents();

  table("stable", ["Cell", "From", "To", "Day 1 traffic (MB)", "Day 2 traffic (MB)", "Why flagged"],
    sus.suspects.map(s => [s.cell_id, when(s.from), when(s.to), s.day1_mb, s.day2_mb,
      "Available for " + s.minutes + " quiet minutes"]));

  const time = x => when(new Date(Date.parse(map.start) + x * 300000).toISOString());
  const state = c => c === "x" ? ["Down", "#e5484d"] : c === "z" ? ["Sleeping suspect", "#f5c518"] :
    c === "." ? ["Missing reading", "#5b6478"] : ["Working, PRB " + c * 10 + "-" + (c * 10 + 10) + "%", "#2fae66"];
  let selected = null;
  const squares = names.map(name => {
    const d = document.createElement("div");
    d.onclick = () => { selected = name; update(); };
    $("grid").appendChild(d);
    return d;
  });
  function update() {
    const x = Number($("slider").value);
    $("time").textContent = time(x) + " UTC";
    names.forEach((name, n) => {
      const s = state(map.cells[name][x]);
      squares[n].style.background = s[1];
      squares[n].title = name + ": " + s[0];
    });
    if (selected) $("detail").textContent = "Cell " + selected + " | Site " + selected.split("-")[0] +
      " | " + state(map.cells[selected][x])[0];
  }
  $("slider").oninput = update;
  update();

  const g = $("chart").getContext("2d");
  g.strokeStyle = "#5b9dff"; g.fillStyle = "#9fb0d0"; g.lineWidth = 2; g.beginPath();
  for (let x = 0; x < 576; x++) {
    const v = names.map(n => map.cells[n][x]).filter(c => c >= "0" && c <= "9");
    const load = v.reduce((a, c) => a + Number(c) * 10 + 5, 0) / (v.length || 1);
    g.lineTo(40 + x * 1.8, 190 - load * 1.8);
  }
  g.stroke();
  for (let p = 0; p <= 100; p += 25) g.fillText(p, 8, 194 - p * 1.8);
  for (let x = 0; x < 576; x += 72) g.fillText(time(x), 40 + x * 1.8, 210);
});
</script>
"""


@app.get("/dashboard")
def dashboard():
    return PAGE

app.view_functions["page"] = dashboard
if __name__ == "__main__":
    app.run(port=5000)