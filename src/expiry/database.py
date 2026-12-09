

from contextlib import contextmanager
import sqlite3
from pathlib import Path

# Find the main StockWise-AI project folder
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Database location
DB_PATH = PROJECT_ROOT / "database" / "stockwise.db"


class DuplicateProductBatchError(ValueError):
    """Raised when a product batch is already registered at a store."""


@contextmanager
def get_connection():
    """Yield a SQLite connection and close it after its transaction completes."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    """Create the products table and safely add missing columns."""
    with get_connection() as connection:

        # Create the table if it does not exist
        connection.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                batch_number TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                expiry_date TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Check which columns already exist
        existing_columns = {
            column["name"]
            for column in connection.execute(
                "PRAGMA table_info(products)"
            ).fetchall()
        }

        # Add new columns without deleting existing records
        new_columns = {
            "sku": "TEXT",
            "category": "TEXT",
            "store": "TEXT"
        }

        for column_name, column_type in new_columns.items():
            if column_name not in existing_columns:
                connection.execute(
                    f"ALTER TABLE products ADD COLUMN {column_name} {column_type}"
                )

        duplicate_count = connection.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT lower(trim(sku)), lower(trim(batch_number)),
                       lower(trim(store)), COUNT(*) AS duplicates
                FROM products
                WHERE sku IS NOT NULL
                  AND batch_number IS NOT NULL
                  AND store IS NOT NULL
                GROUP BY 1, 2, 3
                HAVING COUNT(*) > 1
            )
        """).fetchone()[0]
        if duplicate_count == 0:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_products_unique_batch_store
                ON products(
                    lower(trim(sku)),
                    lower(trim(batch_number)),
                    lower(trim(store))
                )
                WHERE sku IS NOT NULL
                  AND batch_number IS NOT NULL
                  AND store IS NOT NULL
            """)


def add_product(
    product_name,
    batch_number,
    quantity,
    expiry_date,
    sku="",
    category="Other",
    store="Downtown Flagship #01"
):
    """Save a new product in the database."""
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        existing_batch = connection.execute("""
            SELECT id
            FROM products
            WHERE sku IS NOT NULL
              AND batch_number IS NOT NULL
              AND store IS NOT NULL
              AND lower(trim(sku)) = lower(trim(?))
              AND lower(trim(batch_number)) = lower(trim(?))
              AND lower(trim(store)) = lower(trim(?))
            LIMIT 1
        """, (sku, batch_number, store)).fetchone()

        if existing_batch is not None:
            raise DuplicateProductBatchError(
                "This batch is already registered for this product and store."
            )

        connection.execute("""
            INSERT INTO products (
                product_name,
                batch_number,
                quantity,
                expiry_date,
                sku,
                category,
                store
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            product_name,
            batch_number,
            quantity,
            expiry_date,
            sku,
            category,
            store
        ))


def get_products():
    """Retrieve all saved products."""
    with get_connection() as connection:
        products = connection.execute("""
            SELECT *
            FROM products
            ORDER BY id DESC
        """).fetchall()

    return [dict(product) for product in products]


def delete_product(product_id: int) -> bool:
    """Delete a product using its database ID."""
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM products WHERE id = ?",
            (product_id,)
        )
        return cursor.rowcount > 0
