(function (root) {
  'use strict';

  const PALETTE = [
    '#1e8b69', '#5b7fd1', '#e09132', '#d35b62',
    '#7c69c4', '#2e9eb3', '#9aa6a1', '#c76d8d',
  ];

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>'"]/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    "'": '&#039;',
    '"': '&quot;',
  }[c]));

  const rupiah = (n) => new Intl.NumberFormat('id-ID', {
    style: 'currency',
    currency: 'IDR',
    maximumFractionDigits: 0,
  }).format(Number(n) || 0);

  function compactRupiah(value) {
    const num = Number(value) || 0;
    const abs = Math.abs(num);
    const sign = num < 0 ? '−' : '';
    if (abs >= 1_000_000_000) {
      return `${sign}Rp${(abs / 1_000_000_000).toFixed(abs >= 10_000_000_000 ? 0 : 1).replace('.', ',')}M`;
    }
    if (abs >= 1_000_000) {
      return `${sign}Rp${(abs / 1_000_000).toFixed(abs >= 10_000_000 ? 0 : 1).replace('.', ',')}jt`;
    }
    if (abs >= 1_000) {
      return `${sign}Rp${Math.round(abs / 1_000)}rb`;
    }
    return `${sign}Rp${Math.round(abs)}`;
  }

  function monthKey(dateStr) {
    return typeof dateStr === 'string' && /^\d{4}-\d{2}/.test(dateStr) ? dateStr.slice(0, 7) : '';
  }

  function monthLabel(ym, style) {
    if (!ym || !/^\d{4}-\d{2}$/.test(ym)) return 'Lainnya';
    const d = new Date(`${ym}-01T00:00:00`);
    if (Number.isNaN(d.getTime())) return ym;
    return new Intl.DateTimeFormat('id-ID', {
      month: style === 'long' ? 'long' : 'short',
      year: style === 'shortNoYear' ? undefined : 'numeric',
    }).format(d);
  }

  function groupCategoryLabel(category) {
    const raw = String(category || 'Lainnya').trim() || 'Lainnya';
    const match = raw.match(/^(Pengeluaran historis|Pemasukan historis)\s*·\s*.+$/i);
    if (match) return match[1];
    return raw;
  }

  function availableMonths(transactions) {
    const set = new Set();
    for (const tx of transactions || []) {
      const m = monthKey(tx.date);
      if (m) set.add(m);
    }
    return [...set].sort((a, b) => b.localeCompare(a));
  }

  function groupCategories(transactions, type, groupHistorical) {
    const map = new Map();
    let total = 0;
    for (const tx of transactions) {
      if (tx.type !== type) continue;
      const amt = Number(tx.amount) || 0;
      const label = groupHistorical ? groupCategoryLabel(tx.category) : (tx.category || 'Lainnya');
      const entry = map.get(label) || { label, amount: 0, count: 0 };
      entry.amount += amt;
      entry.count += 1;
      map.set(label, entry);
      total += amt;
    }
    const items = [...map.values()]
      .sort((a, b) => b.amount - a.amount)
      .map((item) => ({
        ...item,
        percent: total > 0 ? (item.amount / total) * 100 : 0,
      }));
    return { items, total };
  }

  function computeAnalytics(transactions, openingBalance, opts) {
    const options = opts || {};
    const period = options.period || 'all';
    const groupHistorical = options.groupHistorical !== false;
    const allTx = Array.isArray(transactions) ? transactions : [];
    const opening = Number(openingBalance) || 0;

    // Build full monthly ledger first so running balances remain accurate for any period slice.
    const monthMap = new Map();
    for (const tx of allTx) {
      const m = monthKey(tx.date) || 'unknown';
      const entry = monthMap.get(m) || { month: m, income: 0, expense: 0, count: 0 };
      const amt = Number(tx.amount) || 0;
      if (tx.type === 'income') entry.income += amt;
      else entry.expense += amt;
      entry.count += 1;
      monthMap.set(m, entry);
    }

    const sortedMonths = [...monthMap.keys()].sort((a, b) => {
      if (a === 'unknown') return 1;
      if (b === 'unknown') return -1;
      return a.localeCompare(b);
    });

    let running = opening;
    const allMonthly = sortedMonths.map((m) => {
      const row = monthMap.get(m);
      const net = row.income - row.expense;
      running += net;
      return {
        month: m,
        label: m === 'unknown' ? 'Tanpa tgl' : monthLabel(m),
        shortLabel: m === 'unknown' ? '?' : monthLabel(m, 'shortNoYear'),
        income: row.income,
        expense: row.expense,
        net,
        count: row.count,
        endBalance: running,
      };
    });

    let selectedMonths = allMonthly;
    let periodTx = allTx;
    if (/^\d{4}-\d{2}$/.test(period)) {
      selectedMonths = allMonthly.filter((m) => m.month === period);
      periodTx = allTx.filter((tx) => monthKey(tx.date) === period);
    } else if (/^(3|6|12)m$/.test(period)) {
      const count = Number(period.slice(0, -1));
      const dated = allMonthly.filter((m) => m.month !== 'unknown');
      selectedMonths = dated.slice(-count);
      const allowed = new Set(selectedMonths.map((m) => m.month));
      periodTx = allTx.filter((tx) => allowed.has(monthKey(tx.date)));
    }

    const income = periodTx.reduce((s, tx) => s + (tx.type === 'income' ? Number(tx.amount) || 0 : 0), 0);
    const expense = periodTx.reduce((s, tx) => s + (tx.type === 'expense' ? Number(tx.amount) || 0 : 0), 0);
    const net = income - expense;
    const savingsRate = income > 0 ? Math.round((net / income) * 100) : null;

    return {
      monthly: selectedMonths,
      allMonthly,
      expenseCategories: groupCategories(periodTx, 'expense', groupHistorical),
      incomeCategories: groupCategories(periodTx, 'income', groupHistorical),
      totals: {
        income,
        expense,
        net,
        savingsRate,
        count: periodTx.length,
      },
    };
  }

  function renderCashflowChart(container, series) {
    if (!container) return;
    if (!series || !series.length) {
      container.innerHTML = '<div class="chart-empty">Belum ada data arus kas pada periode ini.</div>';
      return;
    }
    const width = 640;
    const height = 240;
    const pad = { top: 18, right: 16, bottom: 38, left: 62 };
    const innerW = width - pad.left - pad.right;
    const innerH = height - pad.top - pad.bottom;
    const maxVal = Math.max(...series.map((d) => Math.max(d.income, d.expense)), 1);
    const niceMax = maxVal * 1.12;
    const ticks = [0, 0.25, 0.5, 0.75, 1];

    const gridLines = ticks.map((t) => {
      const y = pad.top + innerH - t * innerH;
      const val = niceMax * t;
      return `
        <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" stroke="#e8eeeb" stroke-width="1"/>
        <text x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#76817d" font-size="10.5" font-family="DM Sans, sans-serif">${esc(compactRupiah(val))}</text>`;
    }).join('');

    const slotW = innerW / series.length;
    const barGap = Math.max(2, Math.min(6, slotW * 0.08));
    const barW = Math.max(6, Math.min(26, (slotW * 0.62 - barGap) / 2));
    const groupW = barW * 2 + barGap;
    const showYear = series.length <= 6;

    const bars = series.map((d, i) => {
      const cx = pad.left + i * slotW + slotW / 2;
      const x1 = cx - groupW / 2;
      const x2 = x1 + barW + barGap;
      const hIn = (d.income / niceMax) * innerH;
      const hOut = (d.expense / niceMax) * innerH;
      const yIn = pad.top + innerH - hIn;
      const yOut = pad.top + innerH - hOut;
      const xLabel = showYear ? d.label : d.shortLabel;
      const titleIn = `${d.label} · Masuk: ${rupiah(d.income)}`;
      const titleOut = `${d.label} · Keluar: ${rupiah(d.expense)}`;
      return `
        <g>
          <rect x="${x1.toFixed(1)}" y="${yIn.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(hIn, d.income > 0 ? 2 : 0).toFixed(1)}" rx="4" fill="#1e8b69">
            <title>${esc(titleIn)}</title>
          </rect>
          <rect x="${x2.toFixed(1)}" y="${yOut.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(hOut, d.expense > 0 ? 2 : 0).toFixed(1)}" rx="4" fill="#d35b62">
            <title>${esc(titleOut)}</title>
          </rect>
          <text x="${cx.toFixed(1)}" y="${height - 14}" text-anchor="middle" fill="#64706b" font-size="10.5" font-family="DM Sans, sans-serif">${esc(xLabel)}</text>
        </g>`;
    }).join('');

    container.innerHTML = `
      <div class="chart-legend-inline">
        <span><i style="background:#1e8b69"></i>Uang masuk</span>
        <span><i style="background:#d35b62"></i>Uang keluar</span>
      </div>
      <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Grafik arus kas bulanan">
        ${gridLines}
        ${bars}
      </svg>`;
  }

  function renderBalanceTrendChart(container, series) {
    if (!container) return;
    if (!series || !series.length) {
      container.innerHTML = '<div class="chart-empty">Belum ada data tren saldo pada periode ini.</div>';
      return;
    }
    const width = 640;
    const height = 220;
    const pad = { top: 20, right: 20, bottom: 36, left: 64 };
    const innerW = width - pad.left - pad.right;
    const innerH = height - pad.top - pad.bottom;

    const values = series.map((d) => d.endBalance);
    let minVal = Math.min(...values, 0);
    let maxVal = Math.max(...values, 0);
    if (minVal === maxVal) {
      maxVal = minVal + 1000;
    }
    const span = maxVal - minVal;
    minVal = minVal < 0 ? minVal - span * 0.1 : 0;
    maxVal = maxVal + span * 0.12;
    const range = maxVal - minVal || 1;
    const toY = (v) => pad.top + innerH - ((v - minVal) / range) * innerH;
    const toX = (i) => (series.length === 1 ? pad.left + innerW / 2 : pad.left + (i / (series.length - 1)) * innerW);

    const ticks = [0, 0.25, 0.5, 0.75, 1];
    const gridLines = ticks.map((t) => {
      const val = minVal + range * t;
      const y = toY(val);
      return `
        <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" stroke="#e8eeeb" stroke-width="1"/>
        <text x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" fill="#76817d" font-size="10.5" font-family="DM Sans, sans-serif">${esc(compactRupiah(val))}</text>`;
    }).join('');

    const coords = series.map((d, i) => ({ x: toX(i), y: toY(d.endBalance), d }));
    const linePath = coords.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    const baseY = toY(Math.max(minVal, 0));
    const areaPath = coords.length > 1
      ? `${linePath} L${coords[coords.length - 1].x.toFixed(1)},${baseY.toFixed(1)} L${coords[0].x.toFixed(1)},${baseY.toFixed(1)} Z`
      : '';

    const showYear = series.length <= 6;
    const dots = coords.map((p) => `
      <g>
        <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.5" fill="#fff" stroke="#1e8b69" stroke-width="2.5">
          <title>${esc(`${p.d.label} · Saldo akhir: ${rupiah(p.d.endBalance)}`)}</title>
        </circle>
        <text x="${p.x.toFixed(1)}" y="${height - 13}" text-anchor="middle" fill="#64706b" font-size="10.5" font-family="DM Sans, sans-serif">${esc(showYear ? p.d.label : p.d.shortLabel)}</text>
      </g>`).join('');

    const gradId = `balGrad_${Math.random().toString(36).slice(2, 8)}`;
    container.innerHTML = `
      <svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Grafik tren saldo">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#1e8b69" stop-opacity="0.22"/>
            <stop offset="100%" stop-color="#1e8b69" stop-opacity="0.02"/>
          </linearGradient>
        </defs>
        ${gridLines}
        ${areaPath ? `<path d="${areaPath}" fill="url(#${gradId})"/>` : ''}
        ${coords.length > 1 ? `<path d="${linePath}" fill="none" stroke="#1e8b69" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>` : ''}
        ${dots}
      </svg>`;
  }

  function renderCategoryChart(container, groupData, emptyText) {
    if (!container) return;
    const rawItems = (groupData && groupData.items) || [];
    const total = (groupData && groupData.total) || 0;
    if (!rawItems.length || total <= 0) {
      container.innerHTML = `<div class="chart-empty">${esc(emptyText || 'Belum ada data kategori pada periode ini.')}</div>`;
      return;
    }

    let items = rawItems;
    if (rawItems.length > 7) {
      const top = rawItems.slice(0, 6);
      const rest = rawItems.slice(6);
      const restAmt = rest.reduce((s, x) => s + x.amount, 0);
      const restCount = rest.reduce((s, x) => s + x.count, 0);
      items = [...top, {
        label: 'Kategori lainnya',
        amount: restAmt,
        count: restCount,
        percent: (restAmt / total) * 100,
      }];
    }

    const r = 64;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const slices = items.map((item, idx) => {
      const color = PALETTE[idx % PALETTE.length];
      const frac = item.amount / total;
      const dash = Math.max(frac * circ, 0);
      const seg = `<circle cx="90" cy="90" r="${r}" fill="none" stroke="${color}" stroke-width="26" stroke-dasharray="${dash.toFixed(2)} ${(circ - dash).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 90 90)"><title>${esc(`${item.label}: ${rupiah(item.amount)} (${item.percent.toFixed(1)}%)`)}</title></circle>`;
      offset += dash;
      return { seg, color, item };
    });

    const legendHTML = slices.map(({ color, item }) => `
      <div class="donut-legend-item">
        <span class="donut-dot" style="background:${color}"></span>
        <div class="donut-label">
          <strong>${esc(item.label)}</strong>
          <small>${item.count} transaksi · ${item.percent.toFixed(1).replace('.', ',')}%</small>
        </div>
        <span class="donut-value">${esc(rupiah(item.amount))}</span>
      </div>`).join('');

    container.innerHTML = `
      <div class="donut-layout">
        <div class="donut-wrap">
          <svg class="donut-svg" viewBox="0 0 180 180" role="img" aria-label="Diagram kategori">
            <circle cx="90" cy="90" r="${r}" fill="none" stroke="#eef2f0" stroke-width="26"/>
            ${slices.map((s) => s.seg).join('')}
          </svg>
          <div class="donut-center">
            <small>Total</small>
            <strong>${esc(compactRupiah(total))}</strong>
          </div>
        </div>
        <div class="donut-legend">${legendHTML}</div>
      </div>`;
  }

  function csvCell(value) {
    if (typeof value === 'number') return String(value);
    let text = String(value == null ? '' : value);
    if (/^[=@\t\r]/.test(text)) text = `'${text}`;
    if (/[",\n\r]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
    return text;
  }

  function buildCSV(headers, rows) {
    const lines = [headers.map(csvCell).join(',')];
    for (const row of rows) {
      lines.push(row.map(csvCell).join(','));
    }
    return '\uFEFF' + lines.join('\r\n');
  }

  function downloadCSV(filename, headers, rows) {
    const csv = buildCSV(headers, rows);
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  root.FinanceCharts = {
    PALETTE,
    compactRupiah,
    monthKey,
    monthLabel,
    groupCategoryLabel,
    availableMonths,
    computeAnalytics,
    renderCashflowChart,
    renderBalanceTrendChart,
    renderCategoryChart,
    buildCSV,
    downloadCSV,
  };
})(typeof window !== 'undefined' ? window : globalThis);
