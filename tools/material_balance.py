"""Shared offline recipe and hardware balance. All catalog inputs are explicit."""
import math

BOM = {"structural_parts": "fab_parts_t", "avionics": "fab_avionics_t", "refined_rare": "fab_rare_t", "pgms": "fab_pgms_t",
       "thorium_isotopes": "fab_thorium_t", "zero_g_semiconductors": "fab_semiconductors_t"}
TINY = 1e-3                                     # $ per tonne dug, so that no ore is dug for nothing


def simplex(A, b, c):
    """max c.x, A x <= b, x >= 0, with b >= 0. Returns x, value, duals."""
    m, n = len(A), len(c)
    T = [list(map(float, A[i])) + [1.0 if j == i else 0.0 for j in range(m)] + [float(b[i])] for i in range(m)]
    z, B = [-float(x) for x in c] + [0.0] * (m + 1), list(range(n, n + m))
    for it in range(20000):
        e = min(range(n + m), key=z.__getitem__) if it < 2000 else next((j for j in range(n + m) if z[j] < -1e-9), 0)
        if z[e] >= -1e-9:
            break
        rows = [(T[i][-1] / T[i][e], B[i], i) for i in range(m) if T[i][e] > 1e-9]
        if not rows:
            raise ValueError("unbounded")
        i = min(rows)[2]
        p = T[i][e]
        T[i] = [v / p for v in T[i]]
        for k in range(m):
            f = T[k][e]
            if k != i and f:
                T[k] = [v - f * w for v, w in zip(T[k], T[i])]
        f = z[e]
        z = [v - f * w for v, w in zip(z, T[i])]
        B[i] = e
    else:
        raise ValueError("no end")
    x = [0.0] * (n + m)
    for i, j in enumerate(B):
        x[j] = T[i][-1]
    return x[:n], z[-1], z[n:n + m]


def cost(d, modules):
    return sum(modules[m]["import_cost"] * n for m, n in d.items())


def bom(d, modules):
    out = {c: sum(modules[m][f] * n for m, n in d.items()) for c, f in BOM.items()}
    return {c: q for c, q in out.items() if q}


def balance(ores, designs, recipes, stock, dug, have, credit, *, modules, records, limits=()):
    """Best use of `ores` (t). `dug`: most tonnes in all. `have`: stock already there. `stock`: $/t for what is kept.
    Works in kt and $M. Returns value in $, tonnes dug, amounts and the price of one more tonne of each commodity ($)."""
    # limits are (variable weights, maximum) in natural units, e.g. processor work.
    stock, have = stock or {}, have or {}
    V = [("dig", o) for o in ores] + [("run", r) for r in recipes] + [("build", d) for d in designs] + [("keep", s) for s in stock]
    com = sorted({c for r in recipes for c in (*records[r]["inputs"], *records[r]["outputs"])} | set(ores) | set(BOM) | set(stock) | set(have))
    bills = {d: bom(m, modules) for d, m in designs.items()}
    A, b = [], []
    for c in com:
        row = []
        for k, x in V:
            if k == "dig":
                row.append(-1.0 if x == c else 0.0)
            elif k == "run":
                row.append(records[x]["inputs"].get(c, 0.0) - records[x]["outputs"].get(c, 0.0))
            elif k == "build":
                row.append(bills[x].get(c, 0.0))
            else:
                row.append(1.0 if x == c else 0.0)
        A.append(row)
        b.append(have.get(c, 0.0) / 1e3)
    for o in ores:
        if ores[o] != math.inf:
            A.append([1.0 if v == ("dig", o) else 0.0 for v in V])
            b.append(ores[o] / 1e3)
    if dug is not None:
        A.append([1.0 if k == "dig" else 0.0 for k, _ in V])
        b.append(dug / 1e3)
    for weights, maximum in limits:
        if maximum < 0 or not math.isfinite(maximum):
            raise ValueError("invalid capacity")
        A.append([weights.get(v, 0.0) for v in V])
        b.append(maximum / 1e3)
    obj = [-TINY / 1e3 if k == "dig" else 0.0 if k == "run" else credit * cost(designs[x], modules) / 1e3 if k == "build" else stock[x] / 1e3 for k, x in V]
    x, value, dual = simplex(A, b, obj)
    amounts = {v: q * 1e3 for v, q in zip(V, x) if q > 1e-9}
    dug = sum(q for (k, _), q in amounts.items() if k == "dig")
    return {"value": value * 1e6 + TINY * dug, "dug": dug, "x": amounts,
            "price": {c: d * 1e3 for c, d in zip(com, dual)}}
