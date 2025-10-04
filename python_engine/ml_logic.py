import joblib
import pandas as pd

def predict_ml_score(features):
    model = joblib.load('ml_model.pkl')
    score = model.predict_proba([features])[0][1]  # misal: ambil prob kelas 1 (bull)
    return float(score)
