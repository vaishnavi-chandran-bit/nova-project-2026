import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core.analyzer import analyze_severity
from simulation.synth_data import PARAPHRASE, VOCAB, generate_calls, paraphrase


# ---------- synthetic data ----------
def test_synthetic_data_is_deterministic_and_in_range():
    a, b = generate_calls(300, seed=4), generate_calls(300, seed=4)
    assert a == b
    assert all(1.0 <= s <= 10.0 for s in a["severity"])
    assert set(a["type"]) <= set(VOCAB)


def test_paraphrase_replaces_known_phrases():
    assert paraphrase(["cardiac arrest, urgent"]) == [f"{PARAPHRASE['cardiac arrest']}, urgent"]
    assert paraphrase(["nothing to change"]) == ["nothing to change"]


# ---------- API integration (stub models: no scikit-learn needed) ----------
class Stub:
    def __init__(self, value=None, fail=False):
        self.value, self.fail = value, fail

    def predict_one(self, etype, victims, description):
        if self.fail:
            raise RuntimeError("boom")
        return self.value


def post(tmp_path, model):
    client = TestClient(create_app(tmp_path / "t.db", severity_model=model))
    return client.post("/emergencies", json={"type": "medical", "location": 3,
                                             "victims": 1, "description": "chest pain"}).json()


def test_api_uses_model_and_clamps(tmp_path):
    r = post(tmp_path, Stub(9.5))
    assert (r["severity"], r["severity_source"]) == (9.5, "ml")
    assert post(tmp_path, Stub(42.0))["severity"] == 10.0


def test_api_falls_back_to_rules_when_model_fails(tmp_path):
    r = post(tmp_path, Stub(fail=True))
    assert r["severity_source"] == "rules"
    assert r["severity"] == analyze_severity("medical", 1, "chest pain")


def test_api_without_model_uses_rules(tmp_path):
    assert post(tmp_path, None)["severity_source"] == "rules"


# ---------- real model (skipped if scikit-learn is missing) ----------
@pytest.fixture(scope="module")
def trained():
    pytest.importorskip("sklearn")
    from core.severity_model import SeverityModel
    d = generate_calls(2000, seed=1)
    cut = 1600
    model = SeverityModel(n_estimators=120).fit(d["type"][:cut], d["victims"][:cut],
                                                d["description"][:cut], d["severity"][:cut])
    return model, {k: v[cut:] for k, v in d.items()}


def test_model_beats_rules_on_heldout_synthetic_data(trained):
    model, te = trained
    ml = np.mean(np.abs(np.array(te["severity"]) -
                        model.predict(te["type"], te["victims"], te["description"])))
    rules = np.mean(np.abs(np.array(te["severity"]) -
                           [analyze_severity(t, v, d) for t, v, d in
                            zip(te["type"], te["victims"], te["description"])]))
    assert ml < rules


def test_model_outputs_are_bounded_and_accept_enums(trained):
    from core.models import EmergencyType
    model, te = trained
    p = model.predict(te["type"], te["victims"], te["description"])
    assert p.min() >= 1.0 and p.max() <= 10.0
    assert 1.0 <= model.predict_one(EmergencyType.FIRE, 3, "trapped inside, explosion") <= 10.0
    assert model.predict_one("fire", 3, "trapped inside, explosion") > model.predict_one("fire", 0, "false alarm")


def test_model_save_load_roundtrip(trained, tmp_path):
    from core.severity_model import SeverityModel
    model, te = trained
    path = tmp_path / "m.joblib"
    model.save(path)
    again = SeverityModel.load(path)
    assert np.allclose(model.predict(te["type"], te["victims"], te["description"]),
                       again.predict(te["type"], te["victims"], te["description"]))
