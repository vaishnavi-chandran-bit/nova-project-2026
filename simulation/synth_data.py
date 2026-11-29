"""Synthetic labelled emergency calls for training/evaluating a severity model.

IMPORTANT: this is *synthetic*. The "true" severity comes from a hidden process
(phrase weights, a non-linear victims effect, two interaction terms, label noise)
that deliberately differs from the rule-based scorer in core/analyzer.py. Results
measured on it show the pipeline works; they are NOT evidence of real-world accuracy.
"""
import math
import random

# phrase -> contribution to true severity (unknown to the rule-based scorer)
VOCAB = {
    "medical": {"chest pain": 1.5, "cardiac arrest": 3.5, "not breathing": 3.0, "unconscious": 2.5,
                "severe bleeding": 2.5, "bleeding": 1.0, "seizure": 1.5, "stroke symptoms": 2.5,
                "difficulty breathing": 2.0, "allergic reaction": 1.5, "conscious and alert": -1.0,
                "minor injury": -1.5, "fainted": 0.5, "elderly patient": 0.8},
    "accident": {"multi-vehicle pileup": 2.5, "highway": 1.0, "motorcycle involved": 1.2,
                 "vehicle overturned": 1.8, "pedestrian hit": 2.2, "trapped in car": 2.5,
                 "fuel leaking": 1.5, "fender bender": -2.0, "no injuries": -2.0,
                 "minor collision": -1.5, "child involved": 1.0},
    "fire": {"building on fire": 1.5, "trapped inside": 2.8, "explosion": 2.5, "gas leak": 2.0,
             "spreading fast": 1.5, "smoke visible": 0.3, "small kitchen fire": -1.5,
             "chemical storage": 2.0, "false alarm": -3.0, "collapsed roof": 2.2, "vehicle fire": 0.2},
    "crime": {"armed suspect": 2.5, "weapon seen": 2.0, "hostage": 3.0, "assault in progress": 1.8,
              "burglary": 0.5, "suspect fled": -1.0, "noise complaint": -2.5, "shots fired": 3.0,
              "domestic dispute": 1.0, "theft reported": -0.5},
}
BASE = {"medical": 4.2, "accident": 4.6, "fire": 5.4, "crime": 3.8}
FILLER = ["caller reports", "at the junction", "near the market", "on main road", "urgent",
          "please hurry", "several bystanders", "reported by neighbour"]

# used only to build the "paraphrased" stress-test set
PARAPHRASE = {
    "cardiac arrest": "heart has stopped", "not breathing": "no sign of breath",
    "unconscious": "passed out cold", "severe bleeding": "losing a lot of blood",
    "chest pain": "pain in the chest", "trapped inside": "stuck inside",
    "trapped in car": "stuck in the vehicle", "explosion": "huge blast",
    "armed suspect": "man with a gun", "shots fired": "gunfire heard",
    "hostage": "person held captive", "multi-vehicle pileup": "many cars crashed together",
    "fender bender": "slight bump", "stroke symptoms": "face drooping and slurred speech",
    "spreading fast": "flames moving quickly", "gas leak": "smell of gas",
    "weapon seen": "something that looks like a knife", "false alarm": "probably a mistake",
}


def _true_severity(rng, etype, victims, phrases):
    s = BASE[etype] + 1.1 * math.sqrt(victims) + sum(VOCAB[etype][p] for p in phrases)
    if etype == "fire" and "trapped inside" in phrases:
        s += 1.0                                   # interaction
    if etype == "accident" and "highway" in phrases and victims >= 3:
        s += 0.8                                   # interaction
    s += rng.gauss(0, 0.6)                         # label noise (dispatcher judgement)
    return round(min(10.0, max(1.0, s)), 2)


def generate_calls(n, seed=0):
    """Return dict of parallel lists: type, victims, phrases, description, severity."""
    rng = random.Random(seed)
    out = {"type": [], "victims": [], "phrases": [], "description": [], "severity": []}
    for _ in range(n):
        etype = rng.choices(list(VOCAB), [0.40, 0.25, 0.15, 0.20])[0]
        victims = rng.choices(range(9), [20, 20, 15, 10, 8, 6, 4, 3, 2])[0]
        k = rng.choices([0, 1, 2, 3], [1, 3, 3, 1])[0]
        phrases = rng.sample(list(VOCAB[etype]), k)
        words = phrases + rng.sample(FILLER, rng.choice([0, 1, 2]))
        rng.shuffle(words)
        out["type"].append(etype)
        out["victims"].append(victims)
        out["phrases"].append(phrases)
        out["description"].append(", ".join(words))
        out["severity"].append(_true_severity(rng, etype, victims, phrases))
    return out


def paraphrase(descriptions):
    """Rewrite known phrases with unseen wording (unmapped phrases stay as-is)."""
    result = []
    for d in descriptions:
        for old, new in PARAPHRASE.items():
            d = d.replace(old, new)
        result.append(d)
    return result
