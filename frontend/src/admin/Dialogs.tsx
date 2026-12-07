import { AlertTriangle, ArrowLeft, Bot, FileText, FlaskConical, Inbox, MessagesSquare, Search, ShieldAlert, Trash2, User } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api } from "../lib/api";
import { ago, dateTime, num, rub, time } from "../lib/format";
import { renderMarkdown } from "../lib/markdown";
import { useBot } from "./bot";
import { Button, Card, Empty, inputCls, PageHead, StatusPill, useToast } from "./ui";

const FILTERS = [
  { id: "", label: "Все", key: "all" },
  { id: "unanswered", label: "Без ответа", key: "unanswered" },
  { id: "leads", label: "С заявкой", key: "leads" },
  { id: "flagged", label: "Подозрительные", key: "flagged" },
];

const MODE: Record<string, string> = { llm: "нейросеть", local: "локально", guard: "защита", budget: "лимит" };

export default function Dialogs() {
  const { bot } = useBot();
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const filter = params.get("filter") || "";
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      api(`/api/admin/conversations?bot=${bot}&filter=${filter}&q=${encodeURIComponent(q)}&page=${page}&size=30`).then(setData);
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [bot, filter, q, page]);

  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1;
  return (
    <>
      <PageHead title="Диалоги" sub="Что спрашивают посетители и как отвечает бот. Вопросы без ответа подскажут, что добавить в базу знаний." />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
        <Card className={`min-w-0 overflow-hidden ${id ? "hidden lg:block" : ""}`}>
          <div className="space-y-3 border-b border-line p-4">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
              <input className={`${inputCls} pl-9`} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Поиск по тексту сообщений" />
            </div>
            <div className="flex flex-wrap gap-1.5">
              {FILTERS.map((f) => (
                <button key={f.id} onClick={() => { setParams(f.id ? { filter: f.id } : {}); setPage(1); }}
                  className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-bold transition ${filter === f.id ? "bg-ink text-white" : "bg-slate-100 text-muted hover:text-ink"}`}>
                  {f.label}<span className={`rounded px-1 tnum ${filter === f.id ? "bg-white/20" : "bg-white"}`}>{data?.counts[f.key] ?? "…"}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="max-h-[calc(100vh-280px)] min-h-[300px] divide-y divide-line overflow-y-auto">
            {!data && <div className="space-y-2 p-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-14" />)}</div>}
            {data?.items.length === 0 && <div className="p-4"><Empty>Диалогов нет</Empty></div>}
            {data?.items.map((c: any) => (
              <Link key={c.id} to={`/admin/dialogs/${c.id}${filter ? `?filter=${filter}` : ""}`}
                className={`block px-4 py-3 transition ${id === c.id ? "bg-brand/5" : "hover:bg-slate-50"}`}>
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-sm font-bold">{c.first_question || "Без вопроса"}</span>
                  <span className="flex-none text-xs text-muted">{ago(c.last_at)}</span>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                  <span className="flex items-center gap-1"><MessagesSquare className="size-3" />{c.messages}</span>
                  {c.unanswered > 0 && <span className="rounded-md bg-amber-50 px-1.5 py-0.5 font-bold text-amber-700">без ответа: {c.unanswered}</span>}
                  {c.has_lead && <span className="rounded-md bg-indigo-50 px-1.5 py-0.5 font-bold text-indigo-700">заявка</span>}
                  {c.flagged && <span className="rounded-md bg-red-50 px-1.5 py-0.5 font-bold text-red-600">инъекция</span>}
                  {c.page_url && <span className="truncate">{c.page_url}</span>}
                </div>
              </Link>
            ))}
          </div>
          {pages > 1 && (
            <div className="flex items-center justify-between border-t border-line p-3 text-sm">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Назад</Button>
              <span className="text-muted">{page} из {pages}</span>
              <Button variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Дальше</Button>
            </div>
          )}
        </Card>
        <div className={`min-w-0 ${id ? "" : "hidden lg:block"}`}>
          {id ? <Thread id={id} /> : <Card className="grid h-full min-h-[300px] place-items-center p-8 text-center text-sm text-muted"><div><MessagesSquare className="mx-auto mb-2 size-8 text-slate-300" />Выберите диалог слева</div></Card>}
        </div>
      </div>
    </>
  );
}

function Thread({ id }: { id: string }) {
  const nav = useNavigate();
  const toast = useToast();
  const [c, setC] = useState<any>(null);
  useEffect(() => { setC(null); api(`/api/admin/conversations/${id}`).then(setC).catch(() => setC(false)); }, [id]);
  if (c === false) return <Card className="p-8"><Empty>Диалог не найден</Empty></Card>;
  if (!c) return <Card className="p-5"><div className="skeleton h-96" /></Card>;
  const cost = c.messages.reduce((a: number, m: any) => a + (m.cost || 0), 0);
  const toks = c.messages.reduce((a: number, m: any) => a + m.tokens_in + m.tokens_out, 0);
  async function del() {
    await api(`/api/admin/conversations/${id}`, { method: "DELETE" });
    toast("Диалог удалён");
    nav("/admin/dialogs");
  }
  return (
    <Card className="flex min-h-[500px] flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-4">
        <button onClick={() => nav("/admin/dialogs")} className="grid size-9 place-items-center rounded-xl border border-line lg:hidden"><ArrowLeft className="size-4" /></button>
        <div className="min-w-0 flex-1">
          <div className="font-extrabold">Диалог от {dateTime(c.started_at)}</div>
          <div className="truncate text-xs text-muted">{c.page_url || "страница не указана"} · {c.visitor} · {num(toks)} ток. · {rub(cost)}</div>
        </div>
        {c.flagged && <span className="flex items-center gap-1 rounded-lg bg-red-50 px-2 py-1 text-xs font-bold text-red-600"><ShieldAlert className="size-3.5" />попытка инъекции</span>}
        <Button variant="ghost" icon={<Trash2 className="size-4" />} onClick={del}>Удалить</Button>
      </div>
      {c.leads.length > 0 && (
        <div className="border-b border-line bg-indigo-50/50 px-4 py-3">
          {c.leads.map((l: any) => (
            <Link key={l.id} to={`/admin/leads?open=${l.id}`} className="flex flex-wrap items-center gap-3 text-sm">
              <Inbox className="size-4 text-indigo-600" />
              <b>Заявка №{l.id}</b><span>{l.name || "без имени"} · {l.phone || l.email}</span>
              <StatusPill s={l.status} /><span className="text-xs text-muted">{l.source === "ai" ? "собрал ИИ" : "через форму"}</span>
            </Link>
          ))}
        </div>
      )}
      <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50/60 p-4 sm:p-5">
        {c.messages.map((m: any) => m.role === "user" ? (
          <div key={m.id} className="flex justify-end gap-2">
            <div className="max-w-[80%]">
              <div className="rounded-2xl rounded-br-md bg-ink px-4 py-2.5 text-sm text-white whitespace-pre-wrap">{m.text}</div>
              <div className="mt-1 flex items-center justify-end gap-2 text-[11px] text-muted">
                {!m.answered && <span className="flex items-center gap-1 font-bold text-amber-600"><AlertTriangle className="size-3" />без ответа · {m.score?.toFixed(2)}</span>}
                <Link to={`/admin/sandbox?q=${encodeURIComponent(m.text)}`} className="flex items-center gap-1 hover:text-brand"><FlaskConical className="size-3" />в песочницу</Link>
                <span>{time(m.created_at)}</span>
              </div>
            </div>
            <span className="grid size-8 flex-none place-items-center rounded-full bg-slate-200 text-slate-500"><User className="size-4" /></span>
          </div>
        ) : (
          <div key={m.id} className="flex gap-2">
            <span className="brand-grad grid size-8 flex-none place-items-center rounded-full text-white"><Bot className="size-4" /></span>
            <div className="max-w-[80%]">
              <div className={`md rounded-2xl rounded-bl-md border bg-white px-4 py-2.5 text-sm leading-relaxed ${m.answered ? "border-line" : "border-amber-200"}`}>
                <div dangerouslySetInnerHTML={{ __html: renderMarkdown(m.text) }} />
                {m.sources.length > 0 && (
                  <div className="mt-2 flex items-start gap-1.5 border-t border-dashed border-line pt-2 text-xs text-muted">
                    <FileText className="mt-0.5 size-3.5 flex-none text-brand" /><span>Источник: {m.sources.map((s: any) => s.source).join("; ")}</span>
                  </div>
                )}
              </div>
              <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-muted">
                <span>{time(m.created_at)}</span><span>{!m.answered && !m.tokens_in && m.mode !== "guard" ? "нет в документах → менеджеру" : MODE[m.mode] ?? m.mode}</span>
                {m.score > 0 && <span>оценка {m.score.toFixed(2)}</span>}
                {(m.tokens_in > 0 || m.tokens_out > 0) && <span>{m.tokens_in}+{m.tokens_out} ток. · {rub(m.cost)}</span>}
              </div>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
