"""Generate the ER diagram straight from the live PostgreSQL schema.

Usage (from the project root):
    python database/generate_erd.py
    dot -Tpng database/renewable_energy_erd.dot -o database/renewable_energy_erd.png

Needs Graphviz (`dot`) only for the PNG step.
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.connection import get_connection  # noqa: E402

OUTPUT = Path(__file__).resolve().parent / "renewable_energy_erd.dot"


def main():
    conn = get_connection()

    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT c.table_name, c.column_name, c.data_type,
                       c.is_nullable
                FROM information_schema.columns c
                JOIN information_schema.tables t
                  ON t.table_name = c.table_name
                 AND t.table_schema = c.table_schema
                WHERE c.table_schema = 'public'
                  AND t.table_type = 'BASE TABLE'
                ORDER BY c.table_name, c.ordinal_position
            """)
            columns = cur.fetchall()

            cur.execute("""
                SELECT kcu.table_name, kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'PRIMARY KEY'
            """)
            primary_keys = set(cur.fetchall())

            cur.execute("""
                SELECT kcu.table_name, kcu.column_name,
                       ccu.table_name AS ref_table
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name
                 AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage ccu
                  ON tc.constraint_name = ccu.constraint_name
                 AND tc.table_schema = ccu.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'FOREIGN KEY'
            """)
            foreign_keys = cur.fetchall()
    finally:
        conn.close()

    fk_columns = {(table, column) for table, column, _ in foreign_keys}
    tables = defaultdict(list)

    for table, column, data_type, nullable in columns:
        tag = ""
        if (table, column) in primary_keys:
            tag = "PK "
        elif (table, column) in fk_columns:
            tag = "FK "
        null_text = "" if nullable == "YES" else " NOT NULL"
        tables[table].append(
            f'<tr><td align="left">{tag}<b>{column}</b></td>'
            f'<td align="left"><font color="#555555">'
            f'{data_type}{null_text}</font></td></tr>'
        )

    lines = [
        "digraph ERD {",
        '  graph [rankdir=LR, splines=ortho, nodesep=0.6, ranksep=1.2, '
        'fontname="Helvetica"];',
        '  node [shape=plain, fontname="Helvetica", fontsize=10];',
        '  edge [arrowhead=crow, arrowtail=tee, dir=both, color="#4a6fa5"];',
    ]

    for table, rows in tables.items():
        lines.append(
            f'  {table} [label=<<table border="0" cellborder="1" '
            f'cellspacing="0" cellpadding="4">'
            f'<tr><td colspan="2" bgcolor="#4a6fa5"><font color="white">'
            f'<b>{table}</b></font></td></tr>{"".join(rows)}</table>>];'
        )

    for table, column, ref_table in sorted(set(foreign_keys)):
        lines.append(f'  {ref_table} -> {table} [xlabel="{column}", '
                     f'fontsize=8];')

    lines.append("}")
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
