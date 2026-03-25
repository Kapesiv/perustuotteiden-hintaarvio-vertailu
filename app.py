import os
import re
import sqlite3
from csv import DictReader, writer
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path

import requests
from flask import Flask, Response, jsonify, redirect, render_template, request, url_for

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "price_history.db"
LOCAL_PRICE_FILE = BASE_DIR / "data" / "current_prices.csv"
IMPORTS_DIR = BASE_DIR / "data" / "imports"
PROCESSED_IMPORTS_DIR = IMPORTS_DIR / "processed"
REJECTED_IMPORTS_DIR = IMPORTS_DIR / "rejected"

STORE_ORDER = ["S-kaupat", "K-Ruoka", "Lidl"]
STORE_COLORS = {
    "S-kaupat": "#2f7d5c",
    "K-Ruoka": "#c44f2b",
    "Lidl": "#eb9b3a",
}
WEEKDAY_LABELS = {
    0: "Maanantai",
    1: "Tiistai",
    2: "Keskiviikko",
    3: "Torstai",
    4: "Perjantai",
    5: "Lauantai",
    6: "Sunnuntai",
}
REQUIRED_IMPORT_COLUMNS = ("snapshot_date", "store", "product_id", "price")

PRODUCTS = [
    {
        "id": "chicken_mince",
        "label": "Kanan jauheliha 400 g",
        "category": "Liha",
        "unit": "EUR / pack",
        "protein_g": 88,
        "default_qty": 1,
    },
    {
        "id": "beef_mince",
        "label": "Naudan jauheliha 10 %",
        "category": "Liha",
        "unit": "EUR / pack",
        "protein_g": 80,
        "default_qty": 1,
    },
    {
        "id": "eggs_10",
        "label": "Kananmunat 10 kpl",
        "category": "Proteiini",
        "unit": "EUR / pack",
        "protein_g": 65,
        "default_qty": 1,
    },
    {
        "id": "milk_1l",
        "label": "Maito 1 l",
        "category": "Perus",
        "unit": "EUR / l",
        "protein_g": 34,
        "default_qty": 2,
    },
    {
        "id": "oat_drink_1l",
        "label": "Kaurajuoma 1 l",
        "category": "Perus",
        "unit": "EUR / l",
        "protein_g": 10,
        "default_qty": 1,
    },
    {
        "id": "pasta_1kg",
        "label": "Pasta 1 kg",
        "category": "Kuiva",
        "unit": "EUR / pack",
        "protein_g": 120,
        "default_qty": 1,
    },
    {
        "id": "rice_1kg",
        "label": "Riisi 1 kg",
        "category": "Kuiva",
        "unit": "EUR / pack",
        "protein_g": 70,
        "default_qty": 1,
    },
    {
        "id": "bananas_1kg",
        "label": "Banaani 1 kg",
        "category": "Hedelmat",
        "unit": "EUR / kg",
        "protein_g": 11,
        "default_qty": 1,
    },
]

PRODUCT_INDEX = {product["id"]: product for product in PRODUCTS}
DEFAULT_BASKET = {product["id"]: product["default_qty"] for product in PRODUCTS}

CURRENT_PRICES = {
    ("S-kaupat", "chicken_mince"): 4.39,
    ("S-kaupat", "beef_mince"): 5.19,
    ("S-kaupat", "eggs_10"): 2.35,
    ("S-kaupat", "milk_1l"): 1.15,
    ("S-kaupat", "oat_drink_1l"): 2.05,
    ("S-kaupat", "pasta_1kg"): 1.59,
    ("S-kaupat", "rice_1kg"): 2.25,
    ("S-kaupat", "bananas_1kg"): 1.79,
    ("K-Ruoka", "chicken_mince"): 4.55,
    ("K-Ruoka", "beef_mince"): 5.45,
    ("K-Ruoka", "eggs_10"): 2.49,
    ("K-Ruoka", "milk_1l"): 1.19,
    ("K-Ruoka", "oat_drink_1l"): 2.09,
    ("K-Ruoka", "pasta_1kg"): 1.69,
    ("K-Ruoka", "rice_1kg"): 2.39,
    ("K-Ruoka", "bananas_1kg"): 1.95,
    ("Lidl", "chicken_mince"): 4.25,
    ("Lidl", "beef_mince"): 4.99,
    ("Lidl", "eggs_10"): 2.19,
    ("Lidl", "milk_1l"): 1.05,
    ("Lidl", "oat_drink_1l"): 1.95,
    ("Lidl", "pasta_1kg"): 1.39,
    ("Lidl", "rice_1kg"): 2.09,
    ("Lidl", "bananas_1kg"): 1.69,
}

K_RUOKA_PRODUCT_URLS = {
    "chicken_mince": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-kanan-jauheliha-400g-6410405284075",
    "beef_mince": "https://www.k-ruoka.fi/kauppa/tuote/snellman-kunnon-naudanjauheliha-10-400g-6409620011702",
    "eggs_10": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-vapaan-kanan-munia-m10-580g-6410402016242",
    "milk_1l": "https://www.k-ruoka.fi/kauppa/tuote/arla-rasvaton-maito-1l-luomu-6413300015058",
    "oat_drink_1l": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-kaurajuoma-1l-esl-6410405336446",
    "pasta_1kg": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-spagetti-1kg-6410405242266",
    "rice_1kg": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-pitkajyvainen-riisi-1kg-6410402014347",
    "bananas_1kg": "https://www.k-ruoka.fi/kauppa/tuote/pirkka-banaani-kg-2000818700008",
}


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def parse_euro_amount(text):
    normalized = str(text).strip().replace(",", ".")
    return round(float(normalized), 2)


def try_fetch_k_ruoka_live_prices():
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
            )
        }
    )

    cookie = os.environ.get("K_RUOKA_COOKIE")
    if cookie:
        session.headers["Cookie"] = cookie

    prices = {}
    checked = 0

    try:
        for product_id, url in K_RUOKA_PRODUCT_URLS.items():
            response = session.get(url, timeout=10)
            checked += 1
            html = response.text

            if "Just a moment..." in html or "Enable JavaScript and cookies to continue" in html:
                return {
                    "store": "K-Ruoka",
                    "mode": "blocked",
                    "message": "Cloudflare estaa suoran backend-haun tassa ymparistossa.",
                    "checked": checked,
                    "prices": {},
                }

            unit_match = re.search(r"Yksikköhinta\s*([0-9]+,[0-9]{2})\s*€", html)
            item_match = re.search(r"(?:Etuhinta|Hinta(?: noin)?)\s*([0-9]+,[0-9]{2})\s*€", html)
            match = unit_match or item_match

            if match:
                prices[product_id] = parse_euro_amount(match.group(1))

        return {
            "store": "K-Ruoka",
            "mode": "live" if prices else "unavailable",
            "message": (
                f"{len(prices)} tuotetta haettu live-lahteesta."
                if prices
                else "Live-haku ei palauttanut kaytettavaa hintaa."
            ),
            "checked": checked,
            "prices": prices,
        }
    except requests.RequestException as error:
        return {
            "store": "K-Ruoka",
            "mode": "error",
            "message": f"Live-haku epaonnistui: {error.__class__.__name__}",
            "checked": checked,
            "prices": {},
        }


def get_live_store_statuses():
    if os.environ.get("ALLOW_PUBLIC_STORE_FETCH") != "1":
        return [
            {
                "store": "K-Ruoka",
                "mode": "disabled",
                "message": (
                    "Live-adapteri on pois paalta turvallisuuden vuoksi. Julkista hakua ei kayteta "
                    "automaattisesti ilman erikseen sallittua datalahdetta tai API:a."
                ),
                "checked": 0,
                "prices": {},
            }
        ]

    k_ruoka = try_fetch_k_ruoka_live_prices()
    return [k_ruoka]


def apply_live_overrides(rows, live_statuses):
    overrides = {}
    for status in live_statuses:
        if status["mode"] not in {"live", "live-partial"}:
            continue
        for product_id, price in status["prices"].items():
            overrides[(status["store"], product_id)] = price

    updated_rows = []
    for row in rows:
        live_price = overrides.get((row["store"], row["product_id"]))
        if live_price is not None:
            row = {**row, "price": live_price}
        updated_rows.append(row)
    return updated_rows


def compute_seed_price(store, product_id, snapshot_date):
    current = CURRENT_PRICES[(store, product_id)]
    store_index = STORE_ORDER.index(store)
    product_index = list(PRODUCT_INDEX).index(product_id)
    days_ago = (date.today() - snapshot_date).days
    wave = ((days_ago + product_index + store_index) % 5 - 2) * 0.04
    weekday = (snapshot_date.weekday() - 2) * 0.015
    slow_trend = ((days_ago % 9) - 4) * 0.01
    price = current + wave + weekday + slow_trend
    return round(max(price, 0.79), 2)


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    REJECTED_IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS price_history (
                snapshot_date TEXT NOT NULL,
                store TEXT NOT NULL,
                product_id TEXT NOT NULL,
                product_label TEXT NOT NULL,
                category TEXT NOT NULL,
                unit TEXT NOT NULL,
                protein_g INTEGER NOT NULL,
                price REAL NOT NULL,
                PRIMARY KEY (snapshot_date, store, product_id)
            )
            """
        )

        row_count = connection.execute(
            "SELECT COUNT(*) AS count FROM price_history"
        ).fetchone()["count"]

        if row_count:
            ensure_daily_snapshots(connection)
            return

        rows = []
        for offset in range(27, -1, -1):
            snapshot_date = date.today() - timedelta(days=offset)
            for store in STORE_ORDER:
                for product in PRODUCTS:
                    rows.append(
                        (
                            snapshot_date.isoformat(),
                            store,
                            product["id"],
                            product["label"],
                            product["category"],
                            product["unit"],
                            product["protein_g"],
                            compute_seed_price(store, product["id"], snapshot_date),
                        )
                    )

        connection.executemany(
            """
            INSERT INTO price_history (
                snapshot_date,
                store,
                product_id,
                product_label,
                category,
                unit,
                protein_g,
                price
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def ensure_daily_snapshots(connection):
    latest_date = connection.execute(
        "SELECT MAX(snapshot_date) AS latest_date FROM price_history"
    ).fetchone()["latest_date"]
    if not latest_date:
        return 0

    latest_rows = connection.execute(
        """
        SELECT store, product_id, product_label, category, unit, protein_g, price
        FROM price_history
        WHERE snapshot_date = ?
        ORDER BY store, product_id
        """,
        (latest_date,),
    ).fetchall()

    next_date = date.fromisoformat(latest_date) + timedelta(days=1)
    rows = []

    while next_date <= date.today():
        for row in latest_rows:
            row = dict(row)
            rows.append(
                (
                    next_date.isoformat(),
                    row["store"],
                    row["product_id"],
                    row["product_label"],
                    row["category"],
                    row["unit"],
                    row["protein_g"],
                    row["price"],
                )
            )
        next_date += timedelta(days=1)

    if rows:
        connection.executemany(
            """
            INSERT OR IGNORE INTO price_history (
                snapshot_date,
                store,
                product_id,
                product_label,
                category,
                unit,
                protein_g,
                price
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return len(rows)


def build_snapshot_row(snapshot_date, store, product_id, price):
    product = PRODUCT_INDEX[product_id]
    return (
        snapshot_date,
        store,
        product_id,
        product["label"],
        product["category"],
        product["unit"],
        product["protein_g"],
        parse_euro_amount(price),
    )


class ImportValidationError(ValueError):
    pass


def normalize_snapshot_date(value, line_number):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise ImportValidationError(
            f"Rivi {line_number}: snapshot_date ei ole muodossa YYYY-MM-DD."
        ) from error


def validate_import_file(csv_path):
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing_columns = [name for name in REQUIRED_IMPORT_COLUMNS if name not in fieldnames]
        if missing_columns:
            raise ImportValidationError(
                "CSV:sta puuttuu sarakkeita: " + ", ".join(missing_columns)
            )

        rows = []
        seen = set()
        snapshot_dates = set()

        for line_number, raw in enumerate(reader, start=2):
            snapshot_date = (raw.get("snapshot_date") or "").strip()
            store = (raw.get("store") or "").strip()
            product_id = (raw.get("product_id") or "").strip()
            price_text = (raw.get("price") or "").strip()

            if not snapshot_date:
                raise ImportValidationError(f"Rivi {line_number}: snapshot_date puuttuu.")
            if store not in STORE_ORDER:
                raise ImportValidationError(
                    f"Rivi {line_number}: store ei ole sallittu arvo ({store})."
                )
            if product_id not in PRODUCT_INDEX:
                raise ImportValidationError(
                    f"Rivi {line_number}: product_id ei ole tunnettu ({product_id})."
                )
            if not price_text:
                raise ImportValidationError(f"Rivi {line_number}: price puuttuu.")

            snapshot_date = normalize_snapshot_date(snapshot_date, line_number)
            try:
                price = parse_euro_amount(price_text)
            except ValueError as error:
                raise ImportValidationError(
                    f"Rivi {line_number}: price ei ole kelvollinen euro-maara."
                ) from error

            if price <= 0:
                raise ImportValidationError(
                    f"Rivi {line_number}: price pitaa olla suurempi kuin nolla."
                )

            row_key = (snapshot_date, store, product_id)
            if row_key in seen:
                raise ImportValidationError(
                    f"Rivi {line_number}: sama snapshot_date + store + product_id esiintyy kahdesti."
                )

            seen.add(row_key)
            snapshot_dates.add(snapshot_date)
            rows.append(build_snapshot_row(snapshot_date, store, product_id, price))

    if not rows:
        raise ImportValidationError("CSV on tyhja.")

    if len(snapshot_dates) != 1:
        raise ImportValidationError("Yhdessa CSV:ssa saa olla vain yksi snapshot_date.")

    snapshot_date = next(iter(snapshot_dates))
    expected_keys = {
        (snapshot_date, store, product["id"])
        for store in STORE_ORDER
        for product in PRODUCTS
    }
    missing_keys = sorted(expected_keys - seen)
    if missing_keys:
        preview = ", ".join(f"{store}/{product_id}" for _, store, product_id in missing_keys[:4])
        raise ImportValidationError(
            "CSV ei sisalla koko paivan hintamatriisia. "
            f"Puuttuvia riveja on {len(missing_keys)}. Esim: {preview}."
        )

    return {
        "rows": rows,
        "snapshot_date": snapshot_date,
        "row_count": len(rows),
    }


def upsert_snapshot_rows(connection, rows):
    if not rows:
        return 0

    connection.executemany(
        """
        INSERT INTO price_history (
            snapshot_date,
            store,
            product_id,
            product_label,
            category,
            unit,
            protein_g,
            price
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(snapshot_date, store, product_id)
        DO UPDATE SET
            product_label=excluded.product_label,
            category=excluded.category,
            unit=excluded.unit,
            protein_g=excluded.protein_g,
            price=excluded.price
        """,
        rows,
    )
    return len(rows)


def process_import_file(connection, csv_path):
    try:
        validated = validate_import_file(csv_path)
    except ImportValidationError as error:
        target = REJECTED_IMPORTS_DIR / csv_path.name
        csv_path.replace(target)
        return {
            "status": "rejected",
            "file": csv_path.name,
            "snapshot_date": None,
            "imported_rows": 0,
            "error": str(error),
        }

    inserted = upsert_snapshot_rows(connection, validated["rows"])
    target = PROCESSED_IMPORTS_DIR / csv_path.name
    csv_path.replace(target)
    return {
        "status": "processed",
        "file": csv_path.name,
        "snapshot_date": validated["snapshot_date"],
        "imported_rows": inserted,
        "error": None,
    }


def process_pending_imports(connection):
    imported_rows = 0
    processed_files = []
    rejected_files = []
    errors = []
    for csv_path in sorted(IMPORTS_DIR.glob("*.csv")):
        result = process_import_file(connection, csv_path)
        imported_rows += result["imported_rows"]
        if result["status"] == "processed":
            processed_files.append(result["file"])
        else:
            rejected_files.append(result["file"])
            errors.append(f"{result['file']}: {result['error']}")
    return {
        "imported_rows": imported_rows,
        "processed_files": processed_files,
        "rejected_files": rejected_files,
        "errors": errors,
    }


def load_local_price_rows(snapshot_date):
    if not LOCAL_PRICE_FILE.exists():
        return []

    rows = []
    with LOCAL_PRICE_FILE.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = DictReader(handle)
        for raw in reader:
            product_id = (raw.get("product_id") or "").strip()
            if product_id not in PRODUCT_INDEX:
                continue

            for store in STORE_ORDER:
                price = (raw.get(store) or "").strip()
                if not price:
                    continue
                rows.append(build_snapshot_row(snapshot_date, store, product_id, price))

    return rows


def apply_local_price_file(connection, snapshot_date=None):
    target_date = snapshot_date or date.today().isoformat()
    rows = load_local_price_rows(target_date)
    upserted_rows = upsert_snapshot_rows(connection, rows)
    return {
        "upserted_rows": upserted_rows,
        "source_file": str(LOCAL_PRICE_FILE) if rows else None,
    }


def import_uploaded_csv(file_storage):
    if not file_storage or not file_storage.filename:
        return {
            "imported_rows": 0,
            "processed_files": [],
            "rejected_files": [],
            "errors": ["CSV-tiedosto puuttuu."],
        }

    target = IMPORTS_DIR / Path(file_storage.filename).name
    file_storage.save(target)

    with get_connection() as connection:
        return process_pending_imports(connection)


def save_manual_prices(form_data):
    snapshot_date = (form_data.get("snapshot_date") or date.today().isoformat()).strip()
    rows = []
    for store_index, store in enumerate(STORE_ORDER):
        for product in PRODUCTS:
            key = f"price__{store_index}__{product['id']}"
            raw_value = (form_data.get(key) or "").strip()
            if not raw_value:
                continue
            rows.append(build_snapshot_row(snapshot_date, store, product["id"], raw_value))

    with get_connection() as connection:
        inserted = upsert_snapshot_rows(connection, rows)

    return {"snapshot_date": snapshot_date, "upserted_rows": inserted}


def get_admin_matrix():
    with get_connection() as connection:
        latest_date, latest_rows = fetch_latest_rows(connection)

    prices = {(row["store"], row["product_id"]): row["price"] for row in latest_rows}
    return {
        "latest_date": latest_date,
        "suggested_date": date.today().isoformat(),
        "stores": STORE_ORDER,
        "products": PRODUCTS,
        "prices": prices,
        "imports_dir": str(IMPORTS_DIR),
        "rejected_dir": str(REJECTED_IMPORTS_DIR),
        "example_file": str(BASE_DIR / "data" / "example_prices.csv"),
        "expected_rows": len(STORE_ORDER) * len(PRODUCTS),
    }


def refresh_daily_snapshots():
    init_db()
    with get_connection() as connection:
        inserted_rows = ensure_daily_snapshots(connection) or 0
        import_result = process_pending_imports(connection)
        local_file_result = apply_local_price_file(connection)
        latest_date = connection.execute(
            "SELECT MAX(snapshot_date) AS latest_date FROM price_history"
        ).fetchone()["latest_date"]

    return {
        "inserted_rows": inserted_rows,
        "inserted_days": inserted_rows // (len(STORE_ORDER) * len(PRODUCTS)),
        "latest_date": latest_date,
        "imported_rows": import_result["imported_rows"],
        "processed_files": import_result["processed_files"],
        "rejected_files": import_result["rejected_files"],
        "errors": import_result["errors"],
        "local_upserted_rows": local_file_result["upserted_rows"],
        "local_source_file": local_file_result["source_file"],
    }


def get_basket():
    basket = {}
    for product in PRODUCTS:
        raw_value = request.args.get(product["id"], str(product["default_qty"]))
        try:
            quantity = int(raw_value)
        except ValueError:
            quantity = product["default_qty"]

        basket[product["id"]] = max(0, min(quantity, 12))
    if not any(basket.values()):
        return DEFAULT_BASKET.copy()
    return basket


def fetch_latest_rows(connection):
    latest_date = connection.execute(
        "SELECT MAX(snapshot_date) AS latest_date FROM price_history"
    ).fetchone()["latest_date"]
    rows = fetch_snapshot_rows(connection, latest_date)
    return latest_date, rows


def fetch_snapshot_rows(connection, snapshot_date):
    rows = connection.execute(
        """
        SELECT snapshot_date, store, product_id, product_label, category, unit, protein_g, price
        FROM price_history
        WHERE snapshot_date = ?
        ORDER BY product_id, price
        """,
        (snapshot_date,),
    ).fetchall()
    return [dict(row) for row in rows]


def build_price_csv(snapshot_date, rows):
    prices = {(row["store"], row["product_id"]): row["price"] for row in rows}
    buffer = StringIO()
    csv_writer = writer(buffer)
    csv_writer.writerow(["snapshot_date", "store", "product_id", "price"])

    for store in STORE_ORDER:
        for product in PRODUCTS:
            price = prices.get((store, product["id"]))
            if price is None:
                continue
            csv_writer.writerow([snapshot_date, store, product["id"], f"{price:.2f}"])

    return "\ufeff" + buffer.getvalue()


def build_csv_response(filename, snapshot_date, rows):
    return Response(
        build_price_csv(snapshot_date, rows),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def fetch_history_rows(connection, days=14):
    start_date = (date.today() - timedelta(days=days - 1)).isoformat()
    rows = connection.execute(
        """
        SELECT snapshot_date, store, product_id, product_label, category, unit, protein_g, price
        FROM price_history
        WHERE snapshot_date >= ?
        ORDER BY snapshot_date, store, product_id
        """,
        (start_date,),
    ).fetchall()
    return [dict(row) for row in rows]


def enrich_latest_rows(rows, basket):
    enriched = []
    for row in rows:
        quantity = basket.get(row["product_id"], 0)
        protein = row["protein_g"]
        protein_value = round(row["price"] / protein * 100, 2) if protein else None
        enriched.append(
            {
                "store": row["store"],
                "product_id": row["product_id"],
                "name": row["product_label"],
                "category": row["category"],
                "unit": row["unit"],
                "protein_g": protein,
                "price": row["price"],
                "protein_value": protein_value,
                "quantity": quantity,
                "line_total": round(quantity * row["price"], 2),
            }
        )
    return enriched


def build_product_comparison(rows):
    comparisons = []
    active_products = [product for product in PRODUCTS if any(
        row["product_id"] == product["id"] and row["quantity"] > 0 for row in rows
    )]

    for product in active_products:
        product_rows = sorted(
            [row for row in rows if row["product_id"] == product["id"]],
            key=lambda row: row["price"],
        )
        winner = product_rows[0]
        gap = None
        if len(product_rows) > 1:
            gap = round(product_rows[1]["price"] - winner["price"], 2)

        comparisons.append(
            {
                "product_id": product["id"],
                "label": product["label"],
                "category": product["category"],
                "quantity": winner["quantity"],
                "winner": winner,
                "runner_up_gap": gap,
                "rows": product_rows,
            }
        )

    return comparisons


def build_store_summary(rows):
    summaries = []
    for store in STORE_ORDER:
        store_rows = [row for row in rows if row["store"] == store and row["quantity"] > 0]
        if not store_rows:
            continue

        summaries.append(
            {
                "name": store,
                "basket_total": round(sum(row["line_total"] for row in store_rows), 2),
                "average_price": round(
                    sum(row["price"] for row in store_rows) / len(store_rows), 2
                ),
                "average_protein_value": round(
                    sum(row["protein_value"] for row in store_rows if row["protein_value"] is not None)
                    / len([row for row in store_rows if row["protein_value"] is not None]),
                    2,
                ),
                "best_line": min(store_rows, key=lambda row: row["line_total"]),
                "rows": store_rows,
            }
        )

    summaries.sort(key=lambda summary: summary["basket_total"])
    for index, summary in enumerate(summaries):
        summary["rank"] = index + 1
        summary["gap_to_winner"] = round(
            summary["basket_total"] - summaries[0]["basket_total"], 2
        )
    return summaries


def build_matrix(comparisons):
    matrix = []
    for comparison in comparisons:
        by_store = {row["store"]: row for row in comparison["rows"]}
        matrix.append(
            {
                "label": comparison["label"],
                "quantity": comparison["quantity"],
                "cells": [
                    {
                        "store": store,
                        "row": by_store.get(store),
                        "is_winner": bool(
                            by_store.get(store)
                            and by_store[store]["store"] == comparison["winner"]["store"]
                        ),
                    }
                    for store in STORE_ORDER
                ],
            }
        )
    return matrix


def build_history(history_rows, basket):
    totals = {}
    for row in history_rows:
        quantity = basket.get(row["product_id"], 0)
        if not quantity:
            continue

        key = (row["snapshot_date"], row["store"])
        totals[key] = totals.get(key, 0.0) + row["price"] * quantity

    dates = sorted({row["snapshot_date"] for row in history_rows})
    series = []
    cheapest_counts = {store: 0 for store in STORE_ORDER}
    weekday_bests = {}

    for snapshot_date in dates:
        point = {"date": snapshot_date}
        day_totals = {}
        for store in STORE_ORDER:
            total = round(totals.get((snapshot_date, store), 0.0), 2)
            point[store] = total
            if total:
                day_totals[store] = total

        if day_totals:
            winner = min(day_totals, key=day_totals.get)
            cheapest_counts[winner] += 1
            weekday_index = date.fromisoformat(snapshot_date).weekday()
            weekday_bests.setdefault(weekday_index, []).append(day_totals[winner])

        series.append(point)

    values = [
        point[store]
        for point in series
        for store in STORE_ORDER
        if point.get(store)
    ]
    min_value = min(values) if values else 0
    max_value = max(values) if values else 0
    width = 720
    height = 220
    chart_lines = []

    for store in STORE_ORDER:
        points = []
        for index, point in enumerate(series):
            if not point.get(store):
                continue

            x = 24 if len(series) == 1 else round(index * (width - 48) / (len(series) - 1) + 24, 2)
            if max_value == min_value:
                y = height / 2
            else:
                y = round(
                    height - 24 - ((point[store] - min_value) / (max_value - min_value)) * (height - 48),
                    2,
                )
            points.append({"x": x, "y": y, "value": point[store], "date": point["date"]})

        chart_lines.append(
            {
                "name": store,
                "color": STORE_COLORS[store],
                "points": " ".join(f"{point['x']},{point['y']}" for point in points),
                "last_point": points[-1] if points else None,
            }
        )

    cheapest_rank = sorted(
        [{"store": store, "count": count} for store, count in cheapest_counts.items()],
        key=lambda item: item["count"],
        reverse=True,
    )

    best_weekday = None
    if weekday_bests:
        weekday_scores = [
            {
                "weekday": WEEKDAY_LABELS[index],
                "average_best_total": round(sum(values) / len(values), 2),
            }
            for index, values in weekday_bests.items()
        ]
        best_weekday = min(weekday_scores, key=lambda item: item["average_best_total"])

    return {
        "series": series,
        "chart": {"width": width, "height": height, "lines": chart_lines},
        "cheapest_rank": cheapest_rank,
        "best_weekday": best_weekday,
    }


def build_overview(store_summary, comparisons, history):
    if not store_summary:
        return {"winner_store": None, "winner_margin": None, "best_offer": None}

    winner_margin = None
    if len(store_summary) > 1:
        winner_margin = round(
            store_summary[1]["basket_total"] - store_summary[0]["basket_total"], 2
        )

    all_rows = [row for summary in store_summary for row in summary["rows"]]
    best_history_store = history["cheapest_rank"][0] if history["cheapest_rank"] else None

    return {
        "winner_store": store_summary[0],
        "winner_margin": winner_margin,
        "best_offer": min(all_rows, key=lambda row: row["price"]) if all_rows else None,
        "active_products": len(comparisons),
        "history_leader": best_history_store,
    }


def build_hidden_ideas(comparisons, store_summary, history):
    ideas = []

    if store_summary:
        winner_total = store_summary[0]["basket_total"]
        mixed_total = round(
            sum(comparison["winner"]["price"] * comparison["quantity"] for comparison in comparisons),
            2,
        )
        ideas.append(
            {
                "tone": "mint",
                "eyebrow": "Piiloetu",
                "title": "Sekoita ostoskori eri kaupoista",
                "detail": (
                    f"Jos ottaisit joka tuotteesta halvimman kaupan, kori olisi noin {mixed_total} EUR. "
                    f"Se on {round(winner_total - mixed_total, 2)} EUR halvempi kuin nykyinen paras yksittainen kauppa."
                ),
            }
        )

    if comparisons:
        widest_gap = max(
            comparisons,
            key=lambda comparison: comparison["rows"][-1]["price"] - comparison["rows"][0]["price"],
        )
        gap_value = round(
            widest_gap["rows"][-1]["price"] - widest_gap["rows"][0]["price"], 2
        )
        ideas.append(
            {
                "tone": "orange",
                "eyebrow": "Suurin ero",
                "title": widest_gap["label"],
                "detail": (
                    f"Tassa tuotteessa on nyt {gap_value} EUR ero halvimman ja kalleimman kaupan valilla. "
                    f"Tasta syntyy suurin vaihtovaikutus kassalla."
                ),
            }
        )

    if history["cheapest_rank"]:
        leader = history["cheapest_rank"][0]
        ideas.append(
            {
                "tone": "berry",
                "eyebrow": "Toistuvuus",
                "title": f"{leader['store']} voittaa useimmiten",
                "detail": (
                    f"{leader['store']} oli halvin {leader['count']} paivana {len(history['series'])} paivasta. "
                    "Tasta voi rakentaa oikean hintavahdin, ei vain paivanäkymää."
                ),
            }
        )

    highest_impact = None
    for comparison in comparisons:
        spread = comparison["rows"][-1]["price"] - comparison["rows"][0]["price"]
        impact = spread * comparison["quantity"]
        if highest_impact is None or impact > highest_impact["impact"]:
            highest_impact = {
                "label": comparison["label"],
                "impact": round(impact, 2),
                "quantity": comparison["quantity"],
            }

    if highest_impact:
        ideas.append(
            {
                "tone": "gold",
                "eyebrow": "Seuraava idea",
                "title": "Hintahalytys juuri oikeaan paikkaan",
                "detail": (
                    f"Jos haluat jatkaa tata tuotteeksi asti, aloita halytyksista tuotteelle {highest_impact['label']}. "
                    f"Nykyisella maaralla sen vaikutus koriin on {highest_impact['impact']} EUR, "
                    "mutta vain sallittua datalahdetta kayttaen."
                ),
            }
        )

    return ideas


def build_warnings(comparisons):
    warnings = []
    for comparison in comparisons:
        winner = comparison["winner"]
        for row in comparison["rows"][1:]:
            extra = round((row["price"] - winner["price"]) * comparison["quantity"], 2)
            if extra < 0.3:
                continue
            warnings.append(
                {
                    "store": row["store"],
                    "product": comparison["label"],
                    "extra_cost": extra,
                    "winner_store": winner["store"],
                    "winner_price": winner["price"],
                    "current_price": row["price"],
                }
            )

    warnings.sort(key=lambda item: item["extra_cost"], reverse=True)
    return warnings[:4]


def build_split_plan(comparisons, store_summary):
    if not comparisons or not store_summary:
        return None

    pair_options = []
    for index, first in enumerate(STORE_ORDER):
        for second in STORE_ORDER[index + 1 :]:
            allowed = {first, second}
            assignments = []
            total = 0.0
            for comparison in comparisons:
                best_row = min(
                    [row for row in comparison["rows"] if row["store"] in allowed],
                    key=lambda row: row["price"],
                )
                line_total = round(best_row["price"] * comparison["quantity"], 2)
                total += line_total
                assignments.append(
                    {
                        "product": comparison["label"],
                        "store": best_row["store"],
                        "line_total": line_total,
                    }
                )

            pair_options.append(
                {
                    "stores": [first, second],
                    "total": round(total, 2),
                    "assignments": assignments,
                }
            )

    best_pair = min(pair_options, key=lambda item: item["total"])
    best_single = store_summary[0]["basket_total"]
    mixed_total = round(
        sum(comparison["winner"]["price"] * comparison["quantity"] for comparison in comparisons),
        2,
    )

    return {
        "best_pair": {
            **best_pair,
            "savings_vs_single": round(best_single - best_pair["total"], 2),
        },
        "mixed_total": mixed_total,
        "mixed_savings_vs_single": round(best_single - mixed_total, 2),
    }


def build_refresh_status(updated_at):
    next_refresh = date.fromisoformat(updated_at) + timedelta(days=1)
    return {
        "mode": "daily-auto",
        "last_snapshot": updated_at,
        "next_snapshot": next_refresh.isoformat(),
    }


def build_payload():
    init_db()
    basket = get_basket()
    live_statuses = get_live_store_statuses()

    with get_connection() as connection:
        apply_local_price_file(connection)
        latest_date, latest_rows = fetch_latest_rows(connection)
        history_rows = fetch_history_rows(connection, days=14)

    latest_rows = apply_live_overrides(latest_rows, live_statuses)
    enriched_rows = enrich_latest_rows(latest_rows, basket)
    comparisons = build_product_comparison(enriched_rows)
    store_summary = build_store_summary(enriched_rows)
    history = build_history(history_rows, basket)

    return {
        "updated_at": latest_date,
        "basket": basket,
        "source": {
            "mode": "local-file",
            "message": (
                "Taman paivan hinnat voi paivittaa tiedostosta data/current_prices.csv. "
                "Aiemmat paivat tulevat talletetusta hintahistoriasta."
            ),
        },
        "live_sources": live_statuses,
        "products": PRODUCTS,
        "rows": enriched_rows,
        "comparisons": comparisons,
        "matrix": build_matrix(comparisons),
        "stores": store_summary,
        "history": history,
        "overview": build_overview(store_summary, comparisons, history),
        "ideas": build_hidden_ideas(comparisons, store_summary, history),
        "warnings": build_warnings(comparisons),
        "split_plan": build_split_plan(comparisons, store_summary),
        "refresh": build_refresh_status(latest_date),
    }


def render_dashboard_sections(payload):
    return render_template(
        "_dashboard.html",
        **payload,
        store_order=STORE_ORDER,
    )


@app.route("/")
def index():
    payload = build_payload()
    return render_template(
        "index.html",
        **payload,
        dashboard_html=render_dashboard_sections(payload),
        store_order=STORE_ORDER,
        time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


@app.route("/partial/dashboard")
def partial_dashboard():
    return render_dashboard_sections(build_payload())


@app.route("/api/comparison")
@app.route("/api/products")
def api_comparison():
    return jsonify(build_payload())


@app.route("/api/history")
def api_history():
    payload = build_payload()
    return jsonify(
        {
            "updated_at": payload["updated_at"],
            "basket": payload["basket"],
            "history": payload["history"],
            "stores": payload["stores"],
        }
    )


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    return jsonify(refresh_daily_snapshots())


@app.route("/admin")
def admin():
    message = request.args.get("message")
    matrix = get_admin_matrix()
    return render_template("admin.html", message=message, **matrix)


@app.route("/admin/export/template.csv")
def admin_export_template():
    snapshot_date = (request.args.get("snapshot_date") or date.today().isoformat()).strip()
    with get_connection() as connection:
        _latest_date, latest_rows = fetch_latest_rows(connection)

    filename = f"halvin-ostoskori-template-{snapshot_date}.csv"
    return build_csv_response(filename, snapshot_date, latest_rows)


@app.route("/admin/export/latest.csv")
def admin_export_latest():
    with get_connection() as connection:
        latest_date, latest_rows = fetch_latest_rows(connection)

    filename = f"halvin-ostoskori-latest-{latest_date}.csv"
    return build_csv_response(filename, latest_date, latest_rows)


@app.route("/admin/manual-update", methods=["POST"])
def admin_manual_update():
    result = save_manual_prices(request.form)
    return redirect(
        url_for(
            "admin",
            message=(
                f"Paivitetty {result['upserted_rows']} hintarivia paivalle {result['snapshot_date']}."
            ),
        )
    )


@app.route("/admin/import-csv", methods=["POST"])
def admin_import_csv():
    result = import_uploaded_csv(request.files.get("price_csv"))
    if result["errors"]:
        message = "CSV hylatty. " + " ".join(result["errors"])
    else:
        message = (
            f"CSV tuotu. {result['imported_rows']} rivia sisaan. "
            f"Tiedostot: {', '.join(result['processed_files']) if result['processed_files'] else 'ei tiedostoja'}."
        )
    return redirect(
        url_for(
            "admin",
            message=message,
        )
    )


init_db()


if __name__ == "__main__":
    app.run(debug=False)
