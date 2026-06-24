"""Monthly closing calculation.

theoretical_qty = prev_actual_qty + issued_qty - used_qty (FIFO, this month)
final_qty = min(theoretical_qty, actual_qty) + adjusted_qty
"""
from db import get_conn


def close_month(month: str, raw_material_no: str, prev_actual_qty: float,
                 issued_qty: float, used_qty: float, actual_qty: float,
                 adjusted_qty: float = 0.0):
    theoretical_qty = prev_actual_qty + issued_qty - used_qty
    final_qty = min(theoretical_qty, actual_qty) + adjusted_qty

    conn = get_conn()
    conn.execute(
        """
        INSERT INTO monthly_close
            (month, raw_material_no, theoretical_qty, actual_qty, adjusted_qty, final_qty)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (month, raw_material_no, theoretical_qty, actual_qty, adjusted_qty, final_qty),
    )
    conn.commit()
    conn.close()
    return {
        "theoretical_qty": theoretical_qty,
        "final_qty": final_qty,
    }
