from datetime import datetime, timezone
from pathlib import Path
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import export_excel

ROOT = Path(__file__).parent
DB_PATH = ROOT / 'kas_pondok.db'
TEMPLATE_DIR = ROOT / 'public_site'
CONFIG_PATH = ROOT / 'publish_config.json'
PUBLIC_EXCEL_NAME = 'laporan-kas-pondok.xlsx'
PUBLIC_FILES = ('index.html', 'styles.css', 'app.js', 'charts.js', '.nojekyll', 'data.json', PUBLIC_EXCEL_NAME)

DEFAULT_CONFIG = {
    'repo_dir': 'public',
    'remote': 'origin',
    'branch': 'main',
    'auto_push': True,
}

_git_lock = threading.Lock()
_condition = threading.Condition()
_pending = False
_worker_started = False
_state = {
    'status': 'idle',
    'message': 'Belum diperiksa',
    'last_synced_at': None,
    'last_error': None,
    'repo_dir': 'public',
    'remote': 'origin',
    'branch': 'main',
    'auto_push': True,
    'repo_configured': False,
}


def load_config():
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        loaded = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        if isinstance(loaded, dict):
            config.update(loaded)
    env_repo = os.environ.get('PUBLIC_REPO_DIR')
    if env_repo:
        config['repo_dir'] = env_repo
    env_remote = os.environ.get('PUBLIC_REPO_REMOTE')
    if env_remote:
        config['remote'] = env_remote
    env_branch = os.environ.get('PUBLIC_REPO_BRANCH')
    if env_branch:
        config['branch'] = env_branch
    env_auto = os.environ.get('PUBLIC_AUTO_PUSH')
    if env_auto is not None:
        config['auto_push'] = env_auto.strip().lower() not in ('0', 'false', 'no', 'off')
    return config


def resolve_repo_dir(config):
    repo_dir = Path(config['repo_dir']).expanduser()
    if not repo_dir.is_absolute():
        repo_dir = (ROOT / repo_dir).resolve()
    return repo_dir


def _db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _group_category_label(category):
    raw = (category or 'Lainnya').strip() or 'Lainnya'
    for prefix in ('Pengeluaran historis', 'Pemasukan historis'):
        if raw.startswith(prefix + ' · '):
            return prefix
    return raw


def build_public_payload():
    """Export only Kas Pondok balance, analytics, and transactions; never include pribadi, loans, wallets, transfers, budgets, or recurring rules."""
    with _db_connect() as conn:
        has_wallets = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wallets'"
        ).fetchone()
        opening_balance = None
        if has_wallets:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(opening_balance), 0) FROM wallets WHERE account='pondok'"
            ).fetchone()
            if row and row[0] > 0:
                opening_balance = int(row[1])
        if opening_balance is None:
            setting = conn.execute(
                "SELECT value FROM settings WHERE key='opening_balance_pondok'"
            ).fetchone()
            opening_balance = int(setting['value']) if setting else 0
        rows = conn.execute(
            """SELECT date, type, amount, category, note
               FROM transactions
               WHERE account='pondok'
               ORDER BY date DESC, rowid DESC"""
        ).fetchall()

    transactions = [
        {
            'date': row['date'],
            'type': row['type'],
            'amount': int(row['amount']),
            'category': row['category'],
            'note': row['note'],
        }
        for row in rows
    ]
    income = sum(tx['amount'] for tx in transactions if tx['type'] == 'income')
    expense = sum(tx['amount'] for tx in transactions if tx['type'] == 'expense')
    income_count = sum(1 for tx in transactions if tx['type'] == 'income')
    expense_count = sum(1 for tx in transactions if tx['type'] == 'expense')

    monthly_map = {}
    expense_cats = {}
    income_cats = {}
    for tx in transactions:
        m = tx['date'][:7] if tx['date'] and len(tx['date']) >= 7 else 'unknown'
        m_row = monthly_map.setdefault(m, {'month': m, 'income': 0, 'expense': 0, 'count': 0})
        amt = tx['amount']
        if tx['type'] == 'income':
            m_row['income'] += amt
            cat_map = income_cats
        else:
            m_row['expense'] += amt
            cat_map = expense_cats
        m_row['count'] += 1
        cat_label = _group_category_label(tx['category'])
        c_row = cat_map.setdefault(cat_label, {'category': cat_label, 'amount': 0, 'count': 0})
        c_row['amount'] += amt
        c_row['count'] += 1

    running = opening_balance
    monthly = []
    for m in sorted(monthly_map.keys(), key=lambda x: (x == 'unknown', x)):
        item = monthly_map[m]
        net = item['income'] - item['expense']
        running += net
        monthly.append({
            'month': m,
            'income': item['income'],
            'expense': item['expense'],
            'net': net,
            'count': item['count'],
            'end_balance': running,
        })

    return {
        'title': 'Kas Pondok',
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'opening_balance': opening_balance,
        'summary': {
            'balance': opening_balance + income - expense,
            'income': income,
            'expense': expense,
            'transaction_count': len(transactions),
            'income_count': income_count,
            'expense_count': expense_count,
        },
        'analytics': {
            'monthly': monthly,
            'expense_categories': sorted(expense_cats.values(), key=lambda x: x['amount'], reverse=True),
            'income_categories': sorted(income_cats.values(), key=lambda x: x['amount'], reverse=True),
        },
        'transactions': transactions,
    }


def _read_last_sync():
    try:
        with _db_connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key='last_public_sync_at'"
            ).fetchone()
            return row['value'] if row else None
    except sqlite3.Error:
        return None


def _save_last_sync(iso_timestamp):
    with _db_connect() as conn:
        conn.execute(
            """INSERT INTO settings (key, value) VALUES ('last_public_sync_at', ?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (iso_timestamp,),
        )


def _run_git(repo_dir, *args):
    env = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    return subprocess.run(
        ['git', '-c', f'safe.directory={repo_dir}', '-C', str(repo_dir), *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )


def _git_has_remote(repo_dir, remote):
    if not (repo_dir / '.git').exists():
        return False
    res = _run_git(repo_dir, 'remote', 'get-url', remote)
    return res.returncode == 0 and bool(res.stdout.strip())


def _has_unpushed_commits(repo_dir, remote, branch):
    check = _run_git(repo_dir, 'rev-list', '--count', f'{remote}/{branch}..HEAD')
    if check.returncode != 0:
        # Remote tracking branch may not exist yet (first push).
        head = _run_git(repo_dir, 'rev-parse', '--verify', 'HEAD')
        return head.returncode == 0
    try:
        return int(check.stdout.strip() or '0') > 0
    except ValueError:
        return False


def _set_state(**updates):
    with _condition:
        _state.update(updates)
        return dict(_state)


def get_status():
    config = load_config()
    repo_dir = resolve_repo_dir(config)
    repo_configured = _git_has_remote(repo_dir, config['remote'])
    last_synced = _read_last_sync()
    with _condition:
        _state['repo_dir'] = str(repo_dir)
        _state['remote'] = config['remote']
        _state['branch'] = config['branch']
        _state['auto_push'] = bool(config['auto_push'])
        _state['repo_configured'] = repo_configured
        if last_synced and not _state['last_synced_at']:
            _state['last_synced_at'] = last_synced
        if _state['status'] == 'idle':
            if not repo_configured:
                _state['message'] = 'Repo GitHub belum dihubungkan'
            elif not config['auto_push']:
                _state['message'] = 'Auto-push nonaktif'
            elif _state['last_synced_at']:
                _state['message'] = 'Terhubung ke GitHub'
            else:
                _state['message'] = 'Siap sinkronisasi ke GitHub'
        return dict(_state)


def _payload_content(payload):
    return {
        'title': payload.get('title'),
        'opening_balance': payload.get('opening_balance'),
        'summary': payload.get('summary'),
        'analytics': payload.get('analytics'),
        'transactions': payload.get('transactions'),
    }


def export_static_site(repo_dir):
    repo_dir.mkdir(parents=True, exist_ok=True)
    for name in ('index.html', 'styles.css', 'app.js', '.nojekyll'):
        src = TEMPLATE_DIR / name
        dst = repo_dir / name
        if src.is_file():
            shutil.copy2(src, dst)
    charts_src = ROOT / 'charts.js'
    if charts_src.is_file():
        shutil.copy2(charts_src, repo_dir / 'charts.js')
    payload = build_public_payload()
    data_path = repo_dir / 'data.json'
    xlsx_path = repo_dir / PUBLIC_EXCEL_NAME
    if data_path.is_file():
        try:
            existing = json.loads(data_path.read_text(encoding='utf-8'))
            if _payload_content(existing) == _payload_content(payload):
                if not xlsx_path.is_file():
                    tmp_xlsx = repo_dir / f'{PUBLIC_EXCEL_NAME}.tmp'
                    tmp_xlsx.write_bytes(export_excel.build_public_workbook_bytes(existing))
                    tmp_xlsx.replace(xlsx_path)
                return existing
        except (ValueError, OSError):
            pass
    tmp_path = repo_dir / 'data.json.tmp'
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp_path.replace(data_path)
    tmp_xlsx = repo_dir / f'{PUBLIC_EXCEL_NAME}.tmp'
    tmp_xlsx.write_bytes(export_excel.build_public_workbook_bytes(payload))
    tmp_xlsx.replace(xlsx_path)
    return payload


def publish_now(push=True):
    config = load_config()
    repo_dir = resolve_repo_dir(config)
    remote = config['remote']
    branch = config['branch']
    auto_push = bool(config['auto_push'])

    with _git_lock:
        try:
            payload = export_static_site(repo_dir)
        except Exception as exc:
            return _set_state(
                status='error',
                message='Gagal export data publik',
                last_error=str(exc),
                repo_dir=str(repo_dir),
            )

        if not push or not auto_push:
            return _set_state(
                status='exported',
                message='data.json diperbarui (auto-push nonaktif)' if not auto_push else 'data.json berhasil diekspor',
                last_error=None,
                repo_dir=str(repo_dir),
                remote=remote,
                branch=branch,
                auto_push=auto_push,
                repo_configured=_git_has_remote(repo_dir, remote),
            )

        if not _git_has_remote(repo_dir, remote):
            return _set_state(
                status='unconfigured',
                message='Repo GitHub belum dihubungkan (data.json lokal sudah diperbarui)',
                last_error=None,
                repo_dir=str(repo_dir),
                remote=remote,
                branch=branch,
                auto_push=auto_push,
                repo_configured=False,
            )

        _set_state(
            status='syncing',
            message='Menyinkronkan ke GitHub...',
            last_error=None,
            repo_dir=str(repo_dir),
            remote=remote,
            branch=branch,
            auto_push=auto_push,
            repo_configured=True,
        )

        try:
            add_targets = [name for name in PUBLIC_FILES if (repo_dir / name).exists()]
            add_res = _run_git(repo_dir, 'add', '--', *add_targets)
            if add_res.returncode != 0:
                raise RuntimeError((add_res.stderr or add_res.stdout).strip() or 'git add gagal')

            diff_res = _run_git(repo_dir, 'diff', '--cached', '--quiet')
            has_staged = diff_res.returncode == 1
            if diff_res.returncode not in (0, 1):
                raise RuntimeError((diff_res.stderr or diff_res.stdout).strip() or 'git diff gagal')

            if has_staged:
                stamp = datetime.now().strftime('%Y-%m-%d %H:%M')
                commit_res = _run_git(repo_dir, 'commit', '-m', f'Update kas pondok {stamp}')
                if commit_res.returncode != 0:
                    raise RuntimeError((commit_res.stderr or commit_res.stdout).strip() or 'git commit gagal')

            if has_staged or _has_unpushed_commits(repo_dir, remote, branch):
                push_res = _run_git(repo_dir, 'push', remote, f'HEAD:{branch}')
                if push_res.returncode != 0:
                    raise RuntimeError((push_res.stderr or push_res.stdout).strip() or 'git push gagal')

            synced_at = payload['updated_at']
            _save_last_sync(synced_at)
            return _set_state(
                status='synced',
                message='Tersinkron ke GitHub',
                last_synced_at=synced_at,
                last_error=None,
                repo_configured=True,
            )
        except Exception as exc:
            return _set_state(
                status='error',
                message='Gagal push ke GitHub',
                last_error=str(exc),
                repo_configured=True,
            )


def _worker_loop():
    global _pending
    while True:
        with _condition:
            while not _pending:
                _condition.wait()
            # Brief debounce so rapid edits coalesce into one commit and push.
            _condition.wait(timeout=1.5)
            _pending = False
        publish_now(push=True)


def schedule_publish():
    global _pending, _worker_started
    with _condition:
        _pending = True
        if not _worker_started:
            thread = threading.Thread(target=_worker_loop, name='github-publisher', daemon=True)
            thread.start()
            _worker_started = True
        _state['status'] = 'syncing'
        _state['message'] = 'Menjadwalkan sinkronisasi...'
        _condition.notify_all()


if __name__ == '__main__':
    export_only = '--export-only' in sys.argv
    result = publish_now(push=not export_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(1 if result['status'] == 'error' else 0)
