import sqlite3
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

DB_PATH = 'inventory.db'

raw_materials_data = [
    ('BOR-0002-01', 'HEMA'),
    ('BOR-0008-02', 'Glycerol'),
    ('BOR-0003-01', 'MAA'),
    ('BOR-0007-01', 'EGDMA'),
    ('BOR-0083-00', 'TMPTA'),
    ('BOR-0061-01', 'Kollidon 90F'),
    ('BOR-0054-01', 'BP1'),
    ('BOR-0055-02', 'BP2'),
    ('BOR-0080-00', 'UV090'),
    ('BOR-0129-01', '1173'),
    ('BOR-0131-01', '819'),
    ('BOR-0057-03', 'Reactive Dye-246'),
    ('BOR-0125-02', 'Reactive blue 247'),
    ('BOR-0015-00', 'GMMA'),
    ('BOR-0155-00', 'TMPTMA'),
    ('BOR-0152-00', 'YELLOW 15'),
]

monomers_data = [
    ('BOG-DU01-00', 'DU'),
    ('BOG-DU02-00', 'D55'),
    ('BOG-DU03-00', 'D58'),
    ('BOG-DU04-00', 'D58-A'),
    ('BOG-DU05-00', 'D55-B'),
    ('BOG-DU06-00', 'D55-C(Day)'),
    ('BOG-DU07-00', 'D55-C(Month)'),
    ('BOG-DU08-00', 'D55-H'),
    ('BOG-DU09-00', 'D55-I'),
    ('BOG-DU10-00', 'D55-J'),
    ('BOG-DU11-00', 'D55-L'),
    ('BOG-DU12-00', 'D55-Q'),
    ('BOG-DU13-00', 'D55-V'),
    ('BOG-UU03-00', 'U38'),
    ('BOG-UU04-00', 'U38F'),
    ('BOG-UU05-00', 'U38-M 泰國'),
    ('BOG-UU06-00', 'U38M'),
    ('BOG-UU07-00', 'U38-P'),
    ('BOG-UU08-00', 'U38-G 泰國迪士尼'),
    ('BOG-UU09-00', 'U38-R 貝登堡'),
    ('BOG-DB03-00', '濾藍光-日拋'),
    ('BOG-UB01-00', '濾藍光-月拋'),
]


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute('''
        CREATE TABLE IF NOT EXISTS raw_materials (
            item_no TEXT PRIMARY KEY,
            name TEXT
        )
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS monomers (
            item_no TEXT PRIMARY KEY,
            name TEXT
        )
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS bom_header (
            bom_id INTEGER PRIMARY KEY AUTOINCREMENT,
            monomer_no TEXT,
            version INTEGER,
            effective_from TEXT,
            effective_to TEXT
        )
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS bom_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bom_id INTEGER,
            raw_material_no TEXT,
            ratio REAL
        )
    ''')

    cur.execute('SELECT COUNT(*) FROM raw_materials')
    if cur.fetchone()[0] == 0:
        cur.executemany(
            'INSERT INTO raw_materials (item_no, name) VALUES (?, ?)',
            raw_materials_data
        )

    cur.execute('SELECT COUNT(*) FROM monomers')
    if cur.fetchone()[0] == 0:
        cur.executemany(
            'INSERT INTO monomers (item_no, name) VALUES (?, ?)',
            monomers_data
        )

    conn.commit()
    conn.close()


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/api/get_bom')
def get_bom():
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        SELECT
            h.bom_id AS bom_id,
            h.monomer_no AS monomer_no,
            m.name AS monomer_name,
            h.version AS version,
            h.effective_from AS effective_from,
            h.effective_to AS effective_to,
            l.raw_material_no AS raw_material_no,
            r.name AS raw_material_name,
            l.ratio AS ratio
        FROM bom_header h
        JOIN bom_lines l ON l.bom_id = h.bom_id
        LEFT JOIN monomers m ON m.item_no = h.monomer_no
        LEFT JOIN raw_materials r ON r.item_no = l.raw_material_no
        ORDER BY h.monomer_no, h.bom_id, l.id
    ''')
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return jsonify(rows)


@app.route('/api/import_bom', methods=['POST'])
def import_bom():
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'message': 'No data received'}), 400

    conn = get_db()
    cur = conn.cursor()

    bom_id_by_monomer = {}

    for row in data:
        monomer_no = (row.get('monomer_no') or '').strip()
        raw_material_no = (row.get('raw_material_no') or '').strip()
        ratio_raw = row.get('ratio')

        if not monomer_no or not raw_material_no:
            continue

        try:
            ratio = float(ratio_raw)
        except (TypeError, ValueError):
            continue

        if monomer_no not in bom_id_by_monomer:
            cur.execute('''
                INSERT INTO bom_header (monomer_no, version, effective_from, effective_to)
                VALUES (?, 1, date('now'), NULL)
            ''', (monomer_no,))
            bom_id_by_monomer[monomer_no] = cur.lastrowid

        bom_id = bom_id_by_monomer[monomer_no]
        cur.execute('''
            INSERT INTO bom_lines (bom_id, raw_material_no, ratio)
            VALUES (?, ?, ?)
        ''', (bom_id, raw_material_no, ratio))

    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})


@app.route('/api/delete_bom', methods=['POST'])
def delete_bom():
    data = request.get_json()
    bom_id = data.get('bom_id')
    raw_material_no = data.get('raw_material_no')

    if bom_id is None or not raw_material_no:
        return jsonify({'status': 'error', 'message': 'bom_id and raw_material_no are required'}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        DELETE FROM bom_lines
        WHERE bom_id = ? AND raw_material_no = ?
    ''', (bom_id, raw_material_no))
    conn.commit()
    conn.close()
    return jsonify({'status': 'ok'})


@app.route('/api/test_bom')
def test_bom():
    conn = get_db()
    cur = conn.cursor()

    cur.execute('SELECT * FROM raw_materials')
    raw_materials = [dict(row) for row in cur.fetchall()]

    cur.execute('SELECT * FROM monomers')
    monomers = [dict(row) for row in cur.fetchall()]

    cur.execute('SELECT * FROM bom_header')
    bom_header = [dict(row) for row in cur.fetchall()]

    cur.execute('SELECT * FROM bom_lines')
    bom_lines = [dict(row) for row in cur.fetchall()]

    conn.close()
    return jsonify({
        'raw_materials': raw_materials,
        'monomers': monomers,
        'bom_header': bom_header,
        'bom_lines': bom_lines,
    })


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
