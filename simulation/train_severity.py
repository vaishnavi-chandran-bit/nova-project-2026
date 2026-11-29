"""Train and evaluate the ML severity model against the rule-based scorer.

Usage:  python -m simulation.train_severity [--n 6000] [--out models/severity.joblib]
"""
import argparse
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

from core.analyzer import analyze_severity
from core.severity_model import SeverityModel
from simulation.synth_data import generate_calls, paraphrase

SEVERE = 7.0


def scores(y, pred):
    y, pred = np.asarray(y), np.asarray(pred)
    tp = np.sum((pred >= SEVERE) & (y >= SEVERE))
    prec = tp / max(1, np.sum(pred >= SEVERE))
    rec = tp / max(1, np.sum(y >= SEVERE))
    return {"MAE": np.mean(np.abs(y - pred)), "Spearman": spearmanr(y, pred)[0],
            "Severe F1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}


def main(n=6000, out="models/severity.joblib", seed=0):
    data = generate_calls(n, seed)
    cut = int(0.8 * n)
    tr = {k: v[:cut] for k, v in data.items()}
    te = {k: v[cut:] for k, v in data.items()}

    model = SeverityModel().fit(tr["type"], tr["victims"], tr["description"], tr["severity"])

    type_mean = {t: np.mean([s for ty, s in zip(tr["type"], tr["severity"]) if ty == t])
                 for t in set(tr["type"])}
    sets = {"held-out test": te["description"], "paraphrased test": paraphrase(te["description"])}

    print(f"trained on {cut} synthetic calls, evaluated on {n - cut} unseen calls\n")
    for name, descs in sets.items():
        preds = {
            "type-mean baseline": [type_mean[t] for t in te["type"]],
            "rule-based": [analyze_severity(t, v, d) for t, v, d in zip(te["type"], te["victims"], descs)],
            "ML (gradient boosting)": model.predict(te["type"], te["victims"], descs),
        }
        print(f"--- {name} ---")
        print(f"{'scorer':<24}{'MAE':>7}{'Spearman':>10}{'Severe F1':>11}")
        for label, p in preds.items():
            m = scores(te["severity"], p)
            print(f"{label:<24}{m['MAE']:>7.2f}{m['Spearman']:>10.3f}{m['Severe F1']:>11.3f}")
        print()

    print("top features:", ", ".join(f"{n} ({w:.2f})" for n, w in model.top_features(8)))
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        model.save(out)
        print(f"\nsaved model to {out}")
    return model


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=6000)
    ap.add_argument("--out", default="models/severity.joblib")
    a = ap.parse_args()
    main(a.n, a.out)
