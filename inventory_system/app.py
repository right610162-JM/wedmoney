from datetime import date, timedelta

from flask import Flask, jsonify, render_template, request

from db import get_conn, init_db

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


def _get_or_create_monomer(cur, monomer_no):
    cur.execute("SELECT 1 FROM monomers WHERE item_no = ?", (monomer_no,))
    if not cur.fetchone():
        cur.execute("INSERT INTO monomers (item_no, name) VALUES (?, ?)", (monomer_no, monomer_no))


def _get_or_create_raw_material(cur, raw_material_no):
    cur.execute("SELECT 1 FROM raw_materials WHERE item_no = ?", (raw_material_no,))
    if not cur.fetchone():
        cur.execute(
            "INSERT INTO raw_materials (item_no, name) VALUES (?, ?)",
            (raw_material_no, raw_material_no),
        )


def _next_version(cur, monomer_no):
    cur.execute(
        "SELECT MAX(version) AS v FROM bom_header WHERE monomer_no = ?", (monomer_no,)
    )
    row = cur.fetchone()
    return (row["v"] or 0) + 1


@app.route("/api/import_bom", methods=["POST"])
def import_bom():
    rows = request.get_json(force=True)
    if not isinstance(rows, list):
        return jsonify({"error": "expected a list of rows"}), 400

    conn = get_conn()
    cur = conn.cursor()
    today = date.today().isoformat()

    grouped = {}
    for row in rows:
        monomer_no = str(row.get("monomer_no", "")).strip()
        raw_material_no = str(row.get("raw_material_no", "")).strip()
        ratio = row.get("ratio")
        if not monomer_no or not raw_material_no or ratio in (None, ""):
            continue
        grouped.setdefault(monomer_no, []).append((raw_material_no, float(ratio)))

    created_boms = []
    for monomer_no, lines in grouped.items():
        _get_or_create_monomer(cur, monomer_no)

        # close out previous active version
        cur.execute(
            "UPDATE bom_header SET effective_to = ? WHERE monomer_no = ? AND effective_to IS NULL",
            (today, monomer_no),
        )

        version = _next_version(cur, monomer_no)
        cur.execute(
            """
            INSERT INTO bom_header (monomer_no, version, effective_from, effective_to)
            VALUES (?, ?, ?, NULL)
            """,
            (monomer_no, version, today),
        )
        bom_id = cur.lastrowid

        for raw_material_no, ratio in lines:
            _get_or_create_raw_material(cur, raw_material_no)
            cur.execute(
                "INSERT INTO bom_lines (bom_id, raw_material_no, ratio) VALUES (?, ?, ?)",
                (bom_id, raw_material_no, ratio),
            )
        created_boms.append({"monomer_no": monomer_no, "bom_id": bom_id, "version": version})

    conn.commit()
    conn.close()
    return jsonify({"created": created_boms})


@app.route("/api/get_bom", methods=["GET"])
def get_bom():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT
            bh.monomer_no,
            m.name AS monomer_name,
            bh.bom_id,
            bh.version,
            bh.effective_from,
            bh.effective_to,
            bl.raw_material_no,
            rm.name AS raw_material_name,
            bl.ratio
        FROM bom_header bh
        JOIN bom_lines bl ON bl.bom_id = bh.bom_id
        LEFT JOIN monomers m ON m.item_no = bh.monomer_no
        LEFT JOIN raw_materials rm ON rm.item_no = bl.raw_material_no
        WHERE bh.effective_to IS NULL
        ORDER BY bh.monomer_no, bl.raw_material_no
        """
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    grouped = {}
    for r in rows:
        key = r["monomer_no"]
        if key not in grouped:
            grouped[key] = {
                "monomer_no": r["monomer_no"],
                "monomer_name": r["monomer_name"],
                "bom_id": r["bom_id"],
                "version": r["version"],
                "effective_from": r["effective_from"],
                "lines": [],
            }
        grouped[key]["lines"].append(
            {
                "raw_material_no": r["raw_material_no"],
                "raw_material_name": r["raw_material_name"],
                "ratio": r["ratio"],
            }
        )
    return jsonify(list(grouped.values()))


@app.route("/api/delete_bom", methods=["POST"])
def delete_bom():
    data = request.get_json(force=True)
    monomer_no = data.get("monomer_no")
    raw_material_no = data.get("raw_material_no")
    if not monomer_no or not raw_material_no:
        return jsonify({"error": "monomer_no and raw_material_no are required"}), 400

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        DELETE FROM bom_lines
        WHERE raw_material_no = ?
          AND bom_id IN (
              SELECT bom_id FROM bom_header
              WHERE monomer_no = ? AND effective_to IS NULL
          )
        """,
        (raw_material_no, monomer_no),
    )
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return jsonify({"deleted": deleted})


@app.route("/api/inventory_batches", methods=["GET"])
def inventory_batches():
    warning_days = int(request.args.get("expiry_warning_days", 90))
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT ib.*, rm.name AS raw_material_name
        FROM inventory_batch ib
        LEFT JOIN raw_materials rm ON rm.item_no = ib.raw_material_no
        ORDER BY ib.raw_material_no, ib.expiry_date ASC
        """
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    cutoff = (date.today() + timedelta(days=warning_days)).isoformat()
    for r in rows:
        r["expiry_warning"] = bool(r["expiry_date"] and r["expiry_date"] <= cutoff)
    return jsonify(rows)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
