import { CheckCircle2, FileText, FlaskConical, Info, Search, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../lib/api";
import { num } from "../lib/format";
import { highlight, renderMarkdown } from "../lib/markdown";
import { useBot } from "./bot";
import { Button, Card, Empty, inputCls, KindBadge, PageHead, Toggle, useToast } from "./ui";

const EXAMPLES = [
  "Сколько стоит тёплый склад?",
  "Доставка в Череповец",
  "Есть профнастил С21 в наличии?",
  "Какая гарантия на металлокаркас?",
  "Работаете с НДС?",
  "Сколько стоит айфон?",
];

function Bar({ value, cls, mark }: { value: number; cls: string; mark?: number }) {
  return (
    <div className="relative h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div className={`h-full rounded-full ${cls}`} style={{ width: `${Math.max(2, Math.min(100, value * 100))}%` }} />
      {mark !== undefined && <div className="absolute inset-y-0 w-0.5 bg-ink" style={{ left: `${mark * 100}%` }} title="Порог" />}
    </div>
  );
}

export default function Sandbox() {
  const { bot } = useBot();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") || EXAMPLES[0]);
  const [k, setK] = useState(8);
  const [manual, setManual] = useState(false);
  const [thr, setThr] = useState(0.3);
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  async function run(query = q, threshold: number | null = manual ? thr : null) {
    if (!query.trim()) return;
    setBusy(true);
    try {
      const r = await api(`/api/admin/bots/${bot}/search`, { method: "POST", json: { query, k, threshold } });
      setRes(r);
      if (threshold === null) setThr(r.threshold);
      setParams({ q: query }, { replace: true });
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => { run(); }, [bot]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <PageHead title="Песочница поиска" sub="Проверьте, какие фрагменты бот найдёт на вопрос и с какой оценкой. Диалог не создаётся, токены чата не тратятся." />
      <Card className="p-5">
        <form onSubmit={(e) => { e.preventDefault(); run(); }} className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 size-[18px] -translate-y-1/2 text-slate-400" />
            <input className={`${inputCls} py-3 pl-10 text-[15px]`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Вопрос посетителя" />
          </div>
          <select value={k} onChange={(e) => setK(Number(e.target.value))} className={`${inputCls} sm:w-32`} title="Сколько фрагментов брать">
            {[4, 6, 8, 12].map((v) => <option key={v} value={v}>top-{v}</option>)}
          </select>
          <Button variant="primary" busy={busy} icon={<FlaskConical className="size-4" />} type="submit" className="px-6">Проверить</Button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((x) => (
            <button key={x} onClick={() => { setQ(x); run(x); }} className="rounded-full border border-line px-3 py-1.5 text-xs font-bold text-muted hover:border-brand hover:text-brand">{x}</button>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line pt-4">
          <Toggle checked={manual} onChange={(v) => { setManual(v); if (!v) run(q, null); }} label="Свой порог похожести" hint={res ? `Авто для модели ${res.model}: ${res.auto_threshold}` : undefined} />
          {manual && (
            <div className="flex min-w-[260px] flex-1 items-center gap-3">
              <input type="range" min={0.05} max={0.8} step={0.01} value={thr} onChange={(e) => setThr(Number(e.target.value))} onMouseUp={() => run(q, thr)} onTouchEnd={() => run(q, thr)} onKeyUp={() => run(q, thr)} className="flex-1 accent-[var(--color-brand)]" />
              <span className="w-12 text-right font-extrabold tnum">{thr.toFixed(2)}</span>
            </div>
          )}
        </div>
      </Card>

      {res && (
        <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
          <div className="space-y-4">
            <Card className={`p-5 ${res.would_answer ? "" : "border-amber-200"}`}>
              <div className="flex items-start gap-3">
                {res.would_answer ? <CheckCircle2 className="mt-0.5 size-6 flex-none text-emerald-500" /> : <XCircle className="mt-0.5 size-6 flex-none text-amber-500" />}
                <div>
                  <div className="font-extrabold">{res.would_answer ? "Бот ответит по документам" : "Бот передаст вопрос менеджеру"}</div>
                  <div className="text-sm text-muted">
                    {res.would_answer
                      ? `${res.hits.filter((h: any) => h.passed).length} фрагм. выше порога ${res.threshold}`
                      : `Лучшая оценка ${res.hits[0] ? res.hits[0].score.toFixed(3) : "0"} ниже порога ${res.threshold}: ответит «Уточню у менеджера», покажет форму и запишет вопрос в «без ответа»`}
                  </div>
                </div>
              </div>
              {res.sources.length > 0 && (
                <div className="mt-3 flex items-start gap-2 rounded-xl bg-slate-50 p-3 text-sm">
                  <FileText className="mt-0.5 size-4 flex-none text-brand" />
                  <span>Источник: {res.sources.map((s: any, i: number) => <span key={s.source}>{i > 0 && "; "}<b>{s.source}</b></span>)}</span>
                </div>
              )}
            </Card>
            {res.preview && (
              <Card className="p-5">
                <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-muted"><Info className="size-3.5" /> Ответ без нейросети (демо-режим)</div>
                <div className="md text-sm leading-relaxed" dangerouslySetInnerHTML={{ __html: renderMarkdown(res.preview) }} />
                <div className="mt-3 text-xs text-slate-400">С ключом Polza AI эти фрагменты уйдут в модель вместе с правилом «отвечай только по контексту».</div>
              </Card>
            )}
            <Card className="p-5 text-sm">
              <div className="mb-2 font-extrabold">Как считается оценка</div>
              <div className="space-y-1.5 text-muted">
                <div><b className="text-ink">Вектор</b>: косинусная близость эмбеддингов ({res.model}).</div>
                <div><b className="text-ink">Текст</b>: полнотекстовое совпадение по основам слов (BM25 с учётом покрытия запроса).</div>
                <div><b className="text-ink">Итог</b>: {res.mode === "hybrid" ? "0,6 × вектор + 0,4 × текст" : res.mode === "fts" ? "только текст (вектора посчитаны другой моделью)" : res.mode}, бонус за совпадение с заголовком раздела.</div>
                <div className="pt-1 text-xs">Фрагментов в индексе: {num(res.chunks_total)} · поиск {res.ms} мс</div>
              </div>
            </Card>
          </div>

          <Card className="min-w-0 p-5">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-extrabold">Найденные фрагменты</h3>
              <span className="text-xs font-bold text-muted">порог {res.threshold}</span>
            </div>
            {res.hits.length === 0 && <Empty>Ничего похожего в базе знаний</Empty>}
            <div className="space-y-2.5">
              {res.hits.map((h: any, i: number) => (
                <div key={h.chunk_id} className={`rounded-2xl border p-4 ${h.passed ? "border-emerald-200 bg-emerald-50/30" : "border-line opacity-70"}`}>
                  <div className="flex items-center gap-3">
                    <KindBadge kind={h.kind} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-bold">#{i + 1} · {h.source}</div>
                      <div className="text-xs text-muted">{h.passed ? "попадёт в контекст" : "ниже порога"}</div>
                    </div>
                    <div className={`text-right text-xl font-extrabold tnum ${h.passed ? "text-emerald-600" : "text-slate-400"}`}>{h.score.toFixed(3)}</div>
                  </div>
                  <div className="mt-3 grid grid-cols-[64px_1fr_44px] items-center gap-x-2 gap-y-1.5 text-xs">
                    <span className="font-bold text-muted">итог</span><Bar value={h.score} cls={h.passed ? "bg-emerald-500" : "bg-slate-300"} mark={res.threshold} /><span className="text-right font-bold tnum">{h.score.toFixed(2)}</span>
                    <span className="font-bold text-muted">вектор</span><Bar value={h.vector} cls="bg-sky-400" /><span className="text-right tnum">{h.vector.toFixed(2)}</span>
                    <span className="font-bold text-muted">текст</span><Bar value={h.fts} cls="bg-violet-400" /><span className="text-right tnum">{h.fts.toFixed(2)}</span>
                  </div>
                  <details className="mt-3 group" open={i < 2 && h.passed}>
                    <summary className="cursor-pointer text-xs font-bold text-brand">Текст фрагмента</summary>
                    <div className="mt-2 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-xl bg-white p-3 text-[13px] leading-relaxed text-slate-700 ring-1 ring-line" dangerouslySetInnerHTML={{ __html: highlight(h.text, res.query) }} />
                  </details>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
