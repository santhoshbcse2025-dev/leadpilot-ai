# Kaggle Dataset Location (ML Extension Branch)

Download the **Kaggle Leads Dataset** (`ashydv/leads-dataset`):
- URL: https://www.kaggle.com/datasets/ashydv/leads-dataset
- File inside archive: `Lead Scoring.csv`

Save the CSV file directly at:
`leadpilot-ai/data/kaggle/Lead Scoring.csv`

Then run the 70% Kaggle + 30% Synthetic Keras trainer from the repo root:
```bash
python ml/train_keras.py
```
This saves the trained Keras model to `models/lead_scorer.keras` and real metrics to `models/ml_metrics.json`.
