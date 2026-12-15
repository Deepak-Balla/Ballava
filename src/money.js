// ₹ amounts and the family's grocery spending (the 'spending' family data: {id, date, amount, what, kind, from, items}).
import { t } from './i18n.js';

const WHOLE = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const PAISE = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2 });
/** 1234.5 -> '₹1,234.50', 15000 -> '₹15,000' (Indian grouping: ₹1,20,000). */
export function rupees(n) {
  const v = Math.round((Number(n) || 0) * 100) / 100;
  return (Number.isInteger(v) ? WHOLE : PAISE).format(v);
}

/** A typed amount ('1,250', '₹ 99.5') as a number, or 0 when it isn't one. */
export function amountTyped(text) {
  const n = Number(String(text || '').replace(/[₹,\s]/g, ''));
  return Number.isFinite(n) && n > 0 && n < 10000000 ? Math.round(n * 100) / 100 : 0;
}

// What it was spent on. Ids are kept in the data; the words show in the app's language.
export const KINDS = [
  ['groceries', '🛒', 'Groceries'], ['vegetables', '🥬', 'Vegetables & fruit'], ['dairy', '🥛', 'Milk & dairy'],
  ['meat', '🍗', 'Meat & fish'], ['other', '🧾', 'Other'],
];
export const kindOf = id => KINDS.find(k => k[0] === id) || KINDS[0];
export const kindLabel = id => { const [, icon, label] = kindOf(id); return `${icon} ${t(label)}`; };

/** '2026-12' for a 'YYYY-MM-DD' day. */
export const monthOf = day => String(day || '').slice(0, 7);
export const monthTotal = (spending, month) => spending.filter(s => monthOf(s.date) === month).reduce((sum, s) => sum + (Number(s.amount) || 0), 0);
export function shiftMonth(month, by) {
  const [y, m] = month.split('-').map(Number);
  const d = new Date(y, m - 1 + by, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}
