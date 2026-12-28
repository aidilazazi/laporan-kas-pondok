from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import uuid

from openpyxl import load_workbook

ROOT = Path(__file__).parent
DB_PATH = ROOT / 'kas_pondok.db'
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/home/aidil/Downloads/Rekap_Gabungan_Kas_Asrama_Juni-Desember_2026.xlsx')

def date_value(value):
    return value.strftime('%Y-%m-%d') if isinstance(value, datetime) else None

wb = load_workbook(SOURCE, data_only=True, read_only=True)
ws = wb['Semua Transaksi']
rows = list(ws.iter_rows(min_row=2, values_only=True))
inserted = 0
skipped_zero = 0
opening_balance = 0

with sqlite3.connect(DB_PATH) as conn:
    for row_number, row in enumerate(rows, start=2):
        date, month, description, income, expense, _net, source, source_note, _running_balance = (*row, None)[:9]
        income = int(income or 0)
        expense = int(expense or 0)
        if income == 0 and expense == 0:
            if not opening_balance and description and 'saldo awal' in str(description).lower():
                opening_balance = int(row[8] or 0) if len(row) > 8 else 0
            skipped_zero += 1
            continue
        kind = 'income' if income else 'expense'
        amount = income or expense
        note = str(description or 'Transaksi historis')
        if source:
            note += f' · Sumber: {source}'
        if source_note:
            note += f' · {source_note}'
        item_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{SOURCE.resolve()}:{row_number}'))
        conn.execute('''INSERT OR IGNORE INTO transactions
          (id, type, date, amount, category, note)
          VALUES (?, ?, ?, ?, ?, ?)''',
          (item_id, kind, date_value(date), amount,
           f'{"Pemasukan" if kind == "income" else "Pengeluaran"} historis · {month}', note))
        inserted += conn.execute('SELECT changes()').fetchone()[0]
    conn.execute("INSERT INTO settings (key, value) VALUES ('opening_balance', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(opening_balance),))

print(f'Data sumber: {SOURCE}')
print(f'Transaksi baru dimasukkan: {inserted}')
print(f'Baris saldo awal/bernilai nol dilewati: {skipped_zero}')
print(f'Saldo awal disimpan: Rp{opening_balance:,}'.replace(',', '.'))
