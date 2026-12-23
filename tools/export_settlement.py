"""Reconcile a single offline campaign against normalized, confirmed receipt records."""
import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


def reconcile(plan, records):
    """Only attribute sale dollars to cargo traced through this campaign's own flights."""
    jobs = {j["line"]: j for j in plan["lines"]}
    seen, flights = {}, {}
    stock = defaultdict(Counter)
    sales = Counter()
    expenses = 0
    last = -1
    for e in records:
        key = e["receipt"]
        if not key or not isinstance(key, str):
            raise ValueError("missing receipt key")
        if key in seen:
            if seen[key] != e:
                raise ValueError("conflicting receipt")
            continue
        seen[key] = e
        if e["confirmed"] is not True:
            continue
        if type(e["tick"]) is not int or e["tick"] < last:
            raise ValueError("receipt order")
        last = e["tick"]
        kind = e["kind"]
        if kind == "expense":
            usd = e["usd"]
            if not math.isfinite(usd) or usd < 0:
                raise ValueError("invalid expense")
            expenses += usd
            continue
        line, product, tonnes = e["line"], e["product"], e["tonnes"]
        if line not in jobs or product != jobs[line]["product"]:
            raise ValueError("unmatched product or line")
        if not math.isfinite(tonnes) or tonnes <= 0:
            raise ValueError("invalid mass")
        flight = e["flight"]
        if not flight or flights.setdefault(flight, line) != line:
            raise ValueError("flight reused across lines")
        inv = stock[flight]
        if kind == "produced":
            if sum(x["produced"] for f,x in stock.items() if flights[f] == line) + tonnes > jobs[line]["output_t"] + 1e-8:
                raise ValueError("output above lot")
        elif kind == "returned":
            if inv["returned"] + tonnes > inv["produced"] + 1e-8:
                raise ValueError("return exceeds production")
        elif kind == "sold":
            if inv["sold"] + tonnes > inv["returned"] + 1e-8:
                raise ValueError("sale exceeds traced returns")
            if not math.isfinite(e["usd"]) or e["usd"] < 0:
                raise ValueError("invalid proceeds")
            sales[line] += e["usd"]
        else:
            raise ValueError("unknown receipt")
        inv[kind] += tonnes
    sold = sum(x["sold"] for x in stock.values())
    return dict(sold_t=sold, outstanding_t=max(0, sum(j["output_t"] for j in jobs.values()) - sold),
                sale_usd=sum(sales.values()), recorded_expenses_usd=expenses,
                recorded_cash_delta_usd=sum(sales.values())-expenses, by_flight=dict(stock))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("receipts",type=Path)
    p.add_argument("--lines",type=int,required=True)
    args = p.parse_args()
    plans = json.loads(args.report.read_text())["by_line_count"]
    plan = next((r for r in plans if len(r["lines"]) == args.lines),None)
    if plan is None:
        p.error("no plan with that line count")
    print(json.dumps(reconcile(plan,json.loads(args.receipts.read_text())),indent=2))
