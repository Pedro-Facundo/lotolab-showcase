"""Read-only prospective audit; never generates, freezes, or promotes a pick."""
from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import sqlite3
import statistics
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

POOL = frozenset(range(1, 26))
THRESHOLDS = (10, 11, 12, 13, 14, 15)


def _numbers(values):
    values = tuple(values)
    result = frozenset(values)
    if len(values) != 15 or len(result) != 15 or not result <= POOL:
        raise ValueError("invalid Lotofacil combination")
    return result


def _mask(values):
    return sum(1 << (n - 1) for n in values)


def _rates(hits):
    return {str(k): sum(h >= k for h in hits) / len(hits) for k in THRESHOLDS} if hits else {}


def _corr(a, b):
    if len(a) < 2 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return statistics.correlation(a, b)


def audit(rows, *, plan, simulations=2000, seed=20261124):
    """Condition on frozen portfolios and simulate a shared fair draw per contest.

    The null retains the exact within-contest overlap, not six independent tickets.
    The Monte Carlo tail is descriptive: this audit was selected after inspection.
    """
    if not 1 <= simulations <= 10000:
        raise ValueError("simulations must be between 1 and 10000")
    groups, actual, models = {}, {}, {}
    pending = 0
    identities = set()
    seen = set()
    for row in rows:
        if row.get("competition_plan") != plan:
            continue
        identity = row["model_identity"]
        if identity.startswith("manual:"):
            continue
        target = int(row["target_contest"])
        identities.add(identity)
        if (target, identity) in seen:
            raise ValueError("duplicate model and contest")
        seen.add((target, identity))
        if int(row["training_end_contest"]) >= target:
            raise ValueError("temporal leakage")
        picks = _numbers(row["numbers"])
        if row["hits"] is None:
            pending += 1
            continue
        result = _numbers(row["actual_numbers"])
        hits = len(picks & result)
        if hits != row["hits"]:
            raise ValueError("stored hits inconsistent")
        if target in actual and actual[target] != result:
            raise ValueError("conflicting official result")
        actual[target] = result
        group = groups.setdefault(target, {})
        if identity in group:
            raise ValueError("duplicate model and contest")
        group[identity] = picks
        models.setdefault(identity, {})[target] = (picks, hits)
    if not groups:
        return {"plan": plan, "evaluated": 0, "pending": pending, "verdict": "INSUFFICIENT_DATA",
                "real_money_authorized": False}
    targets = sorted(groups)
    common = [t for t in targets if set(groups[t]) == identities]
    incomplete = len(targets) - len(common)
    pairs = []
    for (name, a), (other, b) in itertools.combinations(sorted(models.items()), 2):
        shared = sorted(a.keys() & b.keys())
        overlap = [len(a[t][0] & b[t][0]) for t in shared]
        if not shared:
            continue
        pairs.append({"a": name, "b": other, "n": len(shared),
                      "mean_overlap": statistics.mean(overlap),
                      "identical": overlap.count(15),
                      "hit_correlation": _corr([a[t][1] for t in shared], [b[t][1] for t in shared]),
                      "same_on_all_shared_contests": all(n == 15 for n in overlap)})
    summaries = {}
    for name, series in sorted(models.items()):
        ordered = sorted(series)
        hits = [series[t][1] for t in ordered]
        errors = {str(n): {"false_positive": sum(n in series[t][0] and n not in actual[t] for t in ordered),
                           "false_negative": sum(n not in series[t][0] and n in actual[t] for t in ordered)}
                  for n in sorted(POOL)}
        summaries[name] = {"n": len(hits), "mean_hits": statistics.mean(hits),
                           "hit_counts": dict(sorted(Counter(hits).items())), "rates": _rates(hits),
                           "recent_20_mean": statistics.mean(hits[-20:]), "errors_by_number": errors}
    report = {"plan": plan, "evaluated": sum(len(v) for v in models.values()),
              "pending": pending, "contests": len(targets), "complete_contests": len(common),
              "incomplete_contests": incomplete, "first_contest": targets[0], "last_contest": targets[-1],
              "models": summaries, "pairs": pairs, "expected_single_mean": 9.0,
              "expected_single_rates": {str(k): sum(math.comb(15,h)*math.comb(10,15-h)
                    for h in range(k,16))/math.comb(25,15) for k in THRESHOLDS},
              "verdict": "DESCRIPTIVE_ONLY", "real_money_authorized": False}
    if not common:
        return report
    unique = [set(groups[t].values()) for t in common]
    best = [max(len(p & actual[t]) for p in u) for t, u in zip(common, unique)]
    observed = sum(h >= 11 for h in best)
    masks = [tuple(sorted(_mask(p) for p in u)) for u in unique]
    rng = random.Random(seed)
    null_totals = []
    null_mean_hits = []
    null_rates = Counter()
    for _ in range(simulations):
        trial = []
        for portfolio in masks:
            draw = _mask(rng.sample(range(1, 26), 15))
            trial.append(max((p & draw).bit_count() for p in portfolio))
        null_totals.append(sum(h >= 11 for h in trial))
        null_mean_hits.append(statistics.mean(trial))
        for k in THRESHOLDS:
            null_rates[k] += sum(h >= k for h in trial)
    ordered_null = sorted(null_totals)
    report["portfolio"] = {"unique_counts": dict(sorted(Counter(map(len, unique)).items())),
                           "best_hit_counts": dict(sorted(Counter(best).items())),
                           "rates": _rates(best), "mean_best_hits": statistics.mean(best),
                           "simulations": simulations, "seed": seed,
                           "null_mean_best_hits": statistics.mean(null_mean_hits),
                           "null_rates": {str(k): null_rates[k]/(simulations*len(common)) for k in THRESHOLDS},
                           "null_11_plus_count_interval_95": [ordered_null[int(.025*(simulations-1))],
                                                               ordered_null[int(.975*(simulations-1))]],
                           "observed_11_plus_count": observed,
                           "descriptive_upper_tail": (1+sum(x >= observed for x in null_totals))/(simulations+1)}
    return report


def rows_from_monitor(payload):
    return [row for group in payload["history_by_model"].values() for row in group]


def rows_from_db(path):
    db = Path(path).resolve()
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        data = conn.execute("""
            SELECT p.target_contest,p.training_end_contest,p.model_id,p.model_version,
                   p.numbers_json,p.metadata_json,e.actual_numbers_json,e.hits
            FROM shadow_predictions p LEFT JOIN shadow_evaluations e
            ON p.payload_hash=e.prediction_hash WHERE p.model_id NOT LIKE 'manual:%'
            ORDER BY p.target_contest,p.model_id,p.model_version
        """).fetchall()
    return [{"target_contest": r["target_contest"], "training_end_contest": r["training_end_contest"],
             "model_identity": r["model_id"]+"@"+r["model_version"],
             "competition_plan": json.loads(r["metadata_json"]).get("competition_plan"),
             "numbers": json.loads(r["numbers_json"]), "hits": r["hits"],
             "actual_numbers": json.loads(r["actual_numbers_json"]) if r["hits"] is not None else None}
            for r in data]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--db")
    source.add_argument("--monitor-json", help="path or - for stdin")
    parser.add_argument("--plan", default="shadow-plan-v0.1")
    parser.add_argument("--simulations", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--format", choices=("json","html"), default="json")
    args = parser.parse_args()
    if args.db:
        rows = rows_from_db(args.db)
    else:
        raw = sys.stdin.read() if args.monitor_json == "-" else Path(args.monitor_json).read_text()
        rows = rows_from_monitor(json.loads(raw))
    result = audit(rows, plan=args.plan, simulations=args.simulations, seed=args.seed)
    if args.format == "html":
        from lotolab.research.shadow_audit_view import render_shadow_audit
        print(render_shadow_audit(result))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
