
import sqlite3
from pathlib import Path
from contextlib import contextmanager

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "database" / "stockwise.db"


@contextmanager
def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")

    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_inventory_db():
    with get_connection() as connection:

        # Store-wise inventory
        connection.execute("""
            CREATE TABLE IF NOT EXISTS store_inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                store_id TEXT NOT NULL,
                store_name TEXT NOT NULL,
                product_id TEXT NOT NULL,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                safety_stock INTEGER NOT NULL DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(store_id, product_id),
                CHECK(quantity >= 0),
                CHECK(safety_stock >= 0)
            )
        """)

        # Transfer records
        connection.execute("""
            CREATE TABLE IF NOT EXISTS stock_transfers (
                id TEXT PRIMARY KEY,
                product_id TEXT NOT NULL,
                product_name TEXT NOT NULL,
                donor_store_id TEXT NOT NULL,
                donor_store TEXT NOT NULL,
                receiver_store_id TEXT NOT NULL,
                receiver_store TEXT NOT NULL,
                donor_surplus INTEGER NOT NULL,
                receiver_shortage INTEGER NOT NULL,
                recommended_qty INTEGER NOT NULL,
                distance_km REAL NOT NULL DEFAULT 0,
                urgency TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Recommended',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                dispatched_at TIMESTAMP,
                CHECK(recommended_qty > 0),
                CHECK(donor_store_id != receiver_store_id)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_inventory_store_product
            ON store_inventory(store_id, product_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_transfers_status
            ON stock_transfers(status)
        """)

        duplicate_recommendations = connection.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT product_id, donor_store_id, receiver_store_id,
                       recommended_qty, COUNT(*) AS duplicates
                FROM stock_transfers
                WHERE status = 'Recommended'
                GROUP BY 1, 2, 3, 4
                HAVING COUNT(*) > 1
            )
        """).fetchone()[0]
        if duplicate_recommendations == 0:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_transfers_unique_recommended
                ON stock_transfers(
                    product_id,
                    donor_store_id,
                    receiver_store_id,
                    recommended_qty
                )
                WHERE status = 'Recommended'
            """)


# Initialize inventory tables without changing expiry tables
init_inventory_db()

def seed_initial_inventory():
    """Insert demo inventory for 4 stores and 5 products.
    Existing inventory records are never overwritten.
    """

    inventory_data = [
        # Downtown Flagship - ST-01
        ("ST-01", "Downtown Flagship #01", "PRD-101", "Organic Hass Avocados (4-Pack)", "Fresh Produce", 300, 155),
        ("ST-01", "Downtown Flagship #01", "PRD-102", "Farmstead Whole Milk 1L", "Dairy & Chilled", 260, 200),
        ("ST-01", "Downtown Flagship #01", "PRD-103", "Sourdough Artisanal Loaf", "In-Store Bakery", 150, 85),
        ("ST-01", "Downtown Flagship #01", "PRD-104", "Fresh Atlantic Salmon Fillet", "Seafood Counter", 65, 60),
        ("ST-01", "Downtown Flagship #01", "PRD-105", "Cold-Pressed Extra Virgin Olive Oil", "Pantry & Gourmet", 240, 180),

        # Westside Market - ST-02
        ("ST-02", "Westside Market #02", "PRD-101", "Organic Hass Avocados (4-Pack)", "Fresh Produce", 100, 192),
        ("ST-02", "Westside Market #02", "PRD-102", "Farmstead Whole Milk 1L", "Dairy & Chilled", 180, 220),
        ("ST-02", "Westside Market #02", "PRD-103", "Sourdough Artisanal Loaf", "In-Store Bakery", 100, 90),
        ("ST-02", "Westside Market #02", "PRD-104", "Fresh Atlantic Salmon Fillet", "Seafood Counter", 20, 50),
        ("ST-02", "Westside Market #02", "PRD-105", "Cold-Pressed Extra Virgin Olive Oil", "Pantry & Gourmet", 130, 190),

        # Harborview Plaza - ST-03
        ("ST-03", "Harborview Plaza #03", "PRD-101", "Organic Hass Avocados (4-Pack)", "Fresh Produce", 250, 180),
        ("ST-03", "Harborview Plaza #03", "PRD-102", "Farmstead Whole Milk 1L", "Dairy & Chilled", 400, 220),
        ("ST-03", "Harborview Plaza #03", "PRD-103", "Sourdough Artisanal Loaf", "In-Store Bakery", 120, 100),
        ("ST-03", "Harborview Plaza #03", "PRD-104", "Fresh Atlantic Salmon Fillet", "Seafood Counter", 100, 58),
        ("ST-03", "Harborview Plaza #03", "PRD-105", "Cold-Pressed Extra Virgin Olive Oil", "Pantry & Gourmet", 210, 180),

        # Northgate Store - ST-04
        ("ST-04", "Northgate Store #04", "PRD-101", "Organic Hass Avocados (4-Pack)", "Fresh Produce", 180, 150),
        ("ST-04", "Northgate Store #04", "PRD-102", "Farmstead Whole Milk 1L", "Dairy & Chilled", 150, 280),
        ("ST-04", "Northgate Store #04", "PRD-103", "Sourdough Artisanal Loaf", "In-Store Bakery", 40, 88),
        ("ST-04", "Northgate Store #04", "PRD-104", "Fresh Atlantic Salmon Fillet", "Seafood Counter", 45, 60),
        ("ST-04", "Northgate Store #04", "PRD-105", "Cold-Pressed Extra Virgin Olive Oil", "Pantry & Gourmet", 150, 170),
    ]

    with get_connection() as connection:
        connection.executemany("""
            INSERT OR IGNORE INTO store_inventory (
                store_id, store_name, product_id, product_name,
                category, quantity, safety_stock
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, inventory_data)


seed_initial_inventory()
