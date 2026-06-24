-- Inventory & BOM management system schema

CREATE TABLE IF NOT EXISTS raw_materials (
    item_no TEXT PRIMARY KEY,
    name TEXT
);

CREATE TABLE IF NOT EXISTS monomers (
    item_no TEXT PRIMARY KEY,
    name TEXT,
    category TEXT  -- D55 / U38 / 濾藍光 / DU / UU / DB
);

CREATE TABLE IF NOT EXISTS bom_header (
    bom_id INTEGER PRIMARY KEY AUTOINCREMENT,
    monomer_no TEXT NOT NULL,
    version INTEGER NOT NULL,
    effective_from TEXT,
    effective_to TEXT,
    FOREIGN KEY (monomer_no) REFERENCES monomers(item_no)
);

CREATE TABLE IF NOT EXISTS bom_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bom_id INTEGER NOT NULL,
    raw_material_no TEXT NOT NULL,
    ratio REAL NOT NULL,
    FOREIGN KEY (bom_id) REFERENCES bom_header(bom_id),
    FOREIGN KEY (raw_material_no) REFERENCES raw_materials(item_no)
);

CREATE TABLE IF NOT EXISTS inventory_batch (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_material_no TEXT NOT NULL,
    batch_no TEXT NOT NULL,
    qty REAL NOT NULL,
    unit TEXT,
    expiry_date TEXT,
    warehouse TEXT,
    FOREIGN KEY (raw_material_no) REFERENCES raw_materials(item_no)
);

CREATE TABLE IF NOT EXISTS consumption (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_material_no TEXT NOT NULL,
    batch_no TEXT NOT NULL,
    qty_used REAL NOT NULL,
    used_date TEXT,
    source TEXT
);

CREATE TABLE IF NOT EXISTS monthly_close (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month TEXT NOT NULL,
    raw_material_no TEXT NOT NULL,
    theoretical_qty REAL,
    actual_qty REAL,
    adjusted_qty REAL DEFAULT 0,
    final_qty REAL
);
