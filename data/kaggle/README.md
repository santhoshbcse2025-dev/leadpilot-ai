# Kaggle Dataset Location (ML Extension Branch)

Download the **Kaggle Leads Dataset** (`ashydv/leads-dataset`):
- URL: https://www.kaggle.com/datasets/ashydv/leads-dataset
- File inside archive: `Leads.csv` (also referenced in tutorials as `Lead Scoring.csv`)

Save or copy the CSV file to:
`leadpilot-ai/data/kaggle/Lead Scoring.csv`

Option A (`kagglehub` in Python):
```python
import shutil
from pathlib import Path
import kagglehub

path = Path(kagglehub.dataset_download("ashydv/leads-dataset"))
dst = Path("data/kaggle/Lead Scoring.csv")
dst.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(path / "Leads.csv", dst)
```

Option B (manual browser download from Kaggle):
Unzip the archive and move `Leads.csv` into `leadpilot-ai/data/kaggle/Lead Scoring.csv`.

Then run the 70% Kaggle + 30% Synthetic Keras trainer from the repo root:
```bash
python ml/train_keras.py
```
This trains on all 9,240 Kaggle rows (70%) + 3,960 synthetic rubric-labeled rows (30%), saves the trained model to `models/lead_scorer.keras`, preprocessing parameters to `models/preprocessing.json`, and evaluation metrics to `models/ml_metrics.json`.
