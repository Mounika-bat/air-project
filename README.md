# Cars93 Data Insights

A complete Flask, SQLite, Pandas, Matplotlib, and Seaborn data analysis project.

## Features

- Downloads the Cars93 dataset from a public GitHub source
- Handles missing values, duplicates, inconsistent text, and price outliers
- Encodes key categorical columns
- Stores cleaned records in `data/cars.db`
- Provides five SQL insight queries
- Generates four charts in `static/charts`
- Displays results through a responsive Flask web interface

## Run

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

The first run downloads the source CSV and creates:

- `data/cars_raw.csv`
- `data/cars_clean.csv`
- `data/cars.db`
- Four PNG charts
