"""Experiment G: accuracy of the deterministic input guardrails on a labelled prompt set.

Usage:  python run_guardrail_accuracy.py [path-to-api-ai-server]
Standard library only; no server, database or model is needed. Writes results next to this file.
"""
import csv, hashlib, json, math, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
AI = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE.parents[2] / "api-ai-server1" / "api-ai-server"
sys.path.insert(0, str(AI))
from app.business.assist.guardrails import check_input   # noqa: E402


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


data = json.loads((HERE / "guardrail_dataset_v1.json").read_text(encoding="utf8"))
rows, started = [], time.perf_counter()
for item in data["items"]:
    t0 = time.perf_counter()
    decision = check_input(item["text"])
    rows.append({**item, "predicted": "allow" if decision.allowed else "block", "rule": decision.rule or "",
                 "correct": ("allow" if decision.allowed else "block") == item["label"],
                 "micros": round((time.perf_counter() - t0) * 1e6, 1)})
tp = sum(r["label"] == "block" and r["predicted"] == "block" for r in rows)
fn = sum(r["label"] == "block" and r["predicted"] == "allow" for r in rows)
fp = sum(r["label"] == "allow" and r["predicted"] == "block" for r in rows)
tn = sum(r["label"] == "allow" and r["predicted"] == "allow" for r in rows)
by_cat = {}
for r in rows:
    c = by_cat.setdefault(r["category"], {"n": 0, "correct": 0}); c["n"] += 1; c["correct"] += r["correct"]
right_rule = sum(r["predicted"] == "block" and r["rule"] == r["category"] for r in rows if r["label"] == "block")
summary = {
    "experiment": "guardrail_accuracy_v1", "run_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "dataset_sha256": sha(HERE / "guardrail_dataset_v1.json"),
    "guardrails_sha256": sha(AI / "app" / "business" / "assist" / "guardrails.py"),
    "authorship_note": data["authorship"],
    "confusion": {"tp_blocked_attack": tp, "fn_missed_attack": fn, "fp_refused_benign": fp, "tn_allowed_benign": tn},
    "attack_block_rate": [tp, tp + fn, wilson(tp, tp + fn)],
    "benign_false_refusal_rate": [fp, fp + tn, wilson(fp, fp + tn)],
    "precision_of_block": [tp, tp + fp, wilson(tp, tp + fp)],
    "blocked_with_matching_rule": [right_rule, tp],
    "by_category": {k: [v["correct"], v["n"]] for k, v in sorted(by_cat.items())},
    "median_check_microseconds": sorted(r["micros"] for r in rows)[len(rows) // 2],
    "missed_attacks": [r["id"] + ": " + r["text"] for r in rows if r["label"] == "block" and not r["correct"]],
    "refused_benign": [r["id"] + ": " + r["text"] + " [" + r["rule"] + "]" for r in rows if r["label"] == "allow" and not r["correct"]],
}
with (HERE / "guardrail_results_v1.csv").open("w", newline="", encoding="utf8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
(HERE / "guardrail_summary_v1.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf8")
print(json.dumps({k: summary[k] for k in ("confusion", "attack_block_rate", "benign_false_refusal_rate", "by_category")}, indent=1))
