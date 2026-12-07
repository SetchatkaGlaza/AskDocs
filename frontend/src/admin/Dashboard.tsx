import { AlertCircle, ArrowRight, BookOpen, CheckCircle2, FlaskConical, Inbox, MessagesSquare, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { ago, dateShort, delta, num, rub } from "../lib/format";
import { useBot } from "./bot";
import { Card, Kpi, PageHead, Segmented } from "./ui";

const tip = { borderRadius: 14, border: "1px solid #e7e9f0", fontSize: 13 };

export default function Dashboard() {
  const { bot, system } = useBot();
  const [days, setDays] = useState(30);
  const [d, setD] = useState<any>(null);
  useEffect(() => { api(`/api/admin/overview?days=${days}&bot=${bot}`).then(setD); }, [days, bot]);
  if (!d) return <div className="grid gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-28" />)}</div>;
  const k = d.kpi;
  return (
    <>
      <PageHead title="Сводка" sub={`База знаний: ${d.kb.documents} док. · ${d.kb.chunks} фрагментов · данные за ${days} дн.`}>
        <Segmented value={days} onChange={setDays} items={[{ value: 7, label: "7 дней" }, { value: 30, label: "30 дней" }, { value: 90, label: "90 дней" }]} />
      </PageHead>
      {system?.needs_reindex && (
        <Link to="/admin/knowledge" className="mb-4 flex items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm font-semibold text-amber-800">
          <AlertCircle className="size-5 flex-none" /> Модель эмбеддингов изменилась: переиндексируйте базу знаний, чтобы поиск работал по новой модели. <ArrowRight className="ml-auto size-4" />
        </Link>
      )}
      <div className="stagger grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        <Kpi icon={MessagesSquare} label="Диалогов" value={num(k.dialogs)} sub={`${num(k.questions)} вопросов`} tone="text-sky-600 bg-sky-50" d={delta(k.dialogs, k.dialogs_prev)} />
        <Kpi icon={CheckCircle2} label="Ответил сам" value={`${num(k.answer_rate, 1)}%`} sub="остальное передал менеджеру" tone="text-emerald-600 bg-emerald-50" />
        <Kpi icon={Inbox} label="Заявок из чата" value={num(k.leads)} sub={`ИИ ${d.lead_sources.ai} · форма ${d.lead_sources.form}`} tone="text-indigo-600 bg-indigo-50" d={delta(k.leads, k.leads_prev)} />
        <Kpi icon={ArrowRight} label="Диалог → заявка" value={`${num(k.conversion, 1)}%`} sub="доля диалогов с контактом" tone="text-violet-600 bg-violet-50" />
        <Kpi icon={Wallet} label="Расход на ИИ" value={rub(k.cost)} sub={k.leads ? `${rub(k.cost_per_lead)} на одну заявку` : "заявок пока нет"} tone="text-orange-600 bg-orange-50" />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Card className="min-w-0 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-extrabold">Диалоги и заявки по дням</h3>
            <div className="flex gap-3 text-xs font-bold text-muted"><span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-sky-300" /> диалоги</span><span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-indigo-600" /> заявки</span></div>
          </div>
          <div className="h-[260px] sm:h-[330px]">
            <ResponsiveContainer>
              <ComposedChart data={d.series} margin={{ left: -18, right: 4, top: 6 }}>
                <defs><linearGradient id="dg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#38bdf8" stopOpacity={0.35} /><stop offset="1" stopColor="#38bdf8" stopOpacity={0.02} /></linearGradient></defs>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => dateShort(v)} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} minTickGap={20} />
                <YAxis yAxisId="a" tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} allowDecimals={false} />
                <YAxis yAxisId="b" orientation="right" hide domain={[0, (max: number) => Math.max(4, max * 2.4)]} />
                <Tooltip labelFormatter={(v) => dateShort(String(v))} formatter={(v: any, n: any) => [v, n === "dialogs" ? "Диалоги" : "Заявки"]} contentStyle={tip} />
                <Area yAxisId="a" type="monotone" dataKey="dialogs" stroke="#38bdf8" strokeWidth={2} fill="url(#dg)" />
                <Bar yAxisId="b" dataKey="leads" fill="#4f46e5" radius={[4, 4, 0, 0]} barSize={7} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card className="min-w-0 p-5">
          <div className="mb-1 flex items-center justify-between"><h3 className="font-extrabold">Вопросы без ответа</h3><Link to="/admin/dialogs?filter=unanswered" className="flex items-center gap-1 text-sm font-bold text-brand">Все <ArrowRight className="size-4" /></Link></div>
          <p className="mb-2 text-xs text-muted">Добавьте ответы в базу знаний, и бот начнёт отвечать сам</p>
          <div className="divide-y divide-line">
            {d.top_unanswered.length === 0 && <div className="py-6 text-center text-sm text-muted">Бот ответил на все вопросы</div>}
            {d.top_unanswered.map((q: any) => (
              <div key={q.text} className="flex items-center gap-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-bold">{q.text}</div>
                  <div className="text-xs text-muted">{q.count > 1 ? `спросили ${q.count} раза · ` : ""}{ago(q.last_at)}</div>
                </div>
                <Link to={`/admin/sandbox?q=${encodeURIComponent(q.text)}`} title="Проверить в песочнице" className="grid size-8 place-items-center rounded-lg bg-slate-100 text-muted hover:text-ink"><FlaskConical className="size-4" /></Link>
                <Link to={`/admin/dialogs/${q.conversation_id}`} title="Открыть диалог" className="grid size-8 place-items-center rounded-lg bg-slate-100 text-muted hover:text-ink"><MessagesSquare className="size-4" /></Link>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card className="min-w-0 p-5">
          <h3 className="mb-3 font-extrabold">Ответил сам и передал менеджеру</h3>
          <div className="h-[220px]">
            <ResponsiveContainer>
              <BarChart data={d.series.map((x: any) => ({ ...x, answered: x.questions - x.unanswered }))} margin={{ left: -18, right: 4, top: 6 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => dateShort(v)} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} minTickGap={20} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} allowDecimals={false} />
                <Tooltip labelFormatter={(v) => dateShort(String(v))} formatter={(v: any, n: any) => [v, n === "answered" ? "С ответом" : "Без ответа"]} contentStyle={tip} />
                <Bar dataKey="answered" stackId="q" fill="#34d399" />
                <Bar dataKey="unanswered" stackId="q" fill="#fbbf24" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card className="min-w-0 p-5">
          <div className="mb-3 flex items-center justify-between"><h3 className="font-extrabold">Расход по дням, ₽</h3><Link to="/admin/usage" className="flex items-center gap-1 text-sm font-bold text-brand">Подробно <ArrowRight className="size-4" /></Link></div>
          <div className="h-[220px]">
            <ResponsiveContainer>
              <ComposedChart data={d.series} margin={{ left: -12, right: 4, top: 6 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="date" tickFormatter={(v) => dateShort(v)} tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} minTickGap={20} />
                <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} axisLine={false} tickLine={false} />
                <Tooltip labelFormatter={(v) => dateShort(String(v))} formatter={(v: any) => [rub(Number(v)), "Расход"]} contentStyle={tip} />
                <Line type="monotone" dataKey="cost" stroke="#f97316" strokeWidth={2.2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
      <Card className="mt-4 flex flex-wrap items-center gap-4 p-5">
        <span className="grid size-11 place-items-center rounded-xl bg-blue-50 text-blue-600"><BookOpen className="size-5" /></span>
        <div className="min-w-0 flex-1">
          <div className="font-extrabold">База знаний: {d.kb.documents} документа, {d.kb.chunks} фрагментов</div>
          <div className="text-sm text-muted">Фрагменты по {system?.limits.chunk_tokens} токенов с перекрытием {system?.limits.chunk_overlap}, поиск: векторный top-{system?.limits.top_k} + полнотекстовый</div>
        </div>
        <Link to="/admin/knowledge" className="rounded-xl bg-ink px-4 py-2.5 text-sm font-bold text-white">Открыть</Link>
      </Card>
    </>
  );
}
