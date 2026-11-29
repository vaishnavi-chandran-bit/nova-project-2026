"""Optional ML severity model (needs scikit-learn). The rule-based scorer in
core/analyzer.py stays the fallback, so the system works without this module.

Security note: models are saved with joblib (pickle). Only load files you trained.
"""
import numpy as np
from scipy.sparse import csr_matrix, hstack

EVENT_TYPES = ["medical", "accident", "fire", "crime"]


class SeverityModel:
    def __init__(self, n_estimators=300, random_state=0):
        from sklearn.ensemble import GradientBoostingRegressor
        from sklearn.feature_extraction.text import CountVectorizer
        self.vec = CountVectorizer(ngram_range=(1, 2), min_df=3)
        self.reg = GradientBoostingRegressor(n_estimators=n_estimators, max_depth=3,
                                             learning_rate=0.08, subsample=0.8,
                                             random_state=random_state)

    # features = [one-hot type | victims | bag of 1-2 grams of the description]
    def _features(self, types, victims, descriptions, fit=False):
        text = (self.vec.fit_transform if fit else self.vec.transform)(descriptions)
        onehot = np.array([[t == k for k in EVENT_TYPES] for t in types], dtype=float)
        vic = np.array(victims, dtype=float).reshape(-1, 1)
        return hstack([csr_matrix(onehot), csr_matrix(vic), text]).tocsr()

    def fit(self, types, victims, descriptions, severity):
        self.reg.fit(self._features(types, victims, descriptions, fit=True), severity)
        return self

    def predict(self, types, victims, descriptions):
        raw = self.reg.predict(self._features(types, victims, descriptions))
        return np.clip(raw, 1.0, 10.0)

    def predict_one(self, etype, victims=0, description=""):
        etype = getattr(etype, "value", etype)
        return float(self.predict([etype], [victims], [description])[0])

    def top_features(self, k=10):
        names = EVENT_TYPES + ["victims"] + list(self.vec.get_feature_names_out())
        order = np.argsort(self.reg.feature_importances_)[::-1][:k]
        return [(names[i], float(self.reg.feature_importances_[i])) for i in order]

    def save(self, path):
        import joblib
        joblib.dump(self, path)

    @staticmethod
    def load(path):
        import joblib
        return joblib.load(path)
