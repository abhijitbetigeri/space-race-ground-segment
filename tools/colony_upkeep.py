"""Would care for what we own, or sales of what we hold, beat growth? Repair, retirement, exports and services. Offline.

    .venv/bin/python -m tools.colony_upkeep

Everything private (receipts, standings, stock) is read from the frame at run time; nothing of it is written here.
Stress names: "credit .5" halves what hardware scores against its list price (or, for a repair, what the repair returns);
"prices -20%" cuts what is sold, or the score gained, by a fifth while costs stay.
"""
import json
import math
import re
import sqlite3
import statistics

from company import capital, designs as D, mine as lunar
from tools import orbital_p0
from tools.colony_frame import load, option

ASK = 1.07                  # half of the 14% spread, on top of the mid price
PARTS_PER_HEALTH = .5       # of a unit's own parts, for health 0 to 1. Seen on four designs: 4.95/9.9, 3.1/6.2, 82.5/166, 22.1/44
WORK = 5.5e-5*5             # health lost per tick at full duty
SURFACE = .08               # share of the base price that stock on the ground scores
SURFACE_CREDIT = .99        # of list price, for machines at the ridge. Not isolated: seen between .89 and 1.09
PACE = 5_600                # ticks back over which the pace of wear is read
LEAD = 30                   # ticks before the horizon at which a last repair round starts
REPAIRS_PER_TICK = 40       # one order of ours; done many times
RETURN_T = 50.              # the most a return ship brings down
NONEXPORT = .5              # what Earth pays for ordinary goods landed there, against its own mid price
RETURN_FACTOR = 1.1         # a return ship against an ordinary supply flight
REPAIR = re.compile(r"robotic repair restored (\S+) to (\d+)% \(\+(\d+)%.*?([\d.]+)t parts")
PARTS = {D.BANK: 8.3, D.YARD: 11., D.HUB_POWER: 6.2, D.HUB_COMPUTE: 9.9}     # tonnes of parts in one unit, from the catalog
KIND = {"compute": D.HUB_COMPUTE, "power": D.HUB_POWER, "yard": D.YARD, "other": D.BANK}
EXPORTS = {"zblan_fiber": "fiber", "zero_g_semiconductors": "semiconductors", "zero_g_biopharma": "biopharma"}


def ols(X, Y):
    """Least squares without an intercept: coefficients and their standard errors."""
    n = len(X[0])
    if len(X) <= n:
        raise ValueError("too few windows")
    A = [[sum(r[i]*r[j] for r in X) for j in range(n)]+[float(i == k) for k in range(n)] for i in range(n)]
    for i in range(n):
        if abs(A[i][i]) < 1e-12:
            raise ValueError("windows do not differ")
        A[i] = [v/A[i][i] for v in A[i]]
        for j in range(n):
            if j != i:
                A[j] = [v-A[j][i]*w for v, w in zip(A[j], A[i])]
    inv = [r[n:] for r in A]
    b = [sum(r[i]*y for r, y in zip(X, Y)) for i in range(n)]
    c = [sum(p*q for p, q in zip(row, b)) for row in inv]
    var = sum((y-sum(p*q for p, q in zip(c, r)))**2 for r, y in zip(X, Y))/(len(Y)-n)
    return c, [math.sqrt(max(0., var*inv[i][i])) for i in range(n)]


def repairs(rows):
    """(tick, assembly, health given back, tonnes of parts) from finished orders: rows of (actions, receipts)."""
    out = []
    for _, receipts in rows:
        for r in json.loads(receipts or "[]"):
            m = REPAIR.search(r.get("summary") or "") if r.get("ok") is True else None
            if m:
                out.append((r["tick"], m[1], int(m[3])/100, float(m[4])))
    return out


def owner(given, parts, sizes):
    """List value of the assembly behind a repair, told by its parts per unit of health. sizes: [(units, kind)]."""
    ratio = parts/given
    n, kind = min(sizes, key=lambda s: abs(math.log(ratio/(PARTS_PER_HEALTH*s[0]*PARTS[s[1]]))))
    return n*D.STATIONS[kind]["list_usd"]


def wear(done, scores, sizes, last, recent=0):
    """What the hardware score loses per tick when nothing is repaired, and what one dollar of list value restored gives back.
    scores: [(tick, physical assets)]. Windows after `last` hold lunar building and are left out. The pace of wear is read from
    repairs since `recent` only: before that, debris did much of the damage."""
    X, Y = [], []
    fixed = [(t, h*owner(h, p, sizes)) for t, _, h, p in done if h > 0 and p > 0]
    for (a, p), (b, q) in zip(scores, scores[1:]):
        if b <= last and 10 < b-a < 60:
            X.append([b-a, sum(v for t, v in fixed if a < t <= b)])
            Y.append(q-p)
    (loss, back), (e1, e2) = ols(X, Y)
    seen, rates = {}, []
    for t, who, given, _ in sorted(done):
        if t < recent:
            continue
        if who in seen and t > seen[who]:
            rates.append(given/(t-seen[who]))
        seen[who] = t
    net = sum(Y)/sum(x[0] for x in X)
    return dict(loss_per_tick=-loss, loss_error=e1, returned=back, returned_error=e2, windows=len(Y), net_per_tick=net,
                preventable=min(1., max(0., 1-max(0., -net)/-loss)) if loss < 0 else None,
                health_per_tick=statistics.median(rates) if rates else None)


def ledger(frame):
    db = sqlite3.connect(frame["ledger"].resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        done = repairs(db.execute("select actions,receipts from orders where state='done' and actions like '%repair_assembly%' and tick>?",
                                  (frame["tick"]-20_000,)))
        first = frame["tick"]
        for (t,) in db.execute("select tick from orders where planner='mine' order by tick desc"):
            if first-t > 1_000:
                break
            first = t
        flights = [s for (s,) in db.execute("select spent from commitments where name glob 'f[0-9]*' and spent>0 order by tick desc limit 60")]
        sent = [r.get("ok") is True for a, rs in db.execute("select actions,receipts from orders where planner='flight' and actions like '%launch_transit%'")
                for x, r in zip(json.loads(a), json.loads(rs or "[]")) if x["kind"] == "launch_transit"]
    finally:
        db.close()
    db = sqlite3.connect((frame["directory"]/"decisions.db").resolve().as_uri()+"?mode=ro", uri=True)
    try:
        us = frame["config"]["company_id"]
        scores = [(t, json.loads(s).get(us, {}).get("physical")) for t, s in db.execute("select tick,scores from standings where tick>? order by tick",
                                                                                       (frame["tick"]-10_000,))]
    finally:
        db.close()
    return dict(repairs=done, scores=[(t, p) for t, p in scores if p is not None], last=first-90,
                flight_usd=statistics.median(flights), flights=len(sent), flights_ok=sum(sent))


def fleet(frame):
    """Per hub: how much health is missing, in list dollars and in tonnes of repair parts."""
    units = {h["node"]: {k: a["units"] for k, a in h["assets"].items()} for h in frame["hubs"]}
    out = []
    for h in frame["board"]["hubs"]:
        usd = parts = listed = 0.
        for _, short, health in h["stations"]:
            kind = KIND[short]
            n = units.get(h["node"], {}).get(kind, 1) if kind in (D.BANK, D.YARD) else 1
            s = D.STATIONS[kind]
            listed += n*s["list_usd"]
            usd += n*s["list_usd"]*(1-health)
            parts += n*PARTS[kind]*PARTS_PER_HEALTH*(1-health)
        out.append(dict(node=h["node"], assemblies=len(h["stations"]), list_usd=listed, missing_usd=usd, parts_t=parts))
    return out


def preserve(frame, w):
    """One last repair round over the orbital fleet, just before the horizon."""
    hubs = fleet(frame)
    missing, listed = sum(h["missing_usd"] for h in hubs), sum(h["list_usd"] for h in hubs)
    have = {h["node"]: h["available"].get("structural_parts", 0.) for h in frame["hubs"]}
    slip = .5*LEAD*w["health_per_tick"]*listed          # worn again between the round and the horizon
    gain = lambda c: c*max(0., missing-slip)
    base = gain(w["returned"])
    now = w["returned"]*max(0., missing-min(missing, w["health_per_tick"]*frame["remaining"]*listed))
    ticks = math.ceil(max(h["assemblies"] for h in hubs)/REPAIRS_PER_TICK)
    return option("orbital-last-repair", "preservation", f"Repair every orbital station once, {LEAD} ticks before the horizon", feasible=all(have.get(h["node"], 0) >= h["parts_t"] for h in hubs),
                  delta=(gain(w["returned"]-2*w["returned_error"]), base, gain(w["returned"]+2*w["returned_error"])), spend=0., first_output=frame["end"]-LEAD,
                  reasons=["The score follows health. Our controller repairs below 80%, so the fleet always stands about an eighth below full",
                           "A round now is worn off again by the horizon: only the last one counts", "Needs the repair threshold raised for those ticks, which is an operator's change"],
                  stresses={"credit .5": .5*base, "prices -20%": .8*base}, break_even=dict(latest_start=frame["end"]-ticks),
                  consumes={h["node"]: dict(structural_parts=round(h["parts_t"], 1)) for h in hubs}, uses=["orbital repair threshold"],
                  assumptions=[("score returned per dollar of list value restored, parts used already taken off", "measured"), ("wear per tick", "measured"),
                               ("parts per repair", "measured"), ("mean health at the horizon is today's", "inferred")],
                  next_measurement="Repair ten stations that stand near 85% in a quiet window and read the hardware score before and after",
                  evidence=["repair receipts and standings of the last 10,000 ticks"], detail=dict(hubs=hubs, wear=w, gain_if_done_now=round(now), gain_if_threshold_95_from_now=round(w["returned"]*max(0., missing-.025*listed))))


def machines(frame):
    """List value and parts of the working machines at the site."""
    cost = {m["kind"]: m["import_cost"] for m in frame["catalog"]["modules"]}
    value = parts = 0.
    n = unknown = 0
    for a in frame["site"]["assets"]:
        if a["state"] != "active":
            continue
        n += a["units"]
        bp = lunar.BLUEPRINTS.get(a["blueprint"])
        if bp is None:
            unknown += a["units"]
            continue
        value += a["units"]*(cost["frame_static"]+sum(cost[m] for m in bp["modules"]))
        parts += a["units"]*bp["bom"]["structural_parts"]
    known = n-unknown
    return dict(units=n, unknown=unknown, list_usd=value*n/known if known else 0., parts_t=parts*n/known if known else 0.)


def site(frame, w):
    """The idle machines on the Moon: wait, repair, switch off, or take apart."""
    m, left, node = machines(frame), frame["remaining"], frame["site"]["node"]
    stock = frame["site"]["inventory"].get("structural_parts") or 0.
    worst = min(1., w["health_per_tick"]*left)
    risk = worst*m["list_usd"]*w["returned"]            # if they wear as if at work, and score as orbital hardware does
    risk_high = worst*m["list_usd"]*SURFACE_CREDIT      # ... or lose their full list price
    per_t = m["list_usd"]/(m["parts_t"]*PARTS_PER_HEALTH) if m["parts_t"] else 0.
    price = frame["catalog"]["economy"]["market"]["base_prices"]
    parts_usd = price["structural_parts"]*SURFACE
    need = worst*m["parts_t"]*PARTS_PER_HEALTH
    used = min(stock, need)
    fix = lambda credit: max(0., used*(per_t*credit-parts_usd))
    facts = dict(m, parts_on_hand_t=stock, parts_needed_if_worn_t=need, health_lost_if_at_work=worst, ticks_to_80=.2/w["health_per_tick"], ticks_to_wreck=.95/w["health_per_tick"],
                 value_at_risk_usd=[0, round(risk), round(risk_high)], list_usd_per_t_of_parts=per_t)
    health = ("health of the machines", "assumed")
    ask = "Read the health of the machines at the next contact, twice, 50 ticks apart"
    back = (price["structural_parts"]*m["parts_t"]+price["avionics"]*.15*m["parts_t"])*SURFACE
    lost = m["list_usd"]*SURFACE_CREDIT
    return [
        option("site-repair", "preservation", f"Spend the parts at {node} on repairs", feasible=None, delta=(0., 0., fix(SURFACE_CREDIT)), first_output=frame["tick"]+1,
               reasons=["Wear follows work, and the machines stand still: probably nothing to repair", f"The {stock:.1f} t on hand cover {used/need:.0%} of the wear if they do wear" if need else "No wear"],
               stresses={"credit .5": 0., "prices -20%": 0.}, break_even=dict(health_lost=0.), consumes={node: dict(structural_parts=round(used, 2))}, uses=["parts at the ridge"],
               assumptions=[health, ("a machine at rest does not wear", "inferred")], next_measurement=ask, detail=facts),
        option("site-shutdown", "preservation", f"Switch the machines at {node} off", feasible=False, delta=(0., 0., risk_high),
               reasons=["The server accepts enabled: false and ignores it (seen on a yard). Without ore they already do no work"],
               stresses={"credit .5": 0., "prices -20%": 0.}, uses=["machines at the ridge"], assumptions=[health], next_measurement=ask),
        option("site-scrap", "recycling", f"Take the machines at {node} apart", feasible=True, delta=(back*.35-lost, back-lost, back-lost*.89), first_output=frame["tick"]+1,
               reasons=["A machine scores its list price; its materials on the ground score 8% of theirs"],
               stresses={"credit .5": back-.5*lost, "prices -20%": .8*back-lost}, break_even=dict(credit=round(back/m["list_usd"], 3) if m["list_usd"] else None), uses=["machines at the ridge"],
               assumptions=[("all materials come back, which is more than receipts show", "assumed"), ("ground stock scores .08", "measured")], detail=dict(materials_usd=round(back), machines_usd=round(lost)))]


def tail(price, stock, used, k, discount=.85):
    """Score lost when `used` tonnes leave a store of `stock` that is scored as if sold at once."""
    return price*discount*(math.exp(-k*max(0., stock-used))-math.exp(-k*stock))/k


def bought(price, tonnes, k):
    return price*ASK*math.expm1(k*tonnes)/k


def stock_build(frame):
    """The build-from-stock plan of orbital_p0 on this frame's stock."""
    r = orbital_p0.analyze(frame["catalog"], frame["book"], frame["hubs"], frame["config"]["company_id"])
    parts = r["designs"][D.BANK]["stock_credit_lost"], orbital_p0.appraise(frame["catalog"])[1]["structural_parts"]
    out = []
    for h in r["hubs"]:
        p, s = h["full"], h["full_plan_stress"]["after_upkeep"]
        if not p["net"]:
            continue
        spared = p["consumed"].get("structural_parts", 0.)*parts[1]
        need = {k: q for k, q in p["consumed"].items()}
        need["structural_parts"] = need.get("structural_parts", 0.)+p["extra_reserve"]
        out.append(option(f"stock-build-{h['node']}", "recycling", f"Build {p['banks']} solar banks and {p['yards']} yards at {h['node']} from stock", feasible=True,
                          delta=(s["50"], s["100"], s["100"]+spared), first_output=frame["tick"]+1,
                          reasons=[f"The best plan at half credit builds {h['half']['banks']+h['half']['yards']} units"], stresses={"credit .5": s["50"], "prices -20%": s["100"]-.2*(s["100"]-s["0"])},
                          break_even=dict(share_of_measured_credit=h["full_plan_stress"]["break_even_fraction"]), consumes={h["node"]: {k: round(q, 2) for k, q in need.items()}},
                          assumptions=[("a new unit scores .80 (bank) or .88 (yard) of list", "inferred"), ("stock scores its price times .85", "inferred")],
                          next_measurement="Add one bank and one yard in a quiet window and read hardware and stock apart",
                          detail=dict(at_zero=s["0"], high_is="surplus parts score nothing at the margin", input_t=p["consumed"])))
    return out


def flown_banks(frame, facts):
    """Buy a flight of avionics; the hub's surplus parts turn it into solar banks."""
    out = []
    k, eq = frame["catalog"]["economy"]["market"]["price_elasticity"], D.STATIONS[D.BANK]
    unit = orbital_p0.appraise(frame["catalog"])[0][D.BANK]["bom"]
    base = frame["catalog"]["economy"]["market"]["base_prices"]
    load_t = D.ROCKETS[D.HEAVY]["payload"]
    for h in frame["hubs"]:
        room = h["assets"].get(D.BANK, {}).get("room", 0)
        parts = h["available"].get("structural_parts", 0.)
        n = min(room, math.floor(load_t/unit["avionics"]), math.floor(parts/(unit["structural_parts"]+h["buffer"])))
        if n < 1:
            continue
        port = next(x["port"] for x in frame["config"]["hubs"] if x["node"] == h["node"])
        mid = frame["catalog"]["spot_prices_by_hub"][port]["avionics"]
        tonnes = n*unit["avionics"]
        paid = bought(mid, tonnes, k)
        whole = next(x["parts_t"] for x in frame["board"]["hubs"] if x["node"] == h["node"])
        used = n*unit["structural_parts"]
        cheap, dear = tail(base["structural_parts"], whole, used, k), used*base["structural_parts"]*.85
        ticks = max(0, frame["remaining"]-LEAD)
        worn = WORK*ticks*n*unit["structural_parts"]*PARTS_PER_HEALTH*base["structural_parts"]*.85
        worth = n*eq["list_usd"]*orbital_p0.CREDIT[D.BANK]
        cost = paid+facts["flight_usd"]
        net = lambda c, stock: worth*c-cost-stock-worn
        out.append(option(f"flown-banks-{h['node']}", "recycling", f"Fly {tonnes:.0f} t of avionics to {h['node']} and build {n} solar banks with surplus parts", feasible=True,
                          delta=(net(1, dear), net(1, cheap), net(1, 0.)), spend=cost, first_output=frame["tick"]+LEAD,
                          reasons=["Hardware scores; surplus parts in a large store score next to nothing", "Each further flight buys at a price the last one raised"],
                          stresses={"credit .5": worth*.5/orbital_p0.CREDIT[D.BANK]-cost-cheap-worn, "prices -20%": net(.8, cheap)},
                          break_even=dict(credit=round((cost+cheap+worn)/(n*eq["list_usd"]), 3)), consumes={h["node"]: dict(structural_parts=round(n*(unit["structural_parts"]+h["buffer"]), 1))},
                          uses=[f"supply flight to {h['node']}"],
                          assumptions=[("a bank scores .80 of list, seen on 1, 5 and 10 units", "measured"), ("32 more units in one assembly score the same", "assumed"),
                                       ("surplus parts score next to nothing at the margin", "inferred"), ("price rises with what we buy", "inferred"),
                                       ("launches arrive", "measured"), ("what one flight costs", "measured")],
                          next_measurement="Add five banks from avionics on hand and read hardware and stock apart",
                          detail=dict(banks=n, avionics_t=tonnes, avionics_usd=round(paid), flight_usd=round(facts["flight_usd"]), worth_usd=round(worth),
                                      parts_usd=[0, round(cheap), round(dear)], launches=[facts["flights_ok"], facts["flights"]])))
    return out


def exports(frame, facts):
    """Fiber, semiconductors, biopharma and raw refined rare: worth on Earth, and the most we may pay to have the input at a hub."""
    cat, market = frame["catalog"], frame["catalog"]["economy"]["market"]
    held = frame["site"]["inventory"].get("refined_rare") or 0.
    node = frame["site"]["node"]
    k, base, earth = market["price_elasticity"], market["base_prices"], market["earth_price_multipliers"]
    port = frame["config"]["hubs"][0]["port"]
    silicon = cat["spot_prices_by_hub"][port]["silicon"]
    lift = facts["flight_usd"]/D.ROCKETS[D.HEAVY]["payload"]
    down = facts["flight_usd"]*RETURN_FACTOR
    recipes = {next(iter(r["outputs"])): r for r in cat["recipes"] if r["required_module"] == "shipyard_core" and len(r["outputs"]) == 1}
    book = [o for o in frame["book"]["orders"] if o["side"] == "buy"]
    rows = []
    for name, short in [*EXPORTS.items(), ("refined_rare", "refined rare, as it is")]:
        r = recipes.get(name)
        if name != "refined_rare" and r is None:
            continue
        need = {c: q/r["outputs"][name] for c, q in r["inputs"].items()} if r else {"refined_rare": 1.}
        rare = need["refined_rare"]*RETURN_T
        si = need.get("silicon", 0.)*RETURN_T
        price = base[name]*earth[name]
        sector = cat["macro_economy"]["sectors"]["rare_metals" if name == "refined_rare" else "zero_g_manufacturing"]
        full = capital.price(dict(sector, tick_world_supply=sector["tick_world_supply"]), RETURN_T)/capital.price(sector)
        sales = lambda cut=1.: cut*price*full*RETURN_T
        other = (bought(silicon, si, k) if si else 0.)+si*lift+down+rare*base["refined_rare"]*SURFACE
        ice = need.get("water_ice", 0.)*RETURN_T
        rows.append(option(f"export-{name}", "exports", f"Bring {RETURN_T:.0f} t of {short} to Earth", feasible=False if ice else None, delta=None, spend=other-rare*base["refined_rare"]*SURFACE,
                           reasons=[f"Needs {rare:.1f} t of refined rare at a hub; we hold {held:.0f} t, all at {node}, and no flight has brought cargo up from there",
                                    *(["Needs water ice, which nobody sells and we do not have"] if ice else []), *(["No yard of ours has run this recipe"] if r else [])],
                           stresses={}, break_even=dict(usd_per_t_refined_rare_at_hub=round((sales()-other)/rare), at_prices_down_20=round((sales(.8)-other)/rare)),
                           consumes={node: dict(refined_rare=round(rare, 2))}, uses=["cargo flight from the Moon"],
                           assumptions=[("Earth's price holds for 50 t: its demand is far larger", "inferred"), ("a return flight costs a tenth more than a supply flight", "assumed"),
                                        ("transport from the Moon to a hub", "assumed"), *([("yield and pace of the recipe", "inferred")] if r else [])],
                           next_measurement="The least a flight from the ridge to a hub costs per tonne",
                           detail=dict(sales_usd=round(sales()), other_costs_usd=round(other), before_lunar_transport_usd=round(sales()-other), per_tick_if_done_by_end=round((sales()-other)/max(1, frame["remaining"])),
                                       flights_our_stock_allows=round(held/rare, 2), silicon_t=round(si, 1), water_ice_t=round(ice, 1), bids_in_orbit=sum(o["commodity"] == name for o in book))))
    return rows


def surplus(frame, facts):
    """Metals, parts and avionics from a hub, sold on Earth."""
    market = frame["catalog"]["economy"]["market"]
    k = market["price_elasticity"]
    best = None
    for h in frame["board"]["hubs"]:
        for c, field in (("structural_parts", "parts_t"), ("avionics", "avionics_t")):
            t = min(RETURN_T, h[field])
            best = max(best or (-math.inf,), (NONEXPORT*market["base_prices"][c]*market["earth_price_multipliers"][c]*-math.expm1(-k*t)/k-tail(market["base_prices"][c], h[field], t, k), c, h["node"], t))
    for h in frame["hubs"]:
        q = h["available"].get("metals", 0.)
        t = min(RETURN_T, q)
        best = max(best, (NONEXPORT*market["base_prices"]["metals"]*market["earth_price_multipliers"]["metals"]*-math.expm1(-k*t)/k-tail(market["base_prices"]["metals"], q, t, k), "metals", h["node"], t))
    sale, c, node, t = best
    cost = facts["flight_usd"]*RETURN_FACTOR
    return option("sell-surplus", "arbitrage", f"Sell surplus hub stock on Earth ({c} is best)", feasible=True, delta=(.8*sale-1.1*cost, sale-cost, sale-.9*cost), spend=cost,
                  first_output=frame["tick"]+LEAD, reasons=["Earth pays half its mid price for ordinary goods, and a ship brings down 50 t", "No bids in orbit"],
                  stresses={"credit .5": sale-cost, "prices -20%": .8*sale-cost}, break_even=dict(return_flight_usd=round(sale)), uses=["return ship"],
                  assumptions=[("half price for ordinary goods", "measured"), ("a return flight costs a tenth more than a supply flight", "assumed")], detail=dict(tonnes=t, sale_usd=round(sale), node=node))


def marginal(sector, ours, unit):
    """Income per tick from `unit` more supply: its own sales less the lower price on what we already sell."""
    old, new = capital.price(sector), capital.price(sector, unit)
    return new*unit-(old-new)*ours


def services(frame, facts):
    """One more compute or power station, after the price it lowers for the other two hundred."""
    b, sectors = frame["board"], frame["catalog"]["macro_economy"]["sectors"]
    counts = {k: sum(s[1] == k for h in b["hubs"] for s in h["stations"]) for k in ("compute", "power")}
    rows = {"compute": (D.HUB_COMPUTE, "orbital_compute", "pflop"), "power": (D.HUB_POWER, "beamed_energy", "mwh")}
    nominal = sum(counts[k]*D.STATIONS[d][u]*capital.price(sectors[s]) for k, (d, s, u) in rows.items())
    share = b["income_per_tick"]/nominal                # how much of its rating the fleet sells
    full = [h["node"] for h in b["hubs"] if sum(s[1] in counts for s in h["stations"])+1 > h["limit"]]
    left = max(0, frame["remaining"]-LEAD)
    out = []
    for name, (design, sector, unit) in rows.items():
        s, one, mine = sectors[sector], D.STATIONS[design][unit]*share, counts[name]*D.STATIONS[design][unit]*share
        parts = PARTS[design]
        mult = next(p["manufacturing_cost_mult"] for p in frame["catalog"]["earth_spaceports"] if p["id"] == frame["config"]["hubs"][1]["port"])
        per_flight = max(1, math.floor(D.ROCKETS[D.HEAVY]["payload"]/D.STATIONS[design]["mass"]))
        cost = D.STATIONS[design]["list_usd"]*mult+facts["flight_usd"]/per_flight
        worth = D.STATIONS[design]["list_usd"]*orbital_p0.CREDIT[design]
        wear_usd = WORK*parts*PARTS_PER_HEALTH*frame["catalog"]["economy"]["market"]["base_prices"]["structural_parts"]*.85
        gain = lambda cut=1.: cut*marginal(s, mine, one)-wear_usd
        base = worth-cost+left*gain()
        again = lambda p: worth-cost+left*(p*capital.price(s, one)*one-wear_usd)
        out.append(option(f"one-more-{name}", "services", f"One more {name} station", feasible=len(full) < len(b["hubs"]), delta=(min(base, .5*worth-cost+left*gain()), base, max(base, again(1))),
                          spend=cost, first_output=frame["tick"]+LEAD, reasons=[f"{len(full)} of {len(b['hubs'])} orbits are at our own limit of stations", "The market is saturated: what a new station sells, the old ones lose"],
                          stresses={"credit .5": .5*worth/orbital_p0.CREDIT[design]-cost+left*gain(), "prices -20%": worth-cost+left*gain(.8)},
                          assumptions=[("price falls with supply along the fitted curve", "inferred"), ("a new station sells as much of its rating as the fleet does", "inferred"), ("rivals' supply stays", "assumed")],
                          detail=dict(income_per_tick=round(marginal(s, mine, one), 1), own_sales_per_tick=round(one*capital.price(s, one), 1), our_share_of_supply=round(mine/s["tick_world_supply"], 3) if s["tick_world_supply"] else None,
                                      saturation=round(s["tick_world_supply"]/s["demand_capacity"], 3), wear_usd_per_tick=round(wear_usd, 2), kits_per_flight=per_flight, high_is="nothing lost on old stations")))
    r = frame["rfps"] or {}
    openings = [x for x in r.get("rfps", []) if x["accepting_bids"]]
    nxt = r.get("next_scheduled_rfp_tick")
    late = nxt is None or nxt > frame["end"]
    out.append(option("tender", "services", "Bid on a tender", feasible=None if openings or not late else False, delta=None, reasons=[f"{len(openings)} open; the next comes at tick {nxt}, the horizon is {frame['end']}"],
                      next_measurement="Read the tender list again after that tick", detail=dict(open=len(openings), next=nxt)))
    return out


def study(frame):
    facts = ledger(frame)
    sizes = [(1, D.HUB_COMPUTE), (1, D.HUB_POWER)]+[(a["units"], k) for h in frame["hubs"] for k, a in h["assets"].items() if k in (D.BANK, D.YARD)]
    w = wear(facts["repairs"], facts["scores"], sizes, facts["last"], frame["tick"]-PACE)
    return [preserve(frame, w), *site(frame, w), *stock_build(frame), *flown_banks(frame, facts), *exports(frame, facts), surplus(frame, facts), *services(frame, facts)]


if __name__ == "__main__":
    print(json.dumps(study(load()), indent=1, allow_nan=False))
