// 🌦️ Seasonal picks and the weekly family report, on the Dashboard.
// - SeasonCard: dishes for today's season and weather (kitchen/api.py -> season_view): winter warmers, summer coolers,
//   pakodas when it rains in the family's city. With a city it always shows today's weather, even on an ordinary day
//   with no dishes to suggest. Hidden when there's neither, or the family switched seasonal picks off (Settings).
// - WeeklyReport: the last 7 days at the table (kitchen/report.py): leafy greens, vegetables and protein, sweets, fried
//   food and repeats, with a tip for next week, to share on the family's WhatsApp group.
import React from 'react';
import { go, useBrain, whatsappLink } from './lib.js';
import { t, monthName } from './i18n.js';
import { DishPhoto } from './ui.jsx';

export function SeasonCard({ ctx }) {
  const { family, findRecipe, prefs } = ctx;
  const on = prefs.seasonal !== false;
  const { data } = useBrain('season', family, on);
  const picks = (data?.picks || []).map(p => ({ ...p, recipe: findRecipe(p.id) })).filter(p => p.recipe);
  if (!on || !data?.title || (!picks.length && !data.weather)) return null;
  return (
    <section className="card season-card">
      <h3>{data.title}</h3>
      {data.weather && <p className={picks.length ? 'muted small' : 'season-weather'}>{data.weather.icon} {data.city ? `${t(data.city)}: ` : ''}{data.weather.text}</p>}
      {picks.length > 0 && (
        <div className="season-picks">
          {picks.map(p => (
            <button key={p.id} className="season-pick" onClick={() => go('recipe/' + p.id)}>
              <DishPhoto recipe={p.recipe} className="mini" />
              <span><b>{p.recipe.name}</b><small className="muted">{p.why}</small></span>
            </button>
          ))}
        </div>
      )}
      {data.weather && ctx.catalog.weatherCredit && (
        <p className="muted small"><a href={ctx.catalog.weatherCredit.url} target="_blank" rel="noreferrer">{t(ctx.catalog.weatherCredit.text)}</a></p>
      )}
    </section>
  );
}

const ROWS = [['greens', 'Leafy greens', '🥬'], ['veg', 'Vegetables', '🥕'], ['protein', 'Protein', '🫘'], ['wholegrain', 'Whole grains', '🌾'], ['fruit', 'Fruit', '🍌']];
const shortDate = key => { const d = new Date(key + 'T12:00:00'); return `${d.getDate()} ${monthName(d.getMonth(), 'short')}`; };

export function WeeklyReport({ ctx }) {
  const { family, plan } = ctx;
  const { data } = useBrain('report', { ...family, plan });
  const r = data?.report;
  if (!data) return null;
  if (!r) {
    return (
      <section className="card report-card">
        <h3>{t("🥗 Your family's week")}</h3>
        <p className="muted">{t("Log or plan a few more meals and your weekly report shows up here: greens, protein, sweets and repeats, ready to share.")}</p>
      </section>
    );
  }
  const dates = t("{from} to {to}", { from: shortDate(r.from), to: shortDate(r.to) });
  const message = [t("🥗 *Our week at the table* ({dates})", { dates }), ...r.text, '', t("From Ballava, our family kitchen app")].join('\n');
  return (
    <section className="card report-card span-2">
      <div className="row between">
        <h3>{t("🥗 Your family's week")}</h3>
        <span className="muted small">{dates}</span>
      </div>
      {r.good && <p className="note good">{t("A well-balanced week. Keep it up!")}</p>}
      <div className="report-rows">
        {ROWS.map(([id, label, icon]) => {
          const goal = r.goal[id];
          const low = goal && r.days[id] < goal;
          return (
            <div key={id} className="report-row">
              <span>{icon} {t(label)}</span>
              <span className="report-bar" aria-hidden="true">{Array.from({ length: 7 }, (_, i) => <i key={i} className={i < r.days[id] ? (low ? 'on low' : 'on') : ''} />)}</span>
              <b className={low ? 'warn-text' : ''}>{t("{n} of 7 days", { n: r.days[id] })}</b>
            </div>
          );
        })}
      </div>
      <p className="small">{t("🍬 Sweets: {sweets} · 🍟 Fried: {fried}", { sweets: r.sweets, fried: r.fried })}
        {r.repeats.map(x => <span key={x.name}> · {t("🔁 {dish}: {n} times", { dish: x.name, n: x.times })}</span>)}</p>
      {r.tips.map(tip => <p key={tip} className="small report-tip">👉 {tip}</p>)}
      <p className="muted small">{r.planned > 0 ? t("From {n} meals; {planned} of them were planned but not logged.", { n: r.meals, planned: r.planned }) : t("From {n} meals in your food diary.", { n: r.meals })}
        {' '}{t("One serving per dish: a guide, not a medical report.")}</p>
      <div className="row">
        <a className="btn whatsapp" href={whatsappLink(message)} target="_blank" rel="noreferrer">{t("Share on WhatsApp")}</a>
        <button className="btn link sm" onClick={() => go('plan')}>{t("Plan next week →")}</button>
      </div>
    </section>
  );
}
