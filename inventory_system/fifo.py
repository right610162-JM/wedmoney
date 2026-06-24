"""FIFO consumption engine, independent of BOM and inventory batch tables."""
from db import get_conn


def consume_fifo(raw_material_no: str, qty_needed: float, used_date: str, source: str):
    """Deduct qty_needed from inventory_batch rows (oldest expiry_date first).

    Writes deduction records to consumption table. Raises ValueError if
    insufficient stock is available. Returns list of (batch_no, qty_used).
    """
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, batch_no, qty FROM inventory_batch
        WHERE raw_material_no = ? AND qty > 0
        ORDER BY expiry_date ASC, id ASC
        """,
        (raw_material_no,),
    )
    batches = cur.fetchall()

    remaining = qty_needed
    used = []
    for batch in batches:
        if remaining <= 0:
            break
        take = min(batch["qty"], remaining)
        if take <= 0:
            continue
        new_qty = batch["qty"] - take
        cur.execute("UPDATE inventory_batch SET qty = ? WHERE id = ?", (new_qty, batch["id"]))
        cur.execute(
            """
            INSERT INTO consumption (raw_material_no, batch_no, qty_used, used_date, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (raw_material_no, batch["batch_no"], take, used_date, source),
        )
        used.append((batch["batch_no"], take))
        remaining -= take

    if remaining > 1e-9:
        conn.rollback()
        conn.close()
        raise ValueError(
            f"Insufficient stock for {raw_material_no}: short by {remaining}"
        )

    conn.commit()
    conn.close()
    return used
