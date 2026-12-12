"""Local operations dashboard: one page over the ingested SQLite store.

    python -m ground_segment.dashboard            # http://127.0.0.1:8081/
"""
from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import db
from .client import SpaceRaceClient

_whoami = {"at": 0.0, "data": {}}


def _score() -> dict:
    """Net value and asset value come from whoami ($0); cached for 10 s."""
    if time.time() - _whoami["at"] > 10:
        try:
            w = SpaceRaceClient().whoami()
            _whoami["data"] = {k: w.get(k) for k in ("net_economic_value", "physical_off_earth_assets_value")}
        except Exception:
            pass
        _whoami["at"] = time.time()
    return _whoami["data"]


def snapshot() -> dict:
    conn = db.connect()
    rows = conn.execute(
        "SELECT tick, payload_json FROM stream_packets WHERE kind='telemetry_pulse' ORDER BY tick DESC LIMIT 901"
    ).fetchall()[::-1]
    series, prev = [], None
    for tick, pj in rows:
        rev = json.loads(pj).get("beamed_power_revenue_usd")
        if rev is not None and prev is not None:
            series.append([tick, round(rev - prev, 1)])
        prev = rev if rev is not None else prev
    last = json.loads(rows[-1][1]) if rows else {}
    tick = last.get("tick", 0)
    stations = [
        {"label": a.get("label"), "health": a.get("health"), "temp_k": a.get("bus_temp_k"),
         "link": a.get("link_tier"), "fault": bool(a.get("has_fault"))}
        for a in last.get("assemblies", [])
    ]
    try:
        camps = [dict(zip(("id", "state", "station", "detail"), r)) for r in conn.execute(
            "SELECT id, state, station_id, detail FROM campaigns ORDER BY rowid")]
    except Exception:
        camps = []
    # Read receipts across stream epochs: a server restart starts a new epoch but history still matters here.
    receipts = [{"tick": t, "ok": bool(ok), "summary": str(summ)[:150]} for t, ok, summ in conn.execute(
        "SELECT tick, ok, summary FROM action_receipts ORDER BY tick DESC, seq DESC LIMIT 10")]
    events = [{"tick": e.get("tick"), "severity": e.get("severity"), "message": str(e.get("message"))[:150]}
              for e in db.events_since(max(0, tick - 300))][-6:][::-1]
    history: dict[str, dict] = {}
    for t, pj in conn.execute("SELECT tick, payload_json FROM stream_packets WHERE kind='telemetry_pulse' ORDER BY tick"):
        for a in json.loads(pj).get("assemblies", []):
            label = a.get("label") or ""
            if label.startswith("beam") or label.startswith("yard"):
                h = history.setdefault(label, {"label": label, "first_tick": t})
                h["last_tick"] = t
    for h in history.values():
        h["lost"] = h["last_tick"] < tick - 5
    recent = [d for _, d in series[-20:]]
    epoch, last_seq = db.cursor()
    return {
        "tick": tick, "cash": last.get("cash"), "revenue_total": last.get("beamed_power_revenue_usd"),
        "rev_per_tick": round(sum(recent) / len(recent), 1) if recent else None,
        "score": _score(), "stations": stations, "station_history": list(history.values()), "campaigns": camps, "receipts": receipts, "events": events,
        "series": series, "stream": {"epoch": epoch, "last_seq": last_seq,
                                     "packets": conn.execute("SELECT COUNT(*) FROM stream_packets").fetchone()[0]},
    }


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Ground segment</title>
<style>
:root{--surface:#ffffff;--page:#f6f6f6;--ink:#191919;--ink2:#666666;--grid:#e7e7e7;--series:#257de0;
--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d}
@media (prefers-color-scheme:dark){:root{--surface:#191919;--page:#101010;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--series:#338ced}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:14px/1.45 system-ui,sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px}
h1{font-size:18px;margin:0 0 2px}h2{font-size:14px;margin:0 0 10px;font-weight:600}
.sub{color:var(--ink2);font-size:12px;margin-bottom:16px}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:12px}
.card{background:var(--surface);border-radius:10px;padding:14px 16px}
.tile .k{color:var(--ink2);font-size:12px}.tile .v{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:2px}
.grid2{display:grid;grid-template-columns:3fr 2fr;gap:12px;margin-bottom:12px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{color:var(--ink2);font-weight:500;font-size:12px;text-align:left;padding:4px 8px 6px 0;border-bottom:1px solid var(--grid)}
td{padding:6px 8px 6px 0;border-bottom:1px solid var(--grid);vertical-align:middle}
td.n,th.n{text-align:right}
.bar{display:inline-block;width:90px;height:6px;background:var(--grid);border-radius:3px;vertical-align:middle;margin-right:8px;overflow:hidden}
.bar i{display:block;height:100%;border-radius:3px}
.st{white-space:nowrap}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;vertical-align:baseline}
.log{font:12px/1.5 ui-monospace,monospace;color:var(--ink2)}.log b{color:var(--ink);font-weight:500}
#chartwrap{position:relative}svg text{fill:var(--ink2);font:11px system-ui,sans-serif}
#tip{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--grid);border-radius:6px;padding:5px 8px;font-size:12px;display:none;box-shadow:0 2px 8px rgba(0,0,0,.15)}
details{margin-top:8px;color:var(--ink2);font-size:12px}
</style></head><body><main>
<h1>Ground segment</h1><div class="sub" id="sub">connecting…</div>
<div class="tiles" id="tiles"></div>
<div class="grid2">
 <div class="card"><h2>Revenue per tick, last 900 ticks (USD)</h2><div id="chartwrap"><svg id="chart" width="100%" height="230"></svg><div id="tip"></div></div>
  <details><summary>Table view (last 20 ticks)</summary><div id="tbl" class="log"></div></details></div>
 <div class="card"><h2>Stations</h2><table id="stations"></table></div>
</div>
<div class="grid2">
 <div class="card"><h2>Latest receipts</h2><div class="log" id="receipts"></div><h2 style="margin-top:14px">Recent events</h2><div class="log" id="events"></div></div>
 <div class="card"><h2>Launch campaigns</h2><table id="camps"></table></div>
</div></main><script>
const $=id=>document.getElementById(id), usd=v=>v==null?'–':'$'+Math.round(v).toLocaleString();
const esc=s=>String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function status(h){if(h==null)return['–','var(--ink2)','○'];if(h>=.8)return['Good','var(--good)','●'];if(h>=.5)return['Warning','var(--warning)','▲'];if(h>.05)return['Serious','var(--serious)','◆'];return['Wreck','var(--critical)','✕']}
let S=[];
function draw(){const svg=$('chart'),W=svg.clientWidth,H=230,l=46,r=10,t=8,b=24;if(!S.length){svg.innerHTML='';return}
 const ys=S.map(d=>d[1]),ymax=Math.max(10,...ys)*1.08,x=i=>l+(W-l-r)*i/(S.length-1||1),y=v=>t+(H-t-b)*(1-v/ymax);
 let g='';for(let k=0;k<=4;k++){const v=ymax*k/4;g+=`<line x1="${l}" x2="${W-r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)" stroke-width="1"/><text x="${l-6}" y="${y(v)+4}" text-anchor="end">${Math.round(v).toLocaleString()}</text>`}
 [0,Math.floor(S.length/2),S.length-1].forEach(i=>{g+=`<text x="${x(i)}" y="${H-6}" text-anchor="${i==0?'start':i==S.length-1?'end':'middle'}">tick ${S[i][0]}</text>`});
 const p=S.map((d,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(d[1]).toFixed(1)).join(' ');
 svg.innerHTML=g+`<path d="${p}" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round"/><line id="ch" y1="${t}" y2="${H-b}" stroke="var(--ink2)" stroke-width="1" visibility="hidden"/><circle id="cd" r="4" fill="var(--series)" stroke="var(--surface)" stroke-width="2" visibility="hidden"/>`;
 svg.onmousemove=e=>{const bx=svg.getBoundingClientRect(),i=Math.max(0,Math.min(S.length-1,Math.round((e.clientX-bx.left-l)/((W-l-r)/(S.length-1||1)))));
  const cx=x(i),cy=y(S[i][1]);$('ch').setAttribute('x1',cx);$('ch').setAttribute('x2',cx);$('ch').setAttribute('visibility','visible');
  const c=$('cd');c.setAttribute('cx',cx);c.setAttribute('cy',cy);c.setAttribute('visibility','visible');
  const tip=$('tip');tip.style.display='block';tip.style.left=Math.min(W-150,cx+10)+'px';tip.style.top=Math.max(0,cy-34)+'px';tip.innerHTML=`<b>${usd(S[i][1])}</b> per tick<br>tick ${S[i][0]}`};
 svg.onmouseleave=()=>{$('tip').style.display='none';$('ch').setAttribute('visibility','hidden');$('cd').setAttribute('visibility','hidden')}}
async function tick(){let d;try{d=await (await fetch('/api')).json()}catch(e){$('sub').textContent='dashboard server not reachable';return}
 const st=d.stations.filter(s=>s.health!=null),alive=st.filter(s=>s.health>.05).length;
 const hist=d.station_history||(window.SNAPSHOT&&window.SNAPSHOT.station_history)||[];
 $('sub').textContent=`stream epoch ${d.stream.epoch} · last seq ${d.stream.last_seq} · ${d.stream.packets.toLocaleString()} packets stored`;
 $('tiles').innerHTML=[['Tick',d.tick.toLocaleString()],['Cash',usd(d.cash)],['Net economic value',usd(d.score.net_economic_value)],['Revenue per tick',usd(d.rev_per_tick)],['Stations alive',alive+' of '+Math.max(st.length,hist.length)]]
  .map(([k,v])=>`<div class="card tile"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
 $('stations').innerHTML='<tr><th>Station</th><th>Health</th><th>Status</th><th class="n">Bus K</th><th>Link</th></tr>'+d.stations.map(s=>{const [lab,col,ic]=status(s.health);
  return `<tr><td>${esc(s.label)}</td><td><span class="bar"><i style="width:${Math.round((s.health||0)*100)}%;background:${col}"></i></span>${s.health==null?'–':Math.round(s.health*100)+'%'}</td><td class="st"><span style="color:${col}">${ic}</span> ${lab}</td><td class="n">${s.temp_k==null?'–':Math.round(s.temp_k)}</td><td>${esc((s.link||'–').replace(/_/g,' '))}</td></tr>`}).join('');
 if(!d.stations.length&&hist.length){$('stations').innerHTML='<tr><th>Station</th><th class="n">Deployed</th><th class="n">Lost</th><th>Status</th></tr>'+hist.map(h=>`<tr><td>${esc(h.label)}</td><td class="n">tick ${h.first_tick}</td><td class="n">tick ${h.last_tick}</td><td class="st"><span style="color:var(--critical)">✕</span> Lost to debris</td></tr>`).join('')}
 $('camps').innerHTML='<tr><th>Campaign</th><th>State</th><th>Station</th></tr>'+d.campaigns.map(c=>`<tr><td>${esc(c.id)}</td><td>${esc(c.state)}</td><td>${esc(c.station||'–')}</td></tr>`).join('');
 $('receipts').innerHTML=d.receipts.map(r=>`<div><b>${r.tick}</b> ${r.ok?'ok':'<b>REJECTED</b>'} · ${esc(r.summary)}</div>`).join('')||'none';
 $('events').innerHTML=d.events.map(e=>`<div><b>${e.tick}</b> ${esc(e.severity||'')} · ${esc(e.message)}</div>`).join('')||'none';
 S=d.series;$('tbl').innerHTML=S.slice(-20).reverse().map(x=>`tick ${x[0]}: ${usd(x[1])}`).join('<br>');draw()}
tick();setInterval(tick,2500);addEventListener('resize',draw);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def do_GET(self):
        if self.path.startswith("/api"):
            try:
                body, code = json.dumps(snapshot()).encode(), 200
            except Exception as exc:
                body, code = json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode(), 500
            ctype = "application/json"
        elif self.path in ("/", "/index.html"):
            body, code, ctype = PAGE.encode(), 200, "text/html; charset=utf-8"
        else:
            body, code, ctype = b"not found", 404, "text/plain"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8081)
    a = ap.parse_args(argv)
    print(f"dashboard on http://{a.host}:{a.port}/", flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
