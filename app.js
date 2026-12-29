const Charts = window.FinanceCharts;

let report = { opening_balance: 0, summary: null, transactions: [], updated_at: null };
let analyticsPeriod = 'all';

function defaultFilters() {
  return {
    type: 'all',
    search: '',
    category: '',
    month: '',
    dateFrom: '',
    dateTo: '',
    sort: 'date-desc',
  };
}

let filters = defaultFilters();

const $ = (s) => document.querySelector(s);
const rupiah = (n) => new Intl.NumberFormat('id-ID', {
  style: 'currency',
  currency: 'IDR',
  maximumFractionDigits: 0,
}).format(Number(n) || 0);

const esc = (s) => String(s == null ? '' : s).replace(/[&<>'"]/g, (c) => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  "'": '&#039;',
  '"': '&quot;',
}[c]));

const formatDate = (s) => (s
  ? new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(`${s}T00:00:00`))
  : 'Tanggal tidak tersedia');

const formatUpdated = (iso) => {
  if (!iso) return 'Belum tersedia';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Belum tersedia';
  return new Intl.DateTimeFormat('id-ID', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(d);
};

function renderSummary() {
  const txs = report.transactions || [];
  const income = txs.filter((x) => x.type === 'income');
  const expense = txs.filter((x) => x.type === 'expense');
  const incomeTotal = report.summary ? report.summary.income : income.reduce((s, x) => s + Number(x.amount || 0), 0);
  const expenseTotal = report.summary ? report.summary.expense : expense.reduce((s, x) => s + Number(x.amount || 0), 0);
  const opening = Number(report.opening_balance || 0);
  const balance = report.summary ? report.summary.balance : opening + incomeTotal - expenseTotal;

  $('#balanceValue').textContent = rupiah(balance);
  $('#incomeValue').textContent = rupiah(incomeTotal);
  $('#expenseValue').textContent = rupiah(expenseTotal);
  $('#incomeCount').textContent = `${income.length} transaksi`;
  $('#expenseCount').textContent = `${expense.length} transaksi`;
  $('#balanceNote').textContent = txs.length
    ? `Saldo awal ${rupiah(opening)} · ${txs.length} transaksi tercatat`
    : 'Belum ada transaksi tercatat';
  $('#updatedLabel').textContent = `Terakhir diperbarui: ${formatUpdated(report.updated_at)}`;
}

function renderAnalytics() {
  const txs = report.transactions || [];
  const months = Charts.availableMonths(txs);
  const periodSel = $('#analyticsPeriod');
  if (periodSel) {
    const valid = ['all', '3m', '6m', '12m', ...months];
    if (!valid.includes(analyticsPeriod)) analyticsPeriod = 'all';
    periodSel.innerHTML = [
      '<option value="all">Semua waktu</option>',
      '<option value="3m">3 bulan terakhir</option>',
      '<option value="6m">6 bulan terakhir</option>',
      '<option value="12m">12 bulan terakhir</option>',
      ...months.map((m) => `<option value="${m}">${esc(Charts.monthLabel(m))}</option>`),
    ].join('');
    periodSel.value = analyticsPeriod;
  }

  const analytics = Charts.computeAnalytics(txs, report.opening_balance, {
    period: analyticsPeriod,
    groupHistorical: true,
  });
  Charts.renderCashflowChart($('#cashflowChart'), analytics.monthly);
  Charts.renderBalanceTrendChart($('#balanceChart'), analytics.monthly);
  Charts.renderCategoryChart($('#categoryChart'), analytics.expenseCategories, 'Belum ada pengeluaran pada periode ini.');
  const subtitle = $('#categorySubtitle');
  if (subtitle) {
    const periodText = /^\d{4}-\d{2}$/.test(analyticsPeriod)
      ? Charts.monthLabel(analyticsPeriod, 'long')
      : analyticsPeriod === 'all'
        ? 'Semua waktu'
        : `${analyticsPeriod.slice(0, -1)} bulan terakhir`;
    subtitle.textContent = `${periodText} · Total keluar ${rupiah(analytics.totals.expense)}`;
  }
}

function renderFilterOptions() {
  const txs = report.transactions || [];
  const catSel = $('#categoryFilter');
  const monthSel = $('#monthFilter');
  if (catSel) {
    const cats = [...new Set(txs.map((t) => t.category || 'Lainnya'))].sort((a, b) => a.localeCompare(b, 'id'));
    if (filters.category && !cats.includes(filters.category)) filters.category = '';
    catSel.innerHTML = '<option value="">Semua kategori</option>' +
      cats.map((c) => `<option value="${esc(c)}" ${c === filters.category ? 'selected' : ''}>${esc(c)}</option>`).join('');
  }
  if (monthSel) {
    const months = Charts.availableMonths(txs);
    if (filters.month && !months.includes(filters.month)) filters.month = '';
    monthSel.innerHTML = '<option value="">Semua waktu</option>' +
      months.map((m) => `<option value="${m}" ${m === filters.month ? 'selected' : ''}>${esc(Charts.monthLabel(m))}</option>`).join('');
  }
  const searchEl = $('#searchInput');
  if (searchEl && searchEl.value !== filters.search) searchEl.value = filters.search;
  const fromEl = $('#dateFrom');
  if (fromEl && fromEl.value !== filters.dateFrom) fromEl.value = filters.dateFrom;
  const toEl = $('#dateTo');
  if (toEl && toEl.value !== filters.dateTo) toEl.value = filters.dateTo;
  const sortEl = $('#sortFilter');
  if (sortEl && sortEl.value !== filters.sort) sortEl.value = filters.sort;
  document.querySelectorAll('.filter').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.filter === filters.type);
  });
}

function getFilteredTransactions() {
  const q = filters.search.trim().toLowerCase();
  const list = (report.transactions || []).filter((x) => {
    if (filters.type !== 'all' && x.type !== filters.type) return false;
    if (filters.category && (x.category || 'Lainnya') !== filters.category) return false;
    if (filters.month && Charts.monthKey(x.date) !== filters.month) return false;
    if (filters.dateFrom && (!x.date || x.date < filters.dateFrom)) return false;
    if (filters.dateTo && (!x.date || x.date > filters.dateTo)) return false;
    if (q && !`${x.note || ''} ${x.category || ''}`.toLowerCase().includes(q)) return false;
    return true;
  });

  list.sort((a, b) => {
    if (filters.sort === 'date-asc') return (a.date || '').localeCompare(b.date || '');
    if (filters.sort === 'amount-desc') return (Number(b.amount) || 0) - (Number(a.amount) || 0);
    if (filters.sort === 'amount-asc') return (Number(a.amount) || 0) - (Number(b.amount) || 0);
    return (b.date || '').localeCompare(a.date || '');
  });
  return list;
}

function renderTransactions() {
  renderFilterOptions();
  const list = getFilteredTransactions();
  const sumIn = list.reduce((s, x) => s + (x.type === 'income' ? Number(x.amount) || 0 : 0), 0);
  const sumOut = list.reduce((s, x) => s + (x.type === 'expense' ? Number(x.amount) || 0 : 0), 0);
  const net = sumIn - sumOut;

  const summaryEl = $('#filterSummary');
  if (summaryEl) {
    summaryEl.innerHTML = `
      <span>Menampilkan <strong>${list.length}</strong> transaksi</span>
      <span class="sum-in">Masuk: <strong>${rupiah(sumIn)}</strong></span>
      <span class="sum-out">Keluar: <strong>${rupiah(sumOut)}</strong></span>
      <span>Selisih: <strong>${net >= 0 ? '+' : '−'} ${rupiah(Math.abs(net))}</strong></span>`;
  }

  $('#transactionTable').innerHTML = list.length
    ? list.map((x) => `
      <tr>
        <td class="col-date">${formatDate(x.date)}</td>
        <td class="col-note"><strong>${esc(x.note)}</strong></td>
        <td class="col-category"><span class="category-chip">${esc(x.category)}</span></td>
        <td class="col-amount align-right"><span class="amount ${x.type === 'income' ? 'income' : 'expense'}">${x.type === 'income' ? '+' : '−'} ${rupiah(x.amount)}</span></td>
      </tr>`).join('')
    : '<tr class="empty-row"><td colspan="4"><div class="empty">Tidak ada transaksi yang cocok.</div></td></tr>';
}

function exportCSV() {
  const list = getFilteredTransactions();
  if (!list.length) return;
  const headers = ['Tanggal', 'Jenis', 'Keterangan', 'Kategori', 'Nominal'];
  const rows = list.map((x) => [
    x.date || '',
    x.type === 'income' ? 'Masuk' : 'Keluar',
    x.note || '',
    x.category || '',
    Number(x.amount) || 0,
  ]);
  const today = new Date().toISOString().slice(0, 10);
  Charts.downloadCSV(`laporan-kas-pondok-${today}.csv`, headers, rows);
}

async function loadData() {
  $('#updatedLabel').textContent = 'Memuat data terbaru...';
  try {
    const res = await fetch(`./data.json?t=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error('Gagal memuat data laporan');
    report = await res.json();
    renderSummary();
    renderAnalytics();
    renderTransactions();
  } catch {
    $('#updatedLabel').textContent = 'Gagal memuat data laporan';
    $('#balanceNote').textContent = 'Pastikan data.json tersedia di repositori.';
    $('#cashflowChart').innerHTML = '<div class="chart-empty">Grafik belum dapat dimuat.</div>';
    $('#balanceChart').innerHTML = '<div class="chart-empty">Grafik belum dapat dimuat.</div>';
    $('#categoryChart').innerHTML = '<div class="chart-empty">Grafik belum dapat dimuat.</div>';
    $('#transactionTable').innerHTML = '<tr class="empty-row"><td colspan="4"><div class="empty">Data kas belum dapat dimuat. Silakan coba muat ulang.</div></td></tr>';
  }
}

$('#todayLabel').textContent = new Intl.DateTimeFormat('id-ID', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
}).format(new Date());

document.addEventListener('click', (e) => {
  const f = e.target.closest('[data-filter]');
  if (f) {
    filters.type = f.dataset.filter;
    renderTransactions();
  }
});

$('#searchInput')?.addEventListener('input', (e) => {
  filters.search = e.target.value;
  renderTransactions();
});

document.addEventListener('change', (e) => {
  if (e.target.id === 'analyticsPeriod') {
    analyticsPeriod = e.target.value;
    renderAnalytics();
  } else if (e.target.id === 'categoryFilter') {
    filters.category = e.target.value;
    renderTransactions();
  } else if (e.target.id === 'monthFilter') {
    filters.month = e.target.value;
    if (filters.month) {
      filters.dateFrom = '';
      filters.dateTo = '';
    }
    renderTransactions();
  } else if (e.target.id === 'sortFilter') {
    filters.sort = e.target.value;
    renderTransactions();
  } else if (e.target.id === 'dateFrom') {
    filters.dateFrom = e.target.value;
    if (filters.dateFrom) filters.month = '';
    renderTransactions();
  } else if (e.target.id === 'dateTo') {
    filters.dateTo = e.target.value;
    if (filters.dateTo) filters.month = '';
    renderTransactions();
  }
});

$('#resetFilters')?.addEventListener('click', () => {
  filters = defaultFilters();
  renderTransactions();
});

$('#exportCsvButton')?.addEventListener('click', () => exportCSV());
$('#refreshButton')?.addEventListener('click', () => loadData());

loadData();
