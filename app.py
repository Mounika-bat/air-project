from pathlib import Path
from io import BytesIO
from urllib.request import urlopen

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
import sqlite3
from flask import Flask, jsonify, render_template, request


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
CHART_DIR = STATIC_DIR / "charts"
RAW_CSV = DATA_DIR / "cars_raw.csv"
CLEAN_CSV = DATA_DIR / "cars_clean.csv"
DB_PATH = DATA_DIR / "cars.db"
DATA_URL = "https://raw.githubusercontent.com/selva86/datasets/master/Cars93.csv"

DATA_DIR.mkdir(parents=True, exist_ok=True)
CHART_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
sns.set_theme(style="whitegrid")


def download_data():
    if RAW_CSV.exists():
        return

    try:
        with urlopen(DATA_URL, timeout=30) as response:
            RAW_CSV.write_bytes(response.read())
    except Exception as exc:
        raise RuntimeError(
            "Could not download the Cars93 dataset. Check your internet connection."
        ) from exc


def clean_cars(df):
    df = df.copy()
    df.columns = [str(column).strip().lower().replace(".", "_").replace(" ", "_") for column in df.columns]
    if "enginesize" in df.columns:
        df = df.rename(columns={"enginesize": "engine_size"})
    df = df.replace(["", "NA", "N/A", "null"], pd.NA)
    df = df.drop_duplicates()

    numeric_columns = [
        "min_price",
        "price",
        "max_price",
        "mpg_city",
        "mpg_highway",
        "engine_size",
        "horsepower",
        "rpm",
        "rev_per_mile",
        "fuel_tank_capacity",
        "passengers",
        "length",
        "wheelbase",
        "width",
        "turn_circle",
        "rear_seat_room",
        "luggage_room",
        "weight",
    ]
    for column in numeric_columns:
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")

    for column in ["manufacturer", "model", "type", "airbags", "drivetrain", "cylinders", "man_trans_avail", "origin", "make"]:
        if column in df.columns:
            df[column] = df[column].fillna("Unknown").astype(str).str.strip()

    numeric_for_imputation = [
        column for column in numeric_columns
        if column in df.columns and pd.api.types.is_numeric_dtype(df[column])
    ]
    df[numeric_for_imputation] = df[numeric_for_imputation].fillna(
        df[numeric_for_imputation].median(numeric_only=True)
    )

    if "price" in df.columns:
        q1 = df["price"].quantile(0.25)
        q3 = df["price"].quantile(0.75)
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        original_price = df["price"].copy()
        df["price"] = df["price"].clip(lower=lower, upper=upper)
        df["price_outlier_winsorized"] = (
            (original_price < lower) | (original_price > upper)
        ).astype(int)

    for column in ["manufacturer", "type", "drivetrain", "origin"]:
        if column in df.columns:
            df[f"{column}_encoded"] = pd.factorize(df[column])[0]

    df = df.dropna(subset=["manufacturer", "model", "price"], how="any")
    return df


def prepare_database(df):
    with sqlite3.connect(DB_PATH) as connection:
        df.to_sql("cars", connection, if_exists="replace", index=False)


def create_charts(df):
    plt.figure(figsize=(9, 5))
    sns.histplot(df["price"], bins=18, kde=True, color="#2563eb")
    plt.title("Distribution of Vehicle Prices")
    plt.xlabel("Price (USD thousands)")
    plt.ylabel("Number of vehicles")
    plt.tight_layout()
    plt.savefig(CHART_DIR / "price_distribution.png", dpi=150)
    plt.close()

    plt.figure(figsize=(10, 5))
    sns.boxplot(data=df, x="type", y="price", palette="Set2")
    plt.title("Vehicle Price by Type")
    plt.xlabel("Vehicle type")
    plt.ylabel("Price (USD thousands)")
    plt.xticks(rotation=20)
    plt.tight_layout()
    plt.savefig(CHART_DIR / "price_by_type.png", dpi=150)
    plt.close()

    plt.figure(figsize=(9, 5))
    sns.scatterplot(data=df, x="horsepower", y="mpg_highway", hue="type", s=80)
    plt.title("Horsepower vs Highway MPG")
    plt.xlabel("Horsepower")
    plt.ylabel("Highway MPG")
    plt.tight_layout()
    plt.savefig(CHART_DIR / "horsepower_mpg.png", dpi=150)
    plt.close()

    plt.figure(figsize=(9, 5))
    sns.countplot(data=df, x="origin", hue="type", palette="tab10")
    plt.title("Vehicle Origin and Type")
    plt.xlabel("Origin")
    plt.ylabel("Number of vehicles")
    plt.tight_layout()
    plt.savefig(CHART_DIR / "origin_type.png", dpi=150)
    plt.close()


def build_project():
    download_data()
    raw = pd.read_csv(RAW_CSV)
    cleaned = clean_cars(raw)
    cleaned.to_csv(CLEAN_CSV, index=False)
    prepare_database(cleaned)
    create_charts(cleaned)
    return cleaned


cleaned_cars = build_project()


QUERIES = {
    "Top 10 most expensive cars": """
        SELECT make, manufacturer, type, price, horsepower
        FROM cars
        ORDER BY price DESC
        LIMIT 10
    """,
    "Average price by origin": """
        SELECT origin, ROUND(AVG(price), 2) AS average_price,
               COUNT(*) AS vehicle_count
        FROM cars
        GROUP BY origin
        ORDER BY average_price DESC
    """,
    "Average highway MPG by vehicle type": """
        SELECT type, ROUND(AVG(mpg_highway), 2) AS average_mpg,
               ROUND(AVG(horsepower), 1) AS average_horsepower
        FROM cars
        GROUP BY type
        ORDER BY average_mpg DESC
    """,
    "Cars with more than 200 horsepower": """
        SELECT make, type, price, horsepower
        FROM cars
        WHERE horsepower > 200
        ORDER BY horsepower DESC
    """,
    "Manufacturer summary": """
        SELECT manufacturer,
               COUNT(*) AS model_count,
               ROUND(AVG(price), 2) AS average_price,
               ROUND(MAX(horsepower), 1) AS max_horsepower
        FROM cars
        GROUP BY manufacturer
        HAVING COUNT(*) >= 2
        ORDER BY model_count DESC, average_price DESC
    """,
}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/summary")
def summary():
    with sqlite3.connect(DB_PATH) as connection:
        data = pd.read_sql_query("SELECT * FROM cars", connection)

    summary_data = {
        "vehicle_count": int(len(data)),
        "average_price": round(float(data["price"].mean()), 2),
        "median_price": round(float(data["price"].median()), 2),
        "average_mpg": round(float(data["mpg_highway"].mean()), 2),
        "manufacturer_count": int(data["manufacturer"].nunique()),
    }

    origin_rows = pd.read_sql_query(
        "SELECT origin, COUNT(*) AS count FROM cars GROUP BY origin", sqlite3.connect(DB_PATH)
    )
    summary_data["origin_counts"] = {
        row["origin"]: int(row["count"]) for row in origin_rows.to_dict("records")
    }
    return jsonify(summary_data)


@app.route("/api/cars")
def cars():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(request.args.get("per_page", 20, type=int), 100)
    search = request.args.get("search", "").strip()
    offset = (page - 1) * per_page

    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        if search:
            where = "WHERE make LIKE ? OR manufacturer LIKE ? OR type LIKE ?"
            parameters = [f"%{search}%"] * 3
            total = connection.execute(
                f"SELECT COUNT(*) FROM cars {where}", parameters
            ).fetchone()[0]
        else:
            where = ""
            parameters = []
            total = connection.execute("SELECT COUNT(*) FROM cars").fetchone()[0]

        rows = connection.execute(
            f"""
            SELECT make, manufacturer, model, type, origin, price,
                   horsepower, mpg_city, mpg_highway, engine_size
            FROM cars
            {where}
            ORDER BY price DESC
            LIMIT ? OFFSET ?
            """,
            parameters + [per_page, offset],
        ).fetchall()

    return jsonify({
        "page": page,
        "per_page": per_page,
        "total": total,
        "cars": [dict(row) for row in rows],
    })


@app.route("/api/queries")
def sql_queries():
    results = {}
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        for title, sql in QUERIES.items():
            rows = connection.execute(sql).fetchall()
            results[title] = [dict(row) for row in rows]
    return jsonify(results)


@app.route("/api/insights")
def insights():
    with sqlite3.connect(DB_PATH) as connection:
        highest_price = pd.read_sql_query(
            "SELECT make, price FROM cars ORDER BY price DESC LIMIT 1", connection
        ).iloc[0]
        efficient = pd.read_sql_query(
            "SELECT make, mpg_highway FROM cars ORDER BY mpg_highway DESC LIMIT 1", connection
        ).iloc[0]
        powerful = pd.read_sql_query(
            "SELECT make, horsepower FROM cars ORDER BY horsepower DESC LIMIT 1", connection
        ).iloc[0]

    return jsonify({
        "highest_price": {
            "name": highest_price["make"],
            "value": round(float(highest_price["price"]), 2),
        },
        "most_efficient": {
            "name": efficient["make"],
            "value": int(efficient["mpg_highway"]),
        },
        "most_powerful": {
            "name": powerful["make"],
            "value": int(powerful["horsepower"]),
        },
    })


if __name__ == "__main__":
    app.run(debug=True)
