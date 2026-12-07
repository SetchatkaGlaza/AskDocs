import { Bot, Download, FileText, Mail, MessagesSquare, Phone, Search, Send, Sparkles, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, withToken } from "../lib/api";
import { dateTime, time } from "../lib/format";
import { useBot } from "./bot";
import { Button, Card, Empty, inputCls, PageHead, STATUS, StatusPill, useToast } from "./ui";

export function contactHref(c: string) {
  if (c.includes("@") && !c.startsWith("@")) return `mailto:${c}`;
  if (c.startsWith("@")) return `https://t.me/${c.slice(1)}`;
  return `tel:+${c.replace(/\D/g, "").replace(/^8(?=\d{10}$)/, "7")}`;
}

function Contact({ l, big }: { l: any; big?: boolean }) {
  const c = l.phone || l.email;
  const I = l.phone ? (l.phone.startsWith("@") ? Send : Phone) : Mail;
  return <a href={contactHref(c)} onClick={(e) => e.stopPropagation()} className={`inline-flex items-center gap-1.5 whitespace-nowrap ${big ? "font-bold text-brand" : "text-xs text-muted hover:text-brand"}`}><I className={big ? "size-4" : "size-3.5"} />{c}</a>;
}

export default function Leads() {
  const { bot } = useBot();
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState<any>(null);
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const openId = Number(params.get("open")) || 0;

  const query = () => {
    const p = new URLSearchParams({ bot });
    if (status) p.set("status", status);
    if (q) p.set("q", q);
    return p;
  };
  const load = () => {
    const p = query();
    p.set("page", String(page));
    p.set("size", "15");
    api(`/api/admin/leads?${p}`).then(setData);
  };
  // один эффект с задержкой только для поиска: иначе отложенный запрос со старым фильтром перетирает новый
  useEffect(() => { const t = setTimeout(load, q ? 300 : 0); return () => clearTimeout(t); }, [status, page, bot, q]); // eslint-disable-line react-hooks/exhaustive-deps

  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1;
  const all = data ? Object.values(data.by_status as Record<string, number>).reduce((a, b) => a + b, 0) : 0;
  return (
    <>
      <PageHead title="Заявки" sub="Контакты из чата: ИИ сам собирает телефон, когда посетитель просит расчёт, или посетитель заполняет форму. Каждая заявка дублируется в Telegram.">
        <Button icon={<Download className="size-4" />} onClick={() => { location.href = withToken(`/api/admin/leads.csv?${query()}`); }}>Выгрузить CSV</Button>
      </PageHead>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1.5">
          {[["", "Все"], ...Object.entries(STATUS).map(([k, v]) => [k, v.label])].map(([k, l]) => (
            <button key={k} onClick={() => { setStatus(k); setPage(1); }} className={`rounded-xl px-3 py-2 text-sm font-bold transition ${status === k ? "bg-ink text-white" : "bg-white text-muted ring-1 ring-line hover:text-ink"}`}>
              {l}<span className="ml-1.5 opacity-60">{k ? data?.by_status?.[k] ?? 0 : all}</span>
            </button>
          ))}
        </div>
        <div className="relative ml-auto w-full min-w-[200px] sm:w-auto sm:max-w-xs sm:flex-1">
          <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Имя, телефон, запрос" className={`${inputCls} pl-9`} />
        </div>
      </div>
      <Card className="overflow-hidden">
        {!data ? <div className="skeleton m-5 h-64" /> : data.items.length === 0 ? <div className="p-5"><Empty>Заявок не найдено</Empty></div> : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-sm">
              <thead><tr className="text-left text-xs font-bold uppercase tracking-wide text-muted"><th className="px-5 py-3">№ и дата</th><th className="px-3 py-3">Клиент</th><th className="px-3 py-3">Запрос</th><th className="px-3 py-3">Источник</th><th className="px-3 py-3">Telegram</th><th className="px-5 py-3">Статус</th></tr></thead>
              <tbody>
                {data.items.map((l: any) => (
                  <tr key={l.id} onClick={() => setParams({ open: String(l.id) })} className="cursor-pointer border-t border-line transition hover:bg-slate-50">
                    <td className="px-5 py-3"><div className="font-extrabold">№{l.id}</div><div className="whitespace-nowrap text-xs text-muted">{dateTime(l.created_at)}</div></td>
                    <td className="px-3 py-3"><div className="whitespace-nowrap font-bold">{l.name || "Без имени"}</div><Contact l={l} /></td>
                    <td className="max-w-[320px] px-3 py-3"><div className="line-clamp-2 text-muted">{l.comment || "-"}</div></td>
                    <td className="px-3 py-3">
                      {l.source === "ai"
                        ? <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-lg bg-violet-50 px-2 py-1 text-xs font-bold text-violet-700"><Sparkles className="size-3" />ИИ в чате</span>
                        : <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-lg bg-slate-100 px-2 py-1 text-xs font-bold text-slate-600"><FileText className="size-3" />Форма</span>}
                    </td>
                    <td className="px-3 py-3">{l.tg_sent ? <span className="text-xs font-bold text-emerald-600">отправлено</span> : <span className="text-xs text-slate-400">нет</span>}</td>
                    <td className="px-5 py-3"><StatusPill s={l.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm">
            <span className="text-muted">Всего {data.total}</span>
            <div className="flex gap-1">
              <Button variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Назад</Button>
              <span className="px-2 py-2.5 font-bold">{page} / {pages}</span>
              <Button variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Дальше</Button>
            </div>
          </div>
        )}
      </Card>
      <AnimatePresence>{openId > 0 && <LeadDrawer id={openId} onClose={() => setParams({})} onChange={load} />}</AnimatePresence>
    </>
  );
}

function LeadDrawer({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const toast = useToast();
  const [l, setL] = useState<any>(null);
  const [note, setNote] = useState("");
  const [tgBusy, setTgBusy] = useState(false);
  useEffect(() => { api(`/api/admin/leads/${id}`).then((x) => { setL(x); setNote(x.note || ""); }).catch(() => onClose()); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const patch = async (body: any) => {
    await api(`/api/admin/leads/${id}`, { method: "PATCH", json: body });
    setL((x: any) => ({ ...x, ...body }));
    onChange();
    toast(body.status ? `Статус: ${STATUS[body.status].label}` : "Заметка сохранена");
  };
  const resend = async () => {
    setTgBusy(true);
    try {
      await api(`/api/admin/leads/${id}/telegram`, { method: "POST" });
      setL((x: any) => ({ ...x, tg_sent: true }));
      toast("Отправлено в Telegram");
      onChange();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setTgBusy(false);
    }
  };
  return (
    <>
      <motion.div className="fixed inset-0 z-40 bg-slate-900/30" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
      <motion.aside initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }} transition={{ type: "spring", stiffness: 300, damping: 32 }} className="fixed inset-y-0 right-0 z-50 w-full max-w-[560px] overflow-y-auto bg-white shadow-[var(--shadow-pop)]">
        {!l ? <div className="skeleton m-6 h-80" /> : (
          <div className="p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="text-xs font-bold uppercase tracking-wider text-muted">{l.source === "ai" ? "Собрал ИИ в чате" : "Форма в чате"}</div>
                <h2 className="text-[24px] font-extrabold tracking-tight">Заявка №{l.id}</h2>
                <div className="text-sm text-muted">{dateTime(l.created_at)}</div>
              </div>
              <button onClick={onClose} className="grid size-9 place-items-center rounded-full bg-slate-100 hover:bg-slate-200"><X className="size-4" /></button>
            </div>
            <div className="mt-5 rounded-2xl bg-slate-50 p-4">
              <div className="text-lg font-extrabold">{l.name || "Без имени"}</div>
              <div className="mt-1"><Contact l={l} big /></div>
              {l.comment && <div className="mt-3 rounded-xl bg-white p-3 text-sm text-ink-2 ring-1 ring-line">«{l.comment}»</div>}
            </div>
            <div className="mt-4 grid grid-cols-4 gap-1.5">
              {Object.entries(STATUS).map(([k, v]) => (
                <button key={k} onClick={() => patch({ status: k })} className={`rounded-xl py-2 text-sm font-bold transition ${l.status === k ? v.cls + " ring-2 ring-current" : "bg-white text-muted ring-1 ring-line hover:text-ink"}`}>{v.label}</button>
              ))}
            </div>
            <div className="mt-4 flex gap-2">
              <Button className="flex-1" busy={tgBusy} icon={<Send className="size-4" />} onClick={resend}>{l.tg_sent ? "Отправить в Telegram ещё раз" : "Отправить в Telegram"}</Button>
              {l.conversation_id && <Link to={`/admin/dialogs/${l.conversation_id}`} className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-ink py-2.5 text-sm font-bold text-white"><MessagesSquare className="size-4" /> Весь диалог</Link>}
            </div>

            {l.messages.length > 0 && (
              <>
                <h3 className="mt-6 font-extrabold">Переписка</h3>
                <div className="mt-2 space-y-2 rounded-2xl bg-slate-50 p-3">
                  {l.messages.slice(-8).map((m: any, i: number) => (
                    <div key={i} className={`flex gap-2 ${m.role === "user" ? "justify-end" : ""}`}>
                      {m.role !== "user" && <span className="brand-grad mt-0.5 grid size-6 flex-none place-items-center rounded-full text-white"><Bot className="size-3.5" /></span>}
                      <div className={`max-w-[85%] rounded-xl px-3 py-2 text-[13px] leading-snug ${m.role === "user" ? "bg-ink text-white" : "bg-white ring-1 ring-line"}`}>
                        <div className="whitespace-pre-wrap">{m.text}</div>
                        <div className={`mt-1 text-[10.5px] ${m.role === "user" ? "text-white/60" : "text-muted"}`}>{time(m.created_at)}{m.sources?.length ? ` · ${m.sources[0].source}` : ""}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </>
            )}
            <h3 className="mt-6 font-extrabold">Заметка менеджера</h3>
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} className={`${inputCls} mt-2`} placeholder="Созвонились, отправили КП на склад 24x48…" />
            <Button className="mt-2" onClick={() => patch({ note })}>Сохранить заметку</Button>
          </div>
        )}
      </motion.aside>
    </>
  );
}
