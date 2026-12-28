from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import json
import sqlite3
import uuid
import os
from datetime import datetime, timezone

ROOT = Path(__file__).parent
DB_PATH = ROOT / 'kas_pondok.db'

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn

def init_db():
    with db() as conn:
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS transactions (
          id TEXT PRIMARY KEY, type TEXT NOT NULL CHECK(type IN ('income','expense')),
          date TEXT, amount INTEGER NOT NULL CHECK(amount > 0),
          category TEXT NOT NULL, note TEXT NOT NULL, account TEXT NOT NULL DEFAULT 'pondok'
        );
        CREATE TABLE IF NOT EXISTS loans (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('lent','borrowed')),
          date TEXT, amount INTEGER NOT NULL CHECK(amount > 0),
          remaining INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open',
          name TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', account TEXT NOT NULL DEFAULT 'pondok'
        );
        CREATE TABLE IF NOT EXISTS settings (
          key TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        ''')
        transaction_date_required = conn.execute('PRAGMA table_info(transactions)').fetchall()[2][3]
        loan_date_required = conn.execute('PRAGMA table_info(loans)').fetchall()[2][3]
        if transaction_date_required or loan_date_required:
            conn.executescript('''
            CREATE TABLE transactions_new (
              id TEXT PRIMARY KEY, type TEXT NOT NULL CHECK(type IN ('income','expense')),
              date TEXT, amount INTEGER NOT NULL CHECK(amount > 0),
              category TEXT NOT NULL, note TEXT NOT NULL
            );
            INSERT INTO transactions_new SELECT id,type,date,amount,category,note FROM transactions;
            DROP TABLE transactions;
            ALTER TABLE transactions_new RENAME TO transactions;
            CREATE TABLE loans_new (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('lent','borrowed')),
              date TEXT, amount INTEGER NOT NULL CHECK(amount > 0),
              remaining INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open',
              name TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO loans_new SELECT id,kind,date,amount,remaining,status,name,note FROM loans;
            DROP TABLE loans;
            ALTER TABLE loans_new RENAME TO loans;
            ''')
        for table in ('transactions', 'loans'):
            columns = {row[1] for row in conn.execute(f'PRAGMA table_info({table})').fetchall()}
            if 'account' not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN account TEXT NOT NULL DEFAULT 'pondok'")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('opening_balance', '0')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) SELECT 'opening_balance_pondok', value FROM settings WHERE key='opening_balance'")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('opening_balance_pribadi', '0')")

def rows(conn, table, account):
    return [dict(row) for row in conn.execute(f'SELECT * FROM {table} WHERE account=? ORDER BY date DESC, rowid DESC', (account,))]

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get('Content-Length', 0))
        return json.loads(self.rfile.read(length) or '{}')

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/api/backup':
            with db() as conn:
                settings = {row['key']: row['value'] for row in conn.execute('SELECT key, value FROM settings')}
                self.send_json({'format': 'kas-pondok-backup', 'version': 1, 'created_at': datetime.now(timezone.utc).isoformat(), 'transactions': rows(conn, 'transactions', 'pondok') + rows(conn, 'transactions', 'pribadi'), 'loans': rows(conn, 'loans', 'pondok') + rows(conn, 'loans', 'pribadi'), 'settings': settings})
            return
        if path == '/api/data':
            account = parse_qs(urlparse(self.path).query).get('account', ['pondok'])[0]
            if account not in ('pondok', 'pribadi'):
                self.send_json({'error': 'Akun tidak valid'}, 400); return
            with db() as conn:
                setting = conn.execute("SELECT value FROM settings WHERE key=?", (f'opening_balance_{account}',)).fetchone()
                self.send_json({'transactions': rows(conn, 'transactions', account), 'loans': rows(conn, 'loans', account), 'opening_balance': int(setting['value']) if setting else 0, 'account': account})
            return
        file_path = ROOT / ('index.html' if path == '/' else path.lstrip('/'))
        if file_path.is_file() and ROOT in file_path.parents:
            content_types = {'.html':'text/html; charset=utf-8', '.css':'text/css; charset=utf-8', '.js':'application/javascript; charset=utf-8'}
            body = file_path.read_bytes()
            self.send_response(200); self.send_header('Content-Type', content_types.get(file_path.suffix, 'application/octet-stream')); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        payload = self.read_json()
        if path == '/api/restore':
            if payload.get('format') != 'kas-pondok-backup' or payload.get('version') != 1:
                self.send_json({'error': 'Format backup tidak dikenali'}, 400)
                return
            transactions = payload.get('transactions', [])
            loans = payload.get('loans', [])
            if not isinstance(transactions, list) or not isinstance(loans, list):
                self.send_json({'error': 'Isi backup tidak valid'}, 400)
                return
            with db() as conn:
                conn.execute('DELETE FROM transactions')
                conn.execute('DELETE FROM loans')
                for item in loans:
                    conn.execute('''INSERT INTO loans (id,kind,date,amount,remaining,status,name,note,account)
                        VALUES (?,?,?,?,?,?,?,?,?)''', (item['id'], item['kind'], item.get('date'), int(item['amount']), int(item['remaining']), item['status'], item['name'], item.get('note', ''), item.get('account', 'pondok')))
                for item in transactions:
                    conn.execute('''INSERT INTO transactions (id,type,date,amount,category,note,account)
                        VALUES (?,?,?,?,?,?,?)''', (item['id'], item['type'], item.get('date'), int(item['amount']), item['category'], item['note'], item.get('account', 'pondok')))
                for key in ('opening_balance_pondok', 'opening_balance_pribadi'):
                    if key in payload.get('settings', {}):
                        conn.execute('INSERT INTO settings (key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(payload['settings'][key])))
            self.send_json({'ok': True, 'transactions': len(transactions), 'loans': len(loans)})
            return
        with db() as conn:
            if path == '/api/transactions':
                item = {'id': str(uuid.uuid4()), 'type': payload['type'], 'date': payload['date'], 'amount': int(payload['amount']), 'category': payload['category'], 'note': payload['note'], 'account': payload.get('account', 'pondok')}
                conn.execute('INSERT INTO transactions (id,type,date,amount,category,note,account) VALUES (:id,:type,:date,:amount,:category,:note,:account)', item)
                self.send_json(item, 201); return
            if path == '/api/loans':
                loan = {'id': str(uuid.uuid4()), 'kind': payload['kind'], 'date': payload['date'], 'amount': int(payload['amount']), 'remaining': int(payload['amount']), 'status': 'open', 'name': payload['name'], 'note': payload.get('note', ''), 'account': payload.get('account', 'pondok')}
                conn.execute('INSERT INTO loans (id,kind,date,amount,remaining,status,name,note,account) VALUES (:id,:kind,:date,:amount,:remaining,:status,:name,:note,:account)', loan)
                tx = {'id': str(uuid.uuid4()), 'type': 'expense' if loan['kind'] == 'lent' else 'income', 'date': loan['date'], 'amount': loan['amount'], 'category': 'Pinjaman diberikan' if loan['kind'] == 'lent' else 'Pinjaman diterima', 'note': ('Pinjamkan kepada ' if loan['kind'] == 'lent' else 'Pinjam dari ') + loan['name'], 'account': loan['account']}
                conn.execute('INSERT INTO transactions (id,type,date,amount,category,note,account) VALUES (:id,:type,:date,:amount,:category,:note,:account)', tx)
                self.send_json(loan, 201); return
            if path.startswith('/api/loans/') and path.endswith('/repay'):
                loan_id = path.split('/')[3]
                loan = conn.execute('SELECT * FROM loans WHERE id=?', (loan_id,)).fetchone()
                amount = int(payload['amount'])
                if not loan or loan['status'] != 'open' or amount <= 0 or amount > loan['remaining']:
                    self.send_json({'error':'Jumlah pelunasan tidak valid'}, 400); return
                remaining = loan['remaining'] - amount
                conn.execute('UPDATE loans SET remaining=?, status=? WHERE id=?', (remaining, 'paid' if remaining == 0 else 'open', loan_id))
                tx = {'id': str(uuid.uuid4()), 'type': 'income' if loan['kind'] == 'lent' else 'expense', 'date': payload['date'], 'amount': amount, 'category': 'Pelunasan pinjaman', 'note': 'Pelunasan dari ' + loan['name'], 'account': loan['account']}
                conn.execute('INSERT INTO transactions (id,type,date,amount,category,note,account) VALUES (:id,:type,:date,:amount,:category,:note,:account)', tx)
                self.send_json({'remaining': remaining}); return
        self.send_error(404)

    def do_DELETE(self):
        path = urlparse(self.path).path
        if path.startswith('/api/transactions/'):
            with db() as conn:
                conn.execute('DELETE FROM transactions WHERE id=?', (path.rsplit('/', 1)[-1],))
            self.send_json({'ok': True}); return
        self.send_error(404)

    def do_PUT(self):
        path = urlparse(self.path).path
        if path.startswith('/api/transactions/'):
            payload = self.read_json()
            transaction_id = path.rsplit('/', 1)[-1]
            with db() as conn:
                existing = conn.execute('SELECT id FROM transactions WHERE id=?', (transaction_id,)).fetchone()
                if not existing:
                    self.send_json({'error': 'Transaksi tidak ditemukan'}, 404)
                    return
                item = {'id': transaction_id, 'type': payload['type'], 'date': payload.get('date'), 'amount': int(payload['amount']), 'category': payload['category'], 'note': payload['note']}
                conn.execute('''UPDATE transactions SET type=:type, date=:date, amount=:amount,
                    category=:category, note=:note WHERE id=:id''', item)
                self.send_json(item)
            return
        self.send_error(404)

if __name__ == '__main__':
    init_db()
    port = int(os.environ.get('PORT', '8000'))
    print(f'Kas Pondok berjalan di http://localhost:{port}')
    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()
