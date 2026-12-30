from datetime import date as dt_date, datetime
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(start_color='1E8B69', end_color='1E8B69', fill_type='solid')
SUBHEADER_FILL = PatternFill(start_color='E2F4EC', end_color='E2F4EC', fill_type='solid')
ZEBRA_FILL = PatternFill(start_color='F8FAF9', end_color='F8FAF9', fill_type='solid')
WHITE_FILL = PatternFill(start_color='FFFFFF', end_color='FFFFFF', fill_type='solid')
TOTAL_FILL = PatternFill(start_color='EDF6F2', end_color='EDF6F2', fill_type='solid')

HEADER_FONT = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
TITLE_FONT = Font(name='Calibri', size=15, bold=True, color='13684F')
SECTION_FONT = Font(name='Calibri', size=11, bold=True, color='13684F')
BODY_FONT = Font(name='Calibri', size=10, color='182320')
MUTED_FONT = Font(name='Calibri', size=10, italic=True, color='64706B')
BOLD_FONT = Font(name='Calibri', size=10, bold=True, color='182320')
INCOME_FONT = Font(name='Calibri', size=10, bold=True, color='1E8B69')
EXPENSE_FONT = Font(name='Calibri', size=10, bold=True, color='D35B62')
TRANSFER_FONT = Font(name='Calibri', size=10, bold=True, color='5B7FD1')

THIN_SIDE = Side(style='thin', color='DCE5E0')
BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)

CURRENCY_FMT = '"Rp"#,##0;-"Rp"#,##0;"Rp"0'
DATE_FMT = 'yyyy-mm-dd'
PERCENT_FMT = '0.0%'

WALLET_KIND_LABELS = {
    'cash': 'Tunai',
    'bank': 'Bank',
    'ewallet': 'E-Wallet',
    'other': 'Lainnya',
}

FREQUENCY_LABELS = {
    'daily': 'Harian',
    'weekly': 'Mingguan',
    'monthly': 'Bulanan',
    'yearly': 'Tahunan',
}


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, dt_date):
        return value
    try:
        return dt_date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value)


def _set_text(cell, value):
    cell.value = '' if value is None else str(value)
    cell.data_type = 's'
    return cell


def _style_header_row(ws, row_idx, headers, alignments=None):
    for col_idx, label in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=label)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.border = BORDER
        cell.alignment = alignments[col_idx - 1] if alignments else Alignment(vertical='center', horizontal='left')
    ws.row_dimensions[row_idx].height = 24


def _set_column_widths(ws, widths):
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width


def _auto_fit_width(ws, min_width=12, max_width=48, overrides=None):
    overrides = overrides or {}
    for col_idx in range(1, ws.max_column + 1):
        if col_idx in overrides:
            ws.column_dimensions[get_column_letter(col_idx)].width = overrides[col_idx]
            continue
        longest = min_width
        for row_idx in range(1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None or (isinstance(val, str) and val.startswith('=')):
                continue
            text = val.isoformat() if isinstance(val, dt_date) else str(val)
            longest = max(longest, min(max_width, len(text) + 3))
        ws.column_dimensions[get_column_letter(col_idx)].width = longest


def _group_category_label(category):
    raw = str(category or 'Lainnya').strip() or 'Lainnya'
    for prefix in ('Pengeluaran historis', 'Pemasukan historis'):
        if raw.startswith(prefix + ' · '):
            return prefix
    return raw


def _filter_description(filters, wallet_names):
    if not filters:
        return 'Semua data'
    parts = []
    tx_type = filters.get('type') or 'all'
    if tx_type == 'income':
        parts.append('Jenis: Masuk')
    elif tx_type == 'expense':
        parts.append('Jenis: Keluar')
    elif tx_type == 'transfer':
        parts.append('Jenis: Transfer')
    if filters.get('category'):
        parts.append(f"Kategori: {filters['category']}")
    if filters.get('wallet_id'):
        parts.append(f"Dompet: {wallet_names.get(filters['wallet_id'], filters['wallet_id'])}")
    if filters.get('month'):
        parts.append(f"Bulan: {filters['month']}")
    if filters.get('date_from'):
        parts.append(f"Dari: {filters['date_from']}")
    if filters.get('date_to'):
        parts.append(f"Sampai: {filters['date_to']}")
    if filters.get('search'):
        parts.append(f"Cari: \"{filters['search']}\"")
    return ' · '.join(parts) if parts else 'Semua data'


def _filter_transactions(transactions, transfers, wallet_names, filters):
    filters = filters or {}
    tx_type = filters.get('type') or 'all'
    category = filters.get('category') or ''
    wallet_id = filters.get('wallet_id') or ''
    month = filters.get('month') or ''
    date_from = filters.get('date_from') or ''
    date_to = filters.get('date_to') or ''
    search = str(filters.get('search') or '').strip().lower()
    sort_mode = filters.get('sort') or 'date-desc'

    out_tx = []
    if tx_type != 'transfer':
        for tx in transactions:
            if tx_type != 'all' and tx.get('type') != tx_type:
                continue
            if category and tx.get('category') != category:
                continue
            if wallet_id and tx.get('wallet_id') != wallet_id:
                continue
            d_str = tx.get('date') or ''
            if month and not d_str.startswith(month):
                continue
            if date_from and (not d_str or d_str < date_from):
                continue
            if date_to and (not d_str or d_str > date_to):
                continue
            w_name = wallet_names.get(tx.get('wallet_id'), 'Dompet')
            hay = f"{tx.get('note', '')} {tx.get('category', '')} {w_name}".lower()
            if search and search not in hay:
                continue
            out_tx.append(tx)

    out_tr = []
    if tx_type in ('all', 'transfer') and not category:
        for tr in transfers:
            if wallet_id and tr.get('from_wallet_id') != wallet_id and tr.get('to_wallet_id') != wallet_id:
                continue
            d_str = tr.get('date') or ''
            if month and not d_str.startswith(month):
                continue
            if date_from and (not d_str or d_str < date_from):
                continue
            if date_to and (not d_str or d_str > date_to):
                continue
            f_name = wallet_names.get(tr.get('from_wallet_id'), 'Dompet')
            t_name = wallet_names.get(tr.get('to_wallet_id'), 'Dompet')
            route = f'{f_name} -> {t_name}'
            hay = f"{tr.get('note', '')} transfer {route}".lower()
            if search and search not in hay:
                continue
            out_tr.append(tr)

    def sort_key(item):
        if sort_mode == 'date-asc':
            return item.get('date') or ''
        if sort_mode in ('amount-desc', 'amount-asc'):
            return int(item.get('amount') or 0)
        return item.get('date') or ''

    reverse = sort_mode in ('date-desc', 'amount-desc')
    out_tx.sort(key=sort_key, reverse=reverse)
    out_tr.sort(key=sort_key, reverse=reverse)
    return out_tx, out_tr


def _write_transactions_sheet(ws, transactions, wallet_names=None, include_wallet=True):
    wallet_names = wallet_names or {}
    if include_wallet:
        headers = ['Tanggal', 'Jenis', 'Keterangan', 'Kategori', 'Dompet', 'Uang Masuk', 'Uang Keluar']
        aligns = [
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='center', vertical='center'),
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='right', vertical='center'),
            Alignment(horizontal='right', vertical='center'),
        ]
        in_col, out_col = 6, 7
    else:
        headers = ['Tanggal', 'Jenis', 'Keterangan', 'Kategori', 'Uang Masuk', 'Uang Keluar']
        aligns = [
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='center', vertical='center'),
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='left', vertical='center'),
            Alignment(horizontal='right', vertical='center'),
            Alignment(horizontal='right', vertical='center'),
        ]
        in_col, out_col = 5, 6

    _style_header_row(ws, 1, headers, aligns)
    ws.freeze_panes = 'A2'

    for idx, tx in enumerate(transactions, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        is_income = tx.get('type') == 'income'
        amt = int(tx.get('amount') or 0)

        c_date = ws.cell(row=idx, column=1, value=_parse_date(tx.get('date')))
        if isinstance(c_date.value, dt_date):
            c_date.number_format = DATE_FMT
        c_date.font = BODY_FONT

        c_type = ws.cell(row=idx, column=2, value='Masuk' if is_income else 'Keluar')
        c_type.font = INCOME_FONT if is_income else EXPENSE_FONT
        c_type.alignment = Alignment(horizontal='center', vertical='center')

        c_note = _set_text(ws.cell(row=idx, column=3), tx.get('note', ''))
        c_note.font = BODY_FONT
        c_note.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)

        c_cat = _set_text(ws.cell(row=idx, column=4), tx.get('category', ''))
        c_cat.font = BODY_FONT

        if include_wallet:
            c_wallet = _set_text(ws.cell(row=idx, column=5), wallet_names.get(tx.get('wallet_id'), 'Dompet'))
            c_wallet.font = BODY_FONT

        c_in = ws.cell(row=idx, column=in_col, value=amt if is_income else 0)
        c_in.number_format = CURRENCY_FMT
        c_in.font = INCOME_FONT if is_income else BODY_FONT
        c_in.alignment = Alignment(horizontal='right', vertical='center')

        c_out = ws.cell(row=idx, column=out_col, value=0 if is_income else amt)
        c_out.number_format = CURRENCY_FMT
        c_out.font = BODY_FONT if is_income else EXPENSE_FONT
        c_out.alignment = Alignment(horizontal='right', vertical='center')

        for col_i in range(1, len(headers) + 1):
            cell = ws.cell(row=idx, column=col_i)
            cell.fill = fill
            cell.border = BORDER

    last_row = max(1, len(transactions) + 1)
    ws.auto_filter.ref = f'A1:{get_column_letter(len(headers))}{last_row}'
    overrides = {1: 13, 2: 10, 3: 44, 4: 26, in_col: 16, out_col: 16}
    if include_wallet:
        overrides[5] = 18
    _auto_fit_width(ws, overrides=overrides)
    return last_row, get_column_letter(in_col), get_column_letter(out_col)


def _write_category_table(ws, start_row, title, transactions, tx_type, group_historical=True):
    ws.merge_cells(start_row=start_row, start_column=1, end_row=start_row, end_column=3)
    t_cell = ws.cell(row=start_row, column=1, value=title)
    t_cell.font = SECTION_FONT
    t_cell.fill = SUBHEADER_FILL
    t_cell.border = BORDER
    for col in (2, 3):
        ws.cell(row=start_row, column=col).fill = SUBHEADER_FILL
        ws.cell(row=start_row, column=col).border = BORDER

    hdr_row = start_row + 1
    _style_header_row(ws, hdr_row, ['Kategori', 'Jumlah Transaksi', 'Total'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
    ])

    grouped = {}
    for tx in transactions:
        if tx.get('type') != tx_type:
            continue
        label = _group_category_label(tx.get('category')) if group_historical else (tx.get('category') or 'Lainnya')
        entry = grouped.setdefault(label, [0, 0])
        entry[0] += 1
        entry[1] += int(tx.get('amount') or 0)

    items = sorted(grouped.items(), key=lambda kv: kv[1][1], reverse=True)
    r = hdr_row + 1
    if not items:
        c = ws.cell(row=r, column=1, value='Belum ada data')
        c.font = MUTED_FONT
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        for col in (1, 2, 3):
            ws.cell(row=r, column=col).border = BORDER
        return r + 2

    for idx, (label, (cnt, amt)) in enumerate(items):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c1 = _set_text(ws.cell(row=r, column=1), label)
        c2 = ws.cell(row=r, column=2, value=cnt)
        c3 = ws.cell(row=r, column=3, value=amt)
        c1.font = BODY_FONT
        c2.font = BODY_FONT
        c2.alignment = Alignment(horizontal='center', vertical='center')
        c3.font = INCOME_FONT if tx_type == 'income' else EXPENSE_FONT
        c3.number_format = CURRENCY_FMT
        c3.alignment = Alignment(horizontal='right', vertical='center')
        for col in (1, 2, 3):
            ws.cell(row=r, column=col).fill = fill
            ws.cell(row=r, column=col).border = BORDER
        r += 1
    return r + 1


def _write_monthly_sheet(ws, monthly_rows):
    headers = ['Bulan', 'Uang Masuk', 'Uang Keluar', 'Selisih', 'Saldo Akhir', 'Jumlah Transaksi']
    _style_header_row(ws, 1, headers, [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
    ])
    ws.freeze_panes = 'A2'

    for idx, row in enumerate(monthly_rows, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c_month = _set_text(ws.cell(row=idx, column=1), row.get('month', ''))
        c_in = ws.cell(row=idx, column=2, value=int(row.get('income') or 0))
        c_out = ws.cell(row=idx, column=3, value=int(row.get('expense') or 0))
        c_net = ws.cell(row=idx, column=4, value=f'=B{idx}-C{idx}')
        c_bal = ws.cell(row=idx, column=5, value=int(row.get('end_balance') or 0))
        c_cnt = ws.cell(row=idx, column=6, value=int(row.get('count') or 0))

        c_month.font = BOLD_FONT
        for c in (c_in, c_out, c_net, c_bal):
            c.number_format = CURRENCY_FMT
            c.alignment = Alignment(horizontal='right', vertical='center')
        c_in.font = INCOME_FONT
        c_out.font = EXPENSE_FONT
        c_net.font = BOLD_FONT
        c_bal.font = BOLD_FONT
        c_cnt.font = BODY_FONT
        c_cnt.alignment = Alignment(horizontal='center', vertical='center')
        for col in range(1, 7):
            ws.cell(row=idx, column=col).fill = fill
            ws.cell(row=idx, column=col).border = BORDER

    _set_column_widths(ws, [14, 17, 17, 17, 18, 18])


def _compute_monthly(transactions, opening_balance):
    monthly_map = {}
    for tx in transactions:
        d = tx.get('date') or ''
        m = d[:7] if len(d) >= 7 else 'Tanpa tgl'
        entry = monthly_map.setdefault(m, {'month': m, 'income': 0, 'expense': 0, 'count': 0})
        amt = int(tx.get('amount') or 0)
        if tx.get('type') == 'income':
            entry['income'] += amt
        else:
            entry['expense'] += amt
        entry['count'] += 1

    running = int(opening_balance or 0)
    rows = []
    for m in sorted(monthly_map.keys(), key=lambda x: (x == 'Tanpa tgl', x)):
        item = monthly_map[m]
        running += item['income'] - item['expense']
        rows.append({**item, 'end_balance': running})
    return rows


def _workbook_to_bytes(wb):
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_local_workbook_bytes(account_label, data, filters=None, export_time=None):
    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = 'Ringkasan'

    wallets = data.get('wallets') or []
    wallet_names = {w['id']: w['name'] for w in wallets}
    all_tx = data.get('transactions') or []
    all_tr = data.get('transfers') or []
    opening_balance = int(data.get('opening_balance') or 0)
    export_time = export_time or datetime.now().strftime('%Y-%m-%d %H:%M')

    filtered_tx, filtered_tr = _filter_transactions(all_tx, all_tr, wallet_names, filters)

    # Sheet: Transaksi
    ws_tx = wb.create_sheet('Transaksi')
    last_tx_row, in_col, out_col = _write_transactions_sheet(ws_tx, filtered_tx, wallet_names, include_wallet=True)

    # Sheet: Ringkasan
    ws_sum.merge_cells('A1:C1')
    title = ws_sum.cell(row=1, column=1, value=f'Laporan Keuangan — {account_label}')
    title.font = TITLE_FONT
    ws_sum.row_dimensions[1].height = 28

    ws_sum.merge_cells('A2:C2')
    meta = ws_sum.cell(row=2, column=1, value=f'Diekspor: {export_time} · Filter: {_filter_description(filters, wallet_names)}')
    meta.font = MUTED_FONT
    ws_sum.row_dimensions[2].height = 18

    all_income = sum(int(t.get('amount') or 0) for t in all_tx if t.get('type') == 'income')
    all_expense = sum(int(t.get('amount') or 0) for t in all_tx if t.get('type') == 'expense')

    _style_header_row(ws_sum, 4, ['Metrik', 'Nilai', 'Keterangan'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
    ])

    has_tx_rows = len(filtered_tx) > 0
    in_formula = f'=SUM(Transaksi!{in_col}2:{in_col}{last_tx_row})' if has_tx_rows else 0
    out_formula = f'=SUM(Transaksi!{out_col}2:{out_col}{last_tx_row})' if has_tx_rows else 0
    metrics = [
        ('Saldo awal ruang', opening_balance, 'Jumlah saldo awal seluruh dompet', CURRENCY_FMT, BOLD_FONT),
        ('Saldo total saat ini', opening_balance + all_income - all_expense, 'Total keseluruhan (tidak terpengaruh filter)', CURRENCY_FMT, INCOME_FONT),
        ('Total masuk (sesuai filter)', in_formula, f'{sum(1 for t in filtered_tx if t.get("type") == "income")} transaksi', CURRENCY_FMT, INCOME_FONT),
        ('Total keluar (sesuai filter)', out_formula, f'{sum(1 for t in filtered_tx if t.get("type") == "expense")} transaksi', CURRENCY_FMT, EXPENSE_FONT),
        ('Selisih (sesuai filter)', '=B7-B8', 'Masuk dikurangi keluar', CURRENCY_FMT, BOLD_FONT),
    ]
    for offset, (label, val, note, fmt, font) in enumerate(metrics):
        r = 5 + offset
        fill = ZEBRA_FILL if offset % 2 == 1 else WHITE_FILL
        c1 = ws_sum.cell(row=r, column=1, value=label)
        c2 = ws_sum.cell(row=r, column=2, value=val)
        c3 = ws_sum.cell(row=r, column=3, value=note)
        c1.font = BOLD_FONT
        c2.font = font
        c2.number_format = fmt
        c2.alignment = Alignment(horizontal='right', vertical='center')
        c3.font = MUTED_FONT
        for col in (1, 2, 3):
            ws_sum.cell(row=r, column=col).fill = fill
            ws_sum.cell(row=r, column=col).border = BORDER

    next_row = _write_category_table(ws_sum, 11, 'Ringkasan Pengeluaran per Kategori (Sesuai Filter)', filtered_tx, 'expense', group_historical=True)
    _write_category_table(ws_sum, next_row, 'Ringkasan Pemasukan per Kategori (Sesuai Filter)', filtered_tx, 'income', group_historical=True)
    _set_column_widths(ws_sum, [34, 22, 36])

    # Sheet: Arus Kas Bulanan
    ws_monthly = wb.create_sheet('Arus Kas Bulanan')
    _write_monthly_sheet(ws_monthly, _compute_monthly(all_tx, opening_balance))

    # Sheet: Dompet
    ws_wallets = wb.create_sheet('Dompet')
    _style_header_row(ws_wallets, 1, ['Nama Dompet', 'Jenis', 'Saldo Awal', 'Saldo Saat Ini'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
    ])
    ws_wallets.freeze_panes = 'A2'
    for idx, w in enumerate(wallets, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c1 = _set_text(ws_wallets.cell(row=idx, column=1), w.get('name', ''))
        c2 = ws_wallets.cell(row=idx, column=2, value=WALLET_KIND_LABELS.get(w.get('kind'), 'Lainnya'))
        c3 = ws_wallets.cell(row=idx, column=3, value=int(w.get('opening_balance') or 0))
        c4 = ws_wallets.cell(row=idx, column=4, value=int(w.get('balance') or 0))
        c1.font = BOLD_FONT
        c2.font = BODY_FONT
        c2.alignment = Alignment(horizontal='center', vertical='center')
        c3.number_format = CURRENCY_FMT
        c4.number_format = CURRENCY_FMT
        c3.font = BODY_FONT
        c4.font = INCOME_FONT if int(w.get('balance') or 0) >= 0 else EXPENSE_FONT
        c3.alignment = Alignment(horizontal='right', vertical='center')
        c4.alignment = Alignment(horizontal='right', vertical='center')
        for col in range(1, 5):
            ws_wallets.cell(row=idx, column=col).fill = fill
            ws_wallets.cell(row=idx, column=col).border = BORDER
    _set_column_widths(ws_wallets, [26, 14, 18, 18])

    # Sheet: Transfer
    ws_tr = wb.create_sheet('Transfer')
    _style_header_row(ws_tr, 1, ['Tanggal', 'Dari Dompet', 'Ke Dompet', 'Nominal', 'Keterangan'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
    ])
    ws_tr.freeze_panes = 'A2'
    for idx, tr in enumerate(filtered_tr, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c1 = ws_tr.cell(row=idx, column=1, value=_parse_date(tr.get('date')))
        if isinstance(c1.value, dt_date):
            c1.number_format = DATE_FMT
        c2 = _set_text(ws_tr.cell(row=idx, column=2), wallet_names.get(tr.get('from_wallet_id'), 'Dompet'))
        c3 = _set_text(ws_tr.cell(row=idx, column=3), wallet_names.get(tr.get('to_wallet_id'), 'Dompet'))
        c4 = ws_tr.cell(row=idx, column=4, value=int(tr.get('amount') or 0))
        c4.number_format = CURRENCY_FMT
        c4.font = TRANSFER_FONT
        c4.alignment = Alignment(horizontal='right', vertical='center')
        c5 = _set_text(ws_tr.cell(row=idx, column=5), tr.get('note', ''))
        for c in (c1, c2, c3, c5):
            c.font = BODY_FONT
        for col in range(1, 6):
            ws_tr.cell(row=idx, column=col).fill = fill
            ws_tr.cell(row=idx, column=col).border = BORDER
    _set_column_widths(ws_tr, [13, 20, 20, 16, 36])

    # Sheet: Pinjaman
    loans = data.get('loans') or []
    ws_loans = wb.create_sheet('Pinjaman')
    _style_header_row(ws_loans, 1, ['Tanggal', 'Nama', 'Jenis', 'Dompet', 'Nominal', 'Sisa', 'Status', 'Keterangan'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
    ])
    ws_loans.freeze_panes = 'A2'
    for idx, loan in enumerate(loans, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c1 = ws_loans.cell(row=idx, column=1, value=_parse_date(loan.get('date')))
        if isinstance(c1.value, dt_date):
            c1.number_format = DATE_FMT
        c2 = _set_text(ws_loans.cell(row=idx, column=2), loan.get('name', ''))
        c3 = ws_loans.cell(row=idx, column=3, value='Dipinjamkan' if loan.get('kind') == 'lent' else 'Dipinjam')
        c3.alignment = Alignment(horizontal='center', vertical='center')
        c4 = _set_text(ws_loans.cell(row=idx, column=4), wallet_names.get(loan.get('wallet_id'), 'Dompet'))
        c5 = ws_loans.cell(row=idx, column=5, value=int(loan.get('amount') or 0))
        c6 = ws_loans.cell(row=idx, column=6, value=int(loan.get('remaining') or 0))
        c5.number_format = CURRENCY_FMT
        c6.number_format = CURRENCY_FMT
        c5.alignment = Alignment(horizontal='right', vertical='center')
        c6.alignment = Alignment(horizontal='right', vertical='center')
        c7 = ws_loans.cell(row=idx, column=7, value='Lunas' if loan.get('status') == 'paid' else 'Belum lunas')
        c7.alignment = Alignment(horizontal='center', vertical='center')
        c8 = _set_text(ws_loans.cell(row=idx, column=8), loan.get('note', ''))
        for c in (c1, c2, c3, c4, c5, c6, c7, c8):
            c.font = BODY_FONT
        for col in range(1, 9):
            ws_loans.cell(row=idx, column=col).fill = fill
            ws_loans.cell(row=idx, column=col).border = BORDER
    _set_column_widths(ws_loans, [13, 22, 14, 18, 16, 16, 14, 30])

    # Sheet: Anggaran
    budgets = data.get('budgets') or []
    target_month = (filters or {}).get('month') or datetime.now().strftime('%Y-%m')
    spent_map = {}
    for tx in all_tx:
        if tx.get('type') == 'expense' and str(tx.get('date') or '').startswith(target_month):
            cat = tx.get('category') or 'Lainnya'
            spent_map[cat] = spent_map.get(cat, 0) + int(tx.get('amount') or 0)
    ws_bud = wb.create_sheet('Anggaran')
    _style_header_row(ws_bud, 1, ['Kategori', f'Batas ({target_month})', 'Terpakai', 'Sisa', 'Persentase'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
    ])
    ws_bud.freeze_panes = 'A2'
    for idx, b in enumerate(budgets, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        cat = b.get('category', '')
        limit = int(b.get('amount') or 0)
        spent = spent_map.get(cat, 0)
        c1 = _set_text(ws_bud.cell(row=idx, column=1), cat)
        c2 = ws_bud.cell(row=idx, column=2, value=limit)
        c3 = ws_bud.cell(row=idx, column=3, value=spent)
        c4 = ws_bud.cell(row=idx, column=4, value=f'=B{idx}-C{idx}')
        c5 = ws_bud.cell(row=idx, column=5, value=f'=IF(B{idx}>0,C{idx}/B{idx},0)')
        c1.font = BOLD_FONT
        for c in (c2, c3, c4):
            c.number_format = CURRENCY_FMT
            c.alignment = Alignment(horizontal='right', vertical='center')
            c.font = BODY_FONT
        c5.number_format = PERCENT_FMT
        c5.alignment = Alignment(horizontal='right', vertical='center')
        c5.font = EXPENSE_FONT if spent >= limit else INCOME_FONT
        for col in range(1, 6):
            ws_bud.cell(row=idx, column=col).fill = fill
            ws_bud.cell(row=idx, column=col).border = BORDER
    _set_column_widths(ws_bud, [26, 18, 16, 16, 14])

    # Sheet: Jadwal Rutin
    rules = data.get('recurring_rules') or []
    ws_rec = wb.create_sheet('Jadwal Rutin')
    _style_header_row(ws_rec, 1, ['Keterangan', 'Jenis', 'Kategori', 'Dompet', 'Nominal', 'Frekuensi', 'Berikutnya', 'Status'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='center', vertical='center'),
    ])
    ws_rec.freeze_panes = 'A2'
    for idx, rule in enumerate(rules, start=2):
        fill = ZEBRA_FILL if idx % 2 == 1 else WHITE_FILL
        c1 = _set_text(ws_rec.cell(row=idx, column=1), rule.get('note', ''))
        c2 = ws_rec.cell(row=idx, column=2, value='Masuk' if rule.get('type') == 'income' else 'Keluar')
        c2.alignment = Alignment(horizontal='center', vertical='center')
        c3 = _set_text(ws_rec.cell(row=idx, column=3), rule.get('category', ''))
        c4 = _set_text(ws_rec.cell(row=idx, column=4), wallet_names.get(rule.get('wallet_id'), 'Dompet'))
        c5 = ws_rec.cell(row=idx, column=5, value=int(rule.get('amount') or 0))
        c5.number_format = CURRENCY_FMT
        c5.alignment = Alignment(horizontal='right', vertical='center')
        c6 = ws_rec.cell(row=idx, column=6, value=FREQUENCY_LABELS.get(rule.get('frequency'), rule.get('frequency', '')))
        c6.alignment = Alignment(horizontal='center', vertical='center')
        c7 = ws_rec.cell(row=idx, column=7, value=_parse_date(rule.get('next_date')))
        if isinstance(c7.value, dt_date):
            c7.number_format = DATE_FMT
        c8 = ws_rec.cell(row=idx, column=8, value='Aktif' if rule.get('active') else 'Nonaktif')
        c8.alignment = Alignment(horizontal='center', vertical='center')
        for c in (c1, c2, c3, c4, c5, c6, c7, c8):
            c.font = BODY_FONT
        for col in range(1, 9):
            ws_rec.cell(row=idx, column=col).fill = fill
            ws_rec.cell(row=idx, column=col).border = BORDER
    _set_column_widths(ws_rec, [30, 10, 22, 18, 16, 12, 14, 12])

    return _workbook_to_bytes(wb)


def build_public_workbook_bytes(payload):
    """Build read-only Kas Pondok Excel workbook strictly from sanitized public payload."""
    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = 'Ringkasan'

    transactions = payload.get('transactions') or []
    opening_balance = int(payload.get('opening_balance') or 0)
    monthly = (payload.get('analytics') or {}).get('monthly') or _compute_monthly(transactions, opening_balance)

    ws_tx = wb.create_sheet('Transaksi')
    last_tx_row, in_col, out_col = _write_transactions_sheet(ws_tx, transactions, include_wallet=False)

    ws_sum.merge_cells('A1:C1')
    title = ws_sum.cell(row=1, column=1, value='Laporan Keuangan — Kas Pondok')
    title.font = TITLE_FONT
    ws_sum.row_dimensions[1].height = 28

    ws_sum.merge_cells('A2:C2')
    updated = str(payload.get('updated_at') or '')[:16].replace('T', ' ')
    meta = ws_sum.cell(row=2, column=1, value=f'Terakhir diperbarui (UTC): {updated} · Laporan publik read-only')
    meta.font = MUTED_FONT
    ws_sum.row_dimensions[2].height = 18

    _style_header_row(ws_sum, 4, ['Metrik', 'Nilai', 'Keterangan'], [
        Alignment(horizontal='left', vertical='center'),
        Alignment(horizontal='right', vertical='center'),
        Alignment(horizontal='left', vertical='center'),
    ])
    has_tx_rows = len(transactions) > 0
    in_formula = f'=SUM(Transaksi!{in_col}2:{in_col}{last_tx_row})' if has_tx_rows else 0
    out_formula = f'=SUM(Transaksi!{out_col}2:{out_col}{last_tx_row})' if has_tx_rows else 0
    metrics = [
        ('Saldo awal', opening_balance, 'Saldo awal Kas Pondok', CURRENCY_FMT, BOLD_FONT),
        ('Total uang masuk', in_formula, f"{sum(1 for t in transactions if t.get('type') == 'income')} transaksi", CURRENCY_FMT, INCOME_FONT),
        ('Total uang keluar', out_formula, f"{sum(1 for t in transactions if t.get('type') == 'expense')} transaksi", CURRENCY_FMT, EXPENSE_FONT),
        ('Saldo kas saat ini', '=B5+B6-B7', f'{len(transactions)} transaksi tercatat', CURRENCY_FMT, INCOME_FONT),
    ]
    for offset, (label, val, note, fmt, font) in enumerate(metrics):
        r = 5 + offset
        fill = TOTAL_FILL if offset == 3 else (ZEBRA_FILL if offset % 2 == 1 else WHITE_FILL)
        c1 = ws_sum.cell(row=r, column=1, value=label)
        c2 = ws_sum.cell(row=r, column=2, value=val)
        c3 = ws_sum.cell(row=r, column=3, value=note)
        c1.font = BOLD_FONT
        c2.font = font
        c2.number_format = fmt
        c2.alignment = Alignment(horizontal='right', vertical='center')
        c3.font = MUTED_FONT
        for col in (1, 2, 3):
            ws_sum.cell(row=r, column=col).fill = fill
            ws_sum.cell(row=r, column=col).border = BORDER

    next_row = _write_category_table(ws_sum, 10, 'Ringkasan Pengeluaran per Kategori', transactions, 'expense', group_historical=True)
    _write_category_table(ws_sum, next_row, 'Ringkasan Pemasukan per Kategori', transactions, 'income', group_historical=True)
    _set_column_widths(ws_sum, [34, 22, 32])

    ws_monthly = wb.create_sheet('Arus Kas Bulanan')
    _write_monthly_sheet(ws_monthly, monthly)

    return _workbook_to_bytes(wb)
