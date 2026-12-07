import { Activity, CalendarClock, Coins, Gauge, MessageSquare } from "lucide-react";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { dateShort, num, rub, tokens } from "../lib/format";
import { useBot } from "./bot";
import { Card, Kpi, PageHead, Segmented } from "./ui";

const tip = { borderRadius: 14, border: "1px solid #e7e9f0", fontSize: 13 };

export default function Usage() {
  const { bot, system } = useBot();
  const [days, setDays] = useState(30);
  const [d, setD] = useState<any>(null);
  const [view, setView] = useState<"cost" | "tokens">("cost");
  useEffect(() => { api(`/api/admin/usage?days=${days}&bot=${bot}`).then(setD); }, [days, bot]);
  if (!d) return <div className="grid gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-28" />)}</div>;
  const used = Math.min(100, (d.today.tokens / Math.max(1, d.budget)) * 100);
  return (
    <>
      <PageHead title="Расход токенов" sub="Стоимость берётся из ответа Polza AI (поле cost_rub), поэтому совпадает со счётом до копейки">
        <Segmented value={days} onChange={setDays} items={[{ value: 7, label: "7 дней" }, { value: 30, label: "30 дней" }, { value: 90, label: "90 дней" }]} />
      </PageHead>
      <div className="stagger grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kpi icon={Coins} label={`Потрачено за ${days} дн.`} value={rub(d.totals.cost)} sub={`${tokens(d.totals.tokens)} токенов`} tone="text-orange-600 bg-orange-50" />
        <Kpi icon={MessageSquare} label="Ответов нейросети" value={num(d.totals.requests)} sub={`в среднем ${rub(d.totals.avg_cost)} за ответ`} tone="text-sky-600 bg-sky-50" />
        <Kpi icon={CalendarClock} label="Прогноз на месяц" value={rub(d.totals.month_forecast)} sub="при текущей нагрузке" tone="text-violet-600 bg-violet-50" />
        <Card className="p-4 sm:p-5">
          <span className="grid size-10 place-items-center rounded-xl bg-emerald-50 text-emerald-600"><Gauge className="size-5" /></span>
          <div className="mt-3 whitespace-nowrap text-[20px] font-extrabold tracking-tight tnum sm:text-[24px]">{tokens(d.today.tokens)}</div>
          <div className="text-[13px] font-semibold text-muted">Сегодня из {tokens(d.budget)}</div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"><div className={`h-full rounded-full ${used > 85 ? "bg-red-500" : "bg-emerald-500"}`} style={{ width: `${Math.max(1, used)}%` }} /></div>
        </Card>
      </div>

      <Card className="mt-4 min-w-0 p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-extrabold">{view === "cost" ? "Расход по дням, ₽" : "Токены по дням"}</h3>
          <Segmented value={view} onChange={setView} items={[{ value: "cost", label: "Рубли" }, { value: "tokens", label: "Токены" }]} />
        </div>
        <div className="h-[300px]">
          <ResponsiveContainer>
            {view === "cost" ? (
              <BarChart data={d.series} margin={{ left: -10, right: 4, top: 6 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => dateShort(v)} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} minTickGap={20} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
                <Tooltip labelFormatter={(v) => dateShort(String(v))} formatter={(v: any, n: any) => [rub(Number(v)), n === "cost_chat" ? "Ответы" : "Эмбеддинги"]} contentStyle={tip} />
                <Bar dataKey="cost_chat" stackId="c" fill="#f97316" />
                <Bar dataKey="cost_embed" stackId="c" fill="#fdba74" radius={[4, 4, 0, 0]} />
              </BarChart>
            ) : (
              <BarChart data={d.series} margin={{ left: 0, right: 4, top: 6 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => dateShort(v)} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} minTickGap={20} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} tickFormatter={(v) => tokens(v)} />
                <Tooltip labelFormatter={(v) => dateShort(String(v))} formatter={(v: any, n: any) => [num(Number(v)), { chat_in: "Вход (контекст)", chat_out: "Ответ", embed: "Эмбеддинги" }[n as string] ?? n]} contentStyle={tip} />
                <Bar dataKey="chat_in" stackId="t" fill="#60a5fa" />
                <Bar dataKey="chat_out" stackId="t" fill="#2563eb" />
                <Bar dataKey="embed" stackId="t" fill="#c4b5fd" radius={[4, 4, 0, 0]} />
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
      </Card>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Card className="min-w-0 overflow-hidden">
          <div className="p-5 pb-2"><h3 className="font-extrabold">По моделям</h3></div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs font-bold uppercase tracking-wide text-muted"><th className="px-5 py-2">Модель</th><th className="px-3 py-2 text-right">Запросов</th><th className="px-3 py-2 text-right">Вход</th><th className="px-3 py-2 text-right">Выход</th><th className="px-5 py-2 text-right">Сумма</th></tr></thead>
              <tbody>
                {d.models.map((m: any) => (
                  <tr key={m.kind + m.model} className="border-t border-line">
                    <td className="px-5 py-3"><div className="font-bold">{m.model}</div><div className="text-xs text-muted">{m.kind === "chat" ? "ответы" : "эмбеддинги"}</div></td>
                    <td className="px-3 py-3 text-right tnum">{num(m.requests)}</td>
                    <td className="px-3 py-3 text-right tnum">{tokens(m.tokens_in)}</td>
                    <td className="px-3 py-3 text-right tnum">{m.kind === "chat" ? tokens(m.tokens_out) : "-"}</td>
                    <td className="px-5 py-3 text-right font-extrabold tnum">{rub(m.cost)}</td>
                  </tr>
                ))}
                {d.models.length === 0 && <tr><td colSpan={5} className="px-5 py-6 text-center text-muted">Запросов к модели пока не было</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
        <Card className="p-5 text-sm">
          <div className="mb-3 flex items-center gap-2 font-extrabold"><Activity className="size-4 text-brand" /> Защита от перерасхода</div>
          <ul className="space-y-2.5 text-muted">
            <li><b className="text-ink">Дневной лимит {tokens(d.budget)} токенов.</b> После него бот отвечает без нейросети, по найденным фрагментам, и продолжает собирать заявки.</li>
            <li><b className="text-ink">{system?.limits.rate} сообщений за {Math.round((system?.limits.window ?? 600) / 60)} минут</b> с одного IP: спам-боты не съедят бюджет.</li>
            <li><b className="text-ink">В модель уходят только найденные фрагменты</b> и последние {system?.limits.history} сообщений, а не вся база знаний.</li>
            <li><b className="text-ink">Повторная загрузка файла</b> пересчитывает эмбеддинги только у изменённых фрагментов.</li>
          </ul>
        </Card>
      </div>
    </>
  );
}
