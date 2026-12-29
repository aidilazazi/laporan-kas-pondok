let report = { opening_balance: 0, summary: null, transactions: [], updated_at: null };
let filter = 'all';
let query = '';

const $ = (s) => document.querySelector(s);
const rupiah = (n) => new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(n || 0);
const esc = (s) => String(s || '').replace(/[&<>'"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;' }[c]));
const formatDate = (s) => s
  ? new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(s + 'T00:00:00'))
  : 'Tanggal tidak tersedia';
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

function renderTransactions() {
  const q = query.trim().toLowerCase();
  let list = [...(report.transactions || [])].sort((x, y) => (y.date || '').localeCompare(x.date || ''));
  if (filter !== 'all') list = list.filter((x) => x.type === filter);
  if (q) {
    list = list.filter((x) => `${x.note || ''} ${x.category || ''}`.toLowerCase().includes(q));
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

async function loadData() {
  $('#updatedLabel').textContent = 'Memuat data terbaru...';
  try {
    const res = await fetch(`./data.json?t=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error('Gagal memuat data laporan');
    report = await res.json();
    renderSummary();
    renderTransactions();
  } catch (err) {
    $('#updatedLabel').textContent = 'Gagal memuat data laporan';
    $('#balanceNote').textContent = 'Pastikan data.json tersedia di repositori.';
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
    filter = f.dataset.filter;
    document.querySelectorAll('.filter').forEach((btn) => btn.classList.toggle('active', btn === f));
    renderTransactions();
  }
});

$('#searchInput').addEventListener('input', (e) => {
  query = e.target.value;
  renderTransactions();
});

$('#refreshButton').addEventListener('click', () => loadData());

loadData();
