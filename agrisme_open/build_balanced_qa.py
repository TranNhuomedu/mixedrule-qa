"""Balanced question generator for a rule set written by people outside the team (paper 2, round 16).

The rule passages are never changed: this script only chooses, for each rule, which commodity, market and reference
month a question is about. A candidate is kept only while the outcome it produces is still needed, so that each rule
reaches the target share of positive outcomes (the rule fires, or a count is above zero). The candidate space is the
whole database, not a hand-picked subset, and every attempt is counted.

Rules that cannot reach the quota within the attempt budget are reported as SHORT, with their natural positive rate
over all candidates tried. A short rule is a finding to report, not a reason to change the passage.

Usage:
  python -m agrisme_open.build_balanced_qa --db data/agriprice_eval.db --rules docs_human/rules.json \
      --out benchmark/balanced_human.jsonl --report results/balanced_human_report.json \
      --per_rule 30 --target 0.5 --domain vnm --seed 16

Item fields follow build_mixedrule_qa (so oracle_check, run_experiments and the scorers read the file unchanged),
with perturbation = null and passage = null: no rewriting of the author's passages.
"""
import argparse
import json
import math
import os
import random
import sqlite3
from collections import Counter

from .build_mixedrule_qa import TEMPLATES, family_of, with_as_of
from .rules import RuleTable, answer_mixed


def pools(conn, min_months=12, min_history=24):
    """Commodities, markets and reference months with enough history, for the price type of the database."""
    pt = conn.execute("SELECT pricetype FROM prices WHERE priceflag='actual' GROUP BY 1 ORDER BY COUNT(*) DESC").fetchone()[0]
    commodities = [r[0] for r in conn.execute(
        "SELECT c.commodity FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id "
        f"WHERE p.pricetype='{pt}' GROUP BY 1 HAVING COUNT(DISTINCT p.date)>=24 ORDER BY COUNT(*) DESC")]
    markets = [r[0] for r in conn.execute(
        "SELECT m.market FROM prices p JOIN markets m ON p.market_id=m.market_id "
        f"WHERE p.pricetype='{pt}' GROUP BY 1 HAVING COUNT(DISTINCT p.date)>={int(min_months)} ORDER BY COUNT(*) DESC")]
    first = conn.execute(f"SELECT MIN(date) FROM prices WHERE pricetype='{pt}'").fetchone()[0]
    dates = [r[0] for r in conn.execute(
        f"SELECT DISTINCT date FROM prices WHERE pricetype='{pt}' AND date >= date(?, '+{min_history} months') ORDER BY date",
        (first,))]
    latest = conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    return pt, commodities, markets, dates, latest


def fired_of(fam, out):
    """The outcome the balance is about: the rule fires (comparison, change) or a count is above zero."""
    if fam in ("subject_compare", "pct_change"):
        return bool(out.get("holds"))
    if fam == "count":
        return out.get("verdict", 0) > 0
    return None  # formula: a number, not a yes/no outcome; not balanced


def build_balanced(conn, rules, per_rule, target, max_tries, domain, seed, as_of_frac=0.8, vi_frac=0.5, min_history=24):
    rng = random.Random(seed)
    pt_default, commodities, markets, dates, latest = pools(conn, min_history=min_history)
    pricetypes = {r[0] for r in conn.execute("SELECT DISTINCT pricetype FROM prices WHERE priceflag='actual'")}
    print(f"pool: price type {pt_default} (available: {sorted(pricetypes)}); {len(commodities)} commodities, {len(markets)} markets, {len(dates)} reference months")
    items, report = [], {}
    for rid, rule in rules.items():
        fam = family_of(rule)
        pt = rule.get("pricetype") or pt_default      # the price type the rule names (round 16), else the database default
        if pt not in pricetypes:
            report[rid] = {"family": fam, "status": "SHORT", "reason": f"price type {pt} not in the database"}
            print(f"{rid:24s} {fam:14s} price type {pt} not in the database: no items")
            continue
        at_market = fam == "subject_compare" or (rule.get("entity") == "market" and fam in ("pct_change", "formula"))
        combos = [(c, m) for c in commodities for m in markets] if at_market else [(c, None) for c in commodities]
        if not combos:
            report[rid] = {"family": fam, "status": "no candidates"}
            continue
        need_pos = math.ceil(per_rule * target) if fam in ("subject_compare", "pct_change", "count") else None
        need_neg = (per_rule - need_pos) if need_pos is not None else None
        pos = neg = tries = skipped = 0
        seen, made = set(), []
        tried_fired = Counter()
        while len(made) < per_rule and tries < max_tries:
            tries += 1
            c, m = rng.choice(combos)
            as_of = rng.choice(dates) if (dates and rng.random() < as_of_frac) else None
            if as_of == latest:
                as_of = None
            key = (c, m, as_of)
            if key in seen:
                continue
            slots = {"commodity": c, "market": m, "pricetype": pt}
            if as_of:
                slots["as_of"] = as_of
            try:
                res = answer_mixed(conn, rule, slots)
            except Exception:  # noqa: BLE001 - a candidate the planner cannot compute is skipped and counted
                skipped += 1
                continue
            out = res["result"]
            if out.get("error") or any(t["value"] is None for t in res["quantities"]) or \
                    (fam == "formula" and out.get("result") is None) or (fam == "count" and not out.get("details")):
                skipped += 1
                continue
            f = fired_of(fam, out)
            if f is not None:
                tried_fired[f] += 1
                if f and pos >= need_pos:
                    continue
                if (not f) and neg >= need_neg:
                    continue
                pos, neg = (pos + 1, neg) if f else (pos, neg + 1)
            seen.add(key)
            if fam == "formula":
                gold_value, gold_text, holds, dtype = float(out["result"]), None, None, "predictive"
            elif fam == "count":
                gold_value, gold_text, holds, dtype = int(out["verdict"]), ", ".join(out["matched_entities"]) or "none", None, "compliance"
            else:
                gold_value, gold_text, holds, dtype = float(out.get("deviation_percent", out.get("subject") or 0.0)), out["verdict"], bool(out["holds"]), "compliance"
            lang = "vi" if rng.random() < vi_frac else "en"
            own = rule.get("question_templates") or {}
            if own and not own.get(lang):
                lang = "vi" if own.get("vi") else "en"
            # the author's questions, by kind: verdict / count / formula (default), the computed number ("numeric"), or a
            # condition on the computed number that the IR does not evaluate ("second_level", scored on the number)
            kinds = [("verdict", t) for t in (own.get(lang) or TEMPLATES[fam][lang])]
            kinds += [("numeric", t) for t in (rule.get("question_templates_numeric") or {}).get(lang, [])]
            kinds += [("second_level", t) for t in (rule.get("question_templates_second_level") or {}).get(lang, [])]
            kind, tmpl = rng.choice(kinds)
            q = with_as_of(tmpl.format(c=c, m=m or "", pt=pt.lower()), as_of, lang)
            gold_number = None
            if kind == "numeric":
                # percent deviation, currency difference (absolute threshold) or percent change (change rules)
                dev = out.get("deviation_percent", out.get("difference", out.get("subject")))
                gold_number = (100.0 + dev) if rule.get("numeric_kind") == "ratio_percent" and dev is not None else dev
            made.append({
                "domain": domain, "question": q, "lang": lang, "rule_id": rid, "gold_doc": rule.get("source"),
                "slots": slots, "evidence": "mixed", "decision_type": dtype, "family": fam,
                "perturbation": None, "passage": None, "question_kind": kind,
                "answer_kind": "number" if kind == "numeric" else None, "gold_number": gold_number,
                "gold_ir": {k: v for k, v in rule.items() if k not in ("keywords", "question_cues", "source", "question_templates",
                                                                        "question_templates_numeric", "question_templates_second_level", "numeric_kind")},
                "gold_quantities": {t["name"]: t["value"] for t in res["quantities"]},
                "gold_sql": {t["name"]: t["sql"] for t in res["quantities"]},
                "gold_value": gold_value, "gold_text": gold_text, "gold_holds": holds})
        short = bool(need_pos is not None and (pos < need_pos or neg < need_neg))
        report[rid] = {
            "family": fam, "requested": per_rule, "positive": pos if need_pos is not None else None,
            "negative": neg if need_pos is not None else None, "made": len(made), "tries": tries, "skipped": skipped,
            "candidates_total": len(combos) * len(dates) if dates else len(combos),
            "natural_positive_rate": round(tried_fired[True] / max(1, sum(tried_fired.values())), 3) if need_pos is not None else None,
            "status": "SHORT" if (short or len(made) < per_rule) else "ok",
            "question_kinds": dict(Counter(i["question_kind"] for i in made)),
        }
        print(f"{rid:24s} {fam:14s} made {len(made):3d}/{per_rule}  pos {pos}/{need_pos}  neg {neg}/{need_neg}  "
              f"tries {tries}  natural+ {report[rid]['natural_positive_rate']}  {report[rid]['status']}")
        items.extend(made)
    for i, it in enumerate(items):
        it["id"] = f"MR{i+1:04d}"
    return items, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--rules", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--per_rule", type=int, default=30)
    ap.add_argument("--target", type=float, default=0.5, help="share of positive outcomes wanted for compare, change and count rules")
    ap.add_argument("--max_tries", type=int, default=20000, help="candidate draws per rule before the rule is reported SHORT")
    ap.add_argument("--domain", default="vnm")
    ap.add_argument("--seed", type=int, default=16)
    ap.add_argument("--as_of_frac", type=float, default=0.8)
    ap.add_argument("--vi_frac", type=float, default=0.5)
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    rules = RuleTable(a.rules).rules
    items, report = build_balanced(conn, rules, a.per_rule, a.target, a.max_tries, a.domain, a.seed, a.as_of_frac, a.vi_frac)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.makedirs(os.path.dirname(a.report) or ".", exist_ok=True)
    with open(a.report, "w", encoding="utf-8") as f:
        json.dump({"per_rule": a.per_rule, "target": a.target, "max_tries": a.max_tries, "rules": report}, f,
                  ensure_ascii=False, indent=1)
    short = [r for r, v in report.items() if v.get("status") == "SHORT"]
    print(f"wrote {len(items)} items to {a.out}; SHORT rules: {short or 'none'}; report: {a.report}")


if __name__ == "__main__":
    main()
