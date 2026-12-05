"use strict";

const $ = (id) => document.getElementById(id);
const MINUS = "−";
// "2027" → "2027", "since2025" → "Since 2025". The server decides which tabs exist (last year, this year, since 2025).
const periodLabel = (p) => (p.startsWith("since") ? `Since ${p.slice(5)}` : p);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const SOURCE_LABEL = {
  snapshot: "current balances", perf: "performance history", transfers: "deposits and withdrawals",
  interest: "margin interest", dividends: "dividends", trades: "order history",
};

// ---------- formatting: explicit signs so color is never the only cue ----------
const usd = (x, cents) => Math.abs(x).toLocaleString("en-US", {
  style: "currency", currency: "USD",
  minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0,
});
const money = (x, { signed = false, cents = false } = {}) => {
  if (x === null || x === undefined) return "—";
  const c = cents;
  if (!signed) return (x < 0 ? MINUS : "") + usd(x, c);
  return (x > 0 ? "+" : x < 0 ? MINUS : "") + usd(x, c);
};
const pct = (x) => (x === null || x === undefined) ? "" :
  `${x > 0 ? "+" : x < 0 ? MINUS : ""}${Math.abs(x).toFixed(2)}%`;
const tone = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "zero");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const monthName = (ym) => { const [y, m] = ym.split("-"); return `${MONTHS[+m - 1]} ${y}`; };

// ---------- state ----------
const params = new URLSearchParams(location.search);
let period = params.get("period");        // null → the server's default, the current year

// Tabs come from the server, so a new year appears on Jan 1 without a code change.
function renderTabs(periods, current) {
  const fs = $("periods");
  const have = [...fs.querySelectorAll('input[name="period"]')].map((r) => r.value).join();
  if (have !== periods.join()) {
    fs.querySelectorAll("label").forEach((l) => l.remove());
    for (const p of periods) {
      fs.insertAdjacentHTML("beforeend",
        `<label><input type="radio" name="period" value="${esc(p)}"><span>${esc(periodLabel(p))}</span></label>`);
    }
    fs.querySelectorAll('input[name="period"]').forEach((r) => r.addEventListener("change", () => {
      period = r.value;
      history.replaceState(null, "", `?period=${period}`);
      load(false);
    }));
  }
  fs.querySelectorAll('input[name="period"]').forEach((r) => { r.checked = r.value === current; });
}
$("refresh").addEventListener("click", () => load(true));

let inflight = 0;
async function load(refresh) {
  const ticket = ++inflight;
  const btn = $("refresh");
  btn.disabled = true;
  btn.textContent = "Refreshing…";
  try {
    const q = (p) => `/api/summary?${p ? `period=${encodeURIComponent(p)}&` : ""}refresh=${refresh ? 1 : 0}`;
    let res = await fetch(q(period));
    if (res.status === 400 && period) {    // an old link to a year that's no longer a tab
      period = null;
      history.replaceState(null, "", location.pathname);
      res = await fetch(q(null));
    }
    if (!res.ok) throw new Error(`Server responded ${res.status}`);
    const d = await res.json();
    if (ticket !== inflight) return;          // a newer request superseded this one
    render(d);
  } catch (e) {
    if (ticket !== inflight) return;
    const s = $("status");
    s.hidden = false;
    s.className = "status error";
    s.textContent = `Couldn't reach the ledger server (${e.message}). Check that ./run.sh is running, then select Refresh.`;
  } finally {
    if (ticket === inflight) { btn.disabled = false; btn.textContent = "Refresh"; }
  }
}

function errNote(names, consequence) {
  return `<p class="err">Couldn't load ${names.map((n) => SOURCE_LABEL[n]).join(" and ")} from Robinhood. ${consequence} Select Refresh to try again.</p>`;
}

// ---------- render ----------
function render(d) {
  period = d.period;
  renderTabs(d.periods, d.period);
  const label = periodLabel(d.period);
  const errs = d.errors || {};
  const failed = (...names) => names.filter((n) => errs[n]);
  const s = $("status");
  s.hidden = true;
  s.className = "status";
  const t = new Date(d.as_of);
  $("asof").textContent = `Updated ${t.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;

  renderToday(d.snapshot, failed("snapshot"));
  renderThesis(d, label, failed("perf", "transfers", "snapshot"));
  renderGrowth(d.growth, failed("perf", "transfers", "snapshot", "trades", "dividends", "interest"));
  renderMoney(d.money_in, d.growth, label, failed("transfers"));
  renderRealized(d, label, failed("trades", "dividends"));
  renderMargin(d, label, failed("interest", "trades", "dividends"));
  renderMonthly(d.monthly, failed("transfers", "trades", "dividends", "interest"));
  renderRealizedNote(d.official_through);
  $("notes").hidden = false;
}

function renderRealizedNote(through) {
  const fifo = "matched first-in, first-out from your order history, which can differ from Robinhood when you sell specific lots or options are assigned";
  if (!through) {
    $("realized-note").innerHTML = `<strong>Realized is an estimate.</strong> Trades are ${fifo}. Ask Claude to sync your ledger to use Robinhood's exact figures.`;
    return;
  }
  const day = new Date(`${through}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  $("realized-note").innerHTML = `<strong>Realized matches Robinhood through ${esc(day)}.</strong> ` +
    `Trades after that are ${fifo}, until the next sync. Dividends and interest are added separately.`;
}

function renderToday(snap, failed) {
  const el = $("today");
  el.hidden = false;
  if (!snap) { el.innerHTML = errNote(failed, "Portfolio value and margin are unavailable."); return; }
  el.innerHTML = `
    <span>Portfolio value<b>${money(snap.equity)}</b></span>
    <span>Today<b class="${tone(snap.day_change)}">${money(snap.day_change, { signed: true })} ${pct(snap.day_change_pct)}</b></span>
    <span>Margin in use<b>${money(snap.margin_used)}</b></span>`;
}

function renderThesis(d, label, failed) {
  const el = $("thesis");
  el.hidden = false;
  const g = d.growth;
  const current = d.is_current;
  $("thesis-h").textContent = d.period === "since2025" ? "Since January 1, 2025"
    : current ? `${label} so far` : `${label}, full year`;
  if (!g) {
    $("equation").innerHTML = errNote(failed.length ? failed : ["perf"],
      "Growth is hidden so deposits can't be mistaken for gains.");
    $("split").innerHTML = ""; $("split").hidden = true; $("story").textContent = ""; $("figures").innerHTML = "";
    return;
  }
  const up = g.total >= 0;
  const endLabel = current ? "portfolio today" : `portfolio on Dec 31, ${d.period}`;
  $("equation").innerHTML = `
    <div class="term"><span class="n">${money(g.end_value)}</span><span class="l">${endLabel}</span></div>
    <div class="term money"><span class="n"><span class="op" aria-hidden="true">=</span>${money(g.capital_base)}</span><span class="l">money put in</span></div>
    <div class="term ${up ? "gain" : "loss"}"><span class="n"><span class="op" aria-hidden="true">${up ? "+" : MINUS}</span>${money(Math.abs(g.total))}</span>
      <span class="l">${up ? "growth" : "loss"} · ${pct(g.total_pct)}</span></div>`;

  // one bar, drawn at the scale of the larger of (money in, portfolio)
  const split = $("split");
  split.hidden = false;
  const scale = Math.max(g.capital_base, g.end_value, 1);
  const w = (x) => `${Math.max(0, (x / scale) * 100).toFixed(2)}%`;
  split.innerHTML = up
    ? `<i class="seg-in" style="width:${w(g.capital_base)}"></i><i class="seg-gain" style="left:${w(g.capital_base)};width:${w(g.total)}"></i>`
    : `<i class="seg-in" style="width:${w(g.end_value)}"></i><i class="seg-loss" style="left:${w(g.end_value)};width:${w(-g.total)}"></i>`;
  split.setAttribute("aria-label",
    `${money(g.capital_base)} put in; ${up ? "grown" : "shrunk"} by ${money(Math.abs(g.total))} to ${money(g.end_value)}.`);

  renderFigures(g);

  const startWord = d.period === "since2025" ? "January 1, 2025" : `January 1, ${d.period}`;
  const empty = Math.abs(g.start_value) < 500;
  const startTxt = empty
    ? `Your account was close to empty on ${startWord}, and you`
    : `You started with ${money(g.start_value)}`;
  const net = d.money_in ? d.money_in.net : g.capital_base - g.start_value;
  $("story").textContent =
    `${startTxt}${empty ? "" : " and"} added ${money(net)}${empty ? "" : " more"}, so ${money(g.capital_base)} is your own money. ` +
    `${current ? "Today the portfolio is" : "It ended the year at"} ${money(g.end_value)}: ` +
    `${money(Math.abs(g.total))} ${up ? "more" : "less"} than what you put in.`;
}

// Total growth and realized side by side; on Since 2025, each also gets its average per year
function renderFigures(g) {
  const a = g.annual;
  const fig = (k, note, x, xPct, perYear, perYearPct) => `<div class="fig">
    <div class="k">${k}</div>
    <div class="v ${tone(x)}">${money(x, { signed: true })}<span class="p">${pct(xPct)}</span></div>
    <div class="note">${note}</div>
    ${a ? `<div class="avg">Average per year <b class="${tone(perYear)}">${money(perYear, { signed: true })}</b>` +
          `${perYearPct === null ? "" : ` · <b class="${tone(perYearPct)}">${pct(perYearPct)}</b> a year`}</div>` : ""}
  </div>`;
  const realizedFig = g.net_realized === null ? "" :
    fig("Realized, after margin interest", "Locked in from closed trades and dividends, minus margin interest",
        g.net_realized, g.net_realized_pct, a && a.net_realized_per_year, a && a.net_realized_pct);
  $("figures").innerHTML =
    fig("Total growth", "Realized plus the paper change on positions you still hold",
        g.total, g.total_pct, a && a.total_per_year, a && a.total_pct) + realizedFig;
}

function cell(k, v, p, cls = "", lead = false) {
  return `<div class="cell${lead ? " lead" : ""}"><div class="k">${k}</div>
    <div class="v ${cls}">${v}</div>${p ? `<div class="p">${p}</div>` : ""}</div>`;
}

function renderGrowth(g, failed) {
  const el = $("growth");
  el.hidden = false;
  if (!g) { $("growth-cells").innerHTML = errNote(failed.length ? failed : ["perf"], "Growth can't be calculated."); return; }
  const parts = g.net_realized === null
    ? `<div>${errNote(failed, "The realized vs unrealized split is unavailable.")}</div>`
    : cell("Realized, after margin interest", money(g.net_realized, { signed: true }), `${pct(g.net_realized_pct)} of money put in`, tone(g.net_realized)) +
      cell("Unrealized and other", money(g.unrealized, { signed: true }), `${pct(g.unrealized_pct)} of money put in`, tone(g.unrealized));
  $("growth-cells").innerHTML =
    cell("Total growth", money(g.total, { signed: true }), `${pct(g.total_pct)} of money put in`, tone(g.total), true) + parts;
}

function renderMoney(m, g, label, failed) {
  const el = $("money");
  el.hidden = false;
  if (!m) { $("money-cells").innerHTML = errNote(failed, "Deposit totals are unavailable."); return; }
  $("money-cells").innerHTML =
    (g ? cell("Starting balance", money(g.start_value), Math.abs(g.start_value) < 500 ? "effectively empty" : "") : "") +
    cell("Deposits", money(m.deposits)) +
    cell("Withdrawals", money(m.withdrawals)) +
    cell("Net deposits", money(m.net), g ? `${money(g.capital_base)} total with starting balance` : "");
}

function row(k, v, p = "", cls = "", rowCls = "") {
  return `<div class="${rowCls}"><dt>${k}</dt><dd class="${cls}">${v}</dd><dd class="pc">${p}</dd></div>`;
}

function renderRealized(d, label, failed) {
  const el = $("realized");
  el.hidden = false;
  const r = d.realized;
  if (!r) { $("realized-rows").innerHTML = errNote(failed, "Realized profit is unavailable."); return; }
  const sv = (x) => money(x, { signed: true });
  const total = d.period === "since2025" ? "Since 2025" : d.is_current ? "Year to date" : `All of ${d.period}`;
  $("realized-rows").innerHTML =
    (d.is_current ? row("This week", sv(r.week), pct(r.week_pct), tone(r.week)) +
                    row("This month", sv(r.month), pct(r.month_pct), tone(r.month)) : "") +
    row(total, sv(r.total), pct(r.total_pct), tone(r.total), "total") +
    row("Trades", sv(r.trades), "", tone(r.trades), "sub") +
    row("Dividends and interest", sv(r.dividends), "", tone(r.dividends), "sub");
}

function renderMargin(d, label, failed) {
  const el = $("margin");
  el.hidden = false;
  const i = d.interest, n = d.net_realized, snap = d.snapshot;
  const total = d.period === "since2025" ? "since 2025" : d.is_current ? "year to date" : `in ${d.period}`;
  let html = snap ? row("Margin in use", money(snap.margin_used)) : "";
  if (!i) { $("margin-rows").innerHTML = html + errNote(failed, "Margin interest is unavailable."); return; }
  if (d.is_current) {
    html += row("Interest this month", money(i.month));
    if (snap && snap.interest_accruing !== null) html += row("Accruing, billed mid-month", money(snap.interest_accruing), "", "", "sub");
  }
  html += row(`Interest ${total}`, money(i.total));
  if (n) {
    if (d.is_current) html += row("Net realized this month", money(n.month, { signed: true }), pct(n.month_pct), tone(n.month), "total");
    html += row(`Net realized ${total}`, money(n.total, { signed: true }), pct(n.total_pct), tone(n.total), "total");
  }
  $("margin-rows").innerHTML = html;
}

function renderMonthly(rows, failed) {
  const el = $("monthly");
  el.hidden = false;
  const td = (x, signed = true) => `<td class="${x === 0 ? "zero" : signed ? tone(x) : ""}">${money(x, { signed })}</td>`;
  const body = [...rows].reverse().map((r) => `<tr><td>${esc(monthName(r.month))}</td>
    ${td(r.net_deposits, false)}${td(r.realized)}${td(r.interest, false)}${td(r.net_realized)}</tr>`).join("");
  const sum = (k) => rows.reduce((a, r) => a + r[k], 0);
  $("monthly-body").innerHTML = body;
  $("monthly-foot").innerHTML = `<tr><td>Total</td>${td(sum("net_deposits"), false)}${td(sum("realized"))}${td(sum("interest"), false)}${td(sum("net_realized"))}</tr>`;
  const prev = el.querySelector(".err");
  if (prev) prev.remove();
  if (failed.length) el.insertAdjacentHTML("beforeend", errNote(failed, "Some columns show zero where data is missing."));
}

load(false);
