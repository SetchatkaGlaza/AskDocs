import { AlertTriangle, CheckCircle2, Download, FileUp, Globe, Layers, Loader2, RefreshCw, Search, Trash2, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, auth, withToken } from "../lib/api";
import { ago, bytes, num, plural } from "../lib/format";
import { useBot } from "./bot";
import { Button, Card, Empty, inputCls, KindBadge, Modal, PageHead, useToast } from "./ui";

export type Doc = {
  id: number; name: string; kind: string; source_url: string; size: number; status: string; error: string;
  pages: number; chunks: number; tokens: number; reused: number; version: number; embed_model: string; sha256: string;
  created_at: string; updated_at: string; indexed_at: string | null;
};

const ST: Record<string, { label: string; cls: string }> = {
  ready: { label: "Готов", cls: "bg-emerald-50 text-emerald-700" },
  queued: { label: "В очереди", cls: "bg-slate-100 text-slate-600" },
  indexing: { label: "Индексация", cls: "bg-blue-50 text-blue-700" },
  error: { label: "Ошибка", cls: "bg-red-50 text-red-600" },
};

const RESULT: Record<string, string> = {
  created: "добавлен", updated: "обновлён, старые фрагменты заменены", unchanged: "не изменился, пропущен",
};

export function StatusBadge({ d }: { d: Doc }) {
  const s = ST[d.status] ?? ST.queued;
  const busy = d.status === "queued" || d.status === "indexing";
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ${s.cls}`} title={d.error || undefined}>
      {busy ? <Loader2 className="size-3 animate-spin" /> : d.status === "ready" ? <CheckCircle2 className="size-3" /> : <AlertTriangle className="size-3" />}
      {s.label}
    </span>
  );
}

export default function Knowledge() {
  const { bot, system, refresh: refreshSystem } = useBot();
  const toast = useToast();
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState("");
  const [urlBusy, setUrlBusy] = useState(false);
  const [open, setOpen] = useState<Doc | null>(null);
  const [confirm, setConfirm] = useState<Doc | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api<Doc[]>(`/api/admin/bots/${bot}/documents`).then(setDocs), [bot]);
  useEffect(() => { load(); }, [load]);
  // пока что-то индексируется, обновляем список
  useEffect(() => {
    if (!docs?.some((d) => d.status === "queued" || d.status === "indexing")) return;
    const t = setTimeout(load, 1500);
    return () => clearTimeout(t);
  }, [docs, load]);

  async function upload(files: FileList | File[]) {
    const list = Array.from(files);
    if (!list.length) return;
    setBusy(true);
    const fd = new FormData();
    list.forEach((f) => fd.append("files", f));
    try {
      const r = await fetch(`/api/admin/bots/${bot}/documents`, { method: "POST", body: fd, headers: { Authorization: `Bearer ${auth.get()}` } });
      const data = await r.json();
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Не удалось загрузить");
      for (const it of data.items) {
        if (it.result === "error") toast(`${it.name}: ${it.error}`, "err");
        else toast(`${it.name}: ${RESULT[it.result] ?? it.result}`);
      }
      await load();
      refreshSystem();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function addUrl(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setUrlBusy(true);
    try {
      const r = await api(`/api/admin/bots/${bot}/documents/url`, { method: "POST", json: { url: url.trim() } });
      toast(`Страница «${r.document.name}» ${RESULT[r.result] ?? r.result}`);
      setUrl("");
      await load();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setUrlBusy(false);
    }
  }

  async function reindex(d: Doc) {
    setDocs((x) => x?.map((y) => (y.id === d.id ? { ...y, status: "indexing" } : y)) ?? null);
    try {
      const r = await api<Doc>(`/api/admin/documents/${d.id}/reindex`, { method: "POST" });
      toast(r.status === "ready" ? `«${d.name}»: ${r.chunks} фрагм., ${r.reused} без повторного запроса к модели` : r.error || "Ошибка", r.status === "ready" ? "ok" : "err");
    } catch (e: any) {
      toast(e.message, "err");
    }
    load();
    refreshSystem();
  }

  async function reindexAll() {
    setBusy(true);
    try {
      const r = await api(`/api/admin/bots/${bot}/reindex`, { method: "POST" });
      toast(`Переиндексация: ${r.queued} док.`);
    } catch (e: any) {
      toast(e.message, "err");
    }
    setBusy(false);
    load();
    refreshSystem();
  }

  async function remove(d: Doc) {
    await api(`/api/admin/documents/${d.id}`, { method: "DELETE" });
    setConfirm(null);
    toast(`«${d.name}» удалён вместе с фрагментами`);
    load();
  }

  const total = (docs ?? []).reduce((a, d) => ({ chunks: a.chunks + d.chunks, tokens: a.tokens + d.tokens }), { chunks: 0, tokens: 0 });
  return (
    <>
      <PageHead title="База знаний" sub={docs ? `${docs.length} ${plural(docs.length, "документ", "документа", "документов")} · ${num(total.chunks)} фрагментов · ${num(total.tokens)} токенов` : " "}>
        <Button icon={<RefreshCw className="size-4" />} onClick={reindexAll} busy={busy && !drag}>Переиндексировать всё</Button>
        <Button variant="primary" icon={<FileUp className="size-4" />} onClick={() => fileRef.current?.click()}>Загрузить файлы</Button>
        <input ref={fileRef} type="file" multiple accept=".pdf,.docx,.xlsx,.txt,.md" className="hidden" onChange={(e) => e.target.files && upload(e.target.files)} />
      </PageHead>

      {system?.needs_reindex && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          <AlertTriangle className="size-5 flex-none" />
          <span className="flex-1"><b>Часть фрагментов посчитана другой моделью эмбеддингов</b> ({Object.keys(system.index_models).join(", ")}). Переиндексируйте, чтобы векторный поиск работал по текущей модели.</span>
          <Button variant="primary" onClick={reindexAll}>Переиндексировать</Button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
          onClick={() => fileRef.current?.click()}
          className={`flex cursor-pointer items-center gap-4 rounded-3xl border-2 border-dashed p-5 transition ${drag ? "border-brand bg-brand/5" : "border-slate-200 bg-white hover:border-slate-300"}`}
        >
          <span className="grid size-12 flex-none place-items-center rounded-2xl bg-blue-50 text-blue-600">{busy ? <Loader2 className="size-6 animate-spin" /> : <UploadCloud className="size-6" />}</span>
          <div className="min-w-0">
            <div className="font-extrabold">Перетащите PDF, DOCX, XLSX или TXT</div>
            <div className="text-sm text-muted">Файл с тем же именем заменит прошлую версию. Неизменённые фрагменты не пересчитываются (сверка по хешу).</div>
          </div>
        </div>
        <Card className="p-5">
          <form onSubmit={addUrl}>
            <div className="mb-2 flex items-center gap-2 font-extrabold"><Globe className="size-4 text-violet-600" /> Страница сайта</div>
            <div className="flex gap-2">
              <input className={inputCls} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://company.ru/dostavka" />
              <Button variant="primary" busy={urlBusy} type="submit">Добавить</Button>
            </div>
            <div className="mt-1.5 text-xs text-slate-400">Текст страницы без меню и подвала. Повторное добавление обновит содержимое.</div>
          </form>
        </Card>
      </div>

      <Card className="mt-4 overflow-hidden">
        {!docs ? (
          <div className="space-y-2 p-5">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-14" />)}</div>
        ) : docs.length === 0 ? (
          <div className="p-5"><Empty>Документов пока нет. Загрузите прайс, условия доставки или ответы на частые вопросы.</Empty></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-sm">
              <thead><tr className="text-left text-xs font-bold uppercase tracking-wide text-muted">
                <th className="px-5 py-3">Документ</th><th className="px-3 py-3">Статус</th><th className="px-3 py-3 text-right">Фрагменты</th>
                <th className="px-3 py-3 text-right">Токены</th><th className="px-3 py-3">Обновлён</th><th className="px-5 py-3" />
              </tr></thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id} className="border-t border-line hover:bg-slate-50/60">
                    <td className="px-5 py-3">
                      <button onClick={() => setOpen(d)} className="flex min-w-0 items-center gap-3 text-left">
                        <KindBadge kind={d.kind} />
                        <span className="min-w-0">
                          <span className="block max-w-[340px] truncate font-bold hover:text-brand">{d.name}</span>
                          <span className="block max-w-[340px] truncate text-xs text-muted">
                            {d.kind === "url" ? d.source_url : `${bytes(d.size)}${d.pages ? ` · ${d.pages} стр.` : ""}`} · версия {d.version}
                          </span>
                        </span>
                      </button>
                    </td>
                    <td className="px-3 py-3">
                      <StatusBadge d={d} />
                      {d.status === "error" && <div className="mt-1 max-w-[220px] truncate text-xs text-red-500" title={d.error}>{d.error}</div>}
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-extrabold tnum">{d.chunks}</span>
                      {d.version > 1 && d.reused > 0 && <div className="text-[11px] text-muted" title="Фрагменты, текст которых не изменился: эмбеддинги взяты из прошлой версии">{d.reused} без пересчёта</div>}
                    </td>
                    <td className="px-3 py-3 text-right tnum text-muted">{num(d.tokens)}</td>
                    <td className="px-3 py-3 text-muted">{ago(d.updated_at)}</td>
                    <td className="px-5 py-3">
                      <div className="flex justify-end gap-1">
                        <button title="Фрагменты" onClick={() => setOpen(d)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-slate-100 hover:text-ink"><Layers className="size-4" /></button>
                        <a title="Скачать исходник" href={withToken(`/api/admin/documents/${d.id}/file`)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-slate-100 hover:text-ink"><Download className="size-4" /></a>
                        <button title="Переиндексировать" onClick={() => reindex(d)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-slate-100 hover:text-ink"><RefreshCw className="size-4" /></button>
                        <button title="Удалить" onClick={() => setConfirm(d)} className="grid size-8 place-items-center rounded-lg text-muted hover:bg-red-50 hover:text-red-600"><Trash2 className="size-4" /></button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <div className="mt-3 text-xs text-muted">
        Фрагменты по {system?.limits.chunk_tokens} токенов с перекрытием {system?.limits.chunk_overlap}. Границы страниц и разделов не смешиваются, поэтому у каждого ответа есть точный источник.
      </div>

      <ChunksModal doc={open} onClose={() => setOpen(null)} />
      <Modal open={!!confirm} onClose={() => setConfirm(null)} title="Удалить документ?">
        <p className="text-sm text-muted">«{confirm?.name}» и все его фрагменты ({confirm?.chunks}) будут удалены. Бот перестанет отвечать по этому документу.</p>
        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={() => setConfirm(null)}>Отмена</Button>
          <Button variant="danger" icon={<Trash2 className="size-4" />} onClick={() => confirm && remove(confirm)}>Удалить</Button>
        </div>
      </Modal>
    </>
  );
}

function ChunksModal({ doc, onClose }: { doc: Doc | null; onClose: () => void }) {
  const [data, setData] = useState<any>(null);
  const [q, setQ] = useState("");
  useEffect(() => {
    if (!doc) { setData(null); setQ(""); return; }
    const t = setTimeout(() => api(`/api/admin/documents/${doc.id}/chunks?q=${encodeURIComponent(q)}`).then(setData), q ? 250 : 0);
    return () => clearTimeout(t);
  }, [doc, q]);
  return (
    <Modal open={!!doc} onClose={onClose} title={doc?.name ?? ""} wide>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="relative min-w-[240px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
          <input className={`${inputCls} pl-9`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Найти в тексте фрагментов" />
        </div>
        {data && <span className="text-sm text-muted">{data.chunks.length} фрагм. · модель {data.document.embed_model || "-"}</span>}
      </div>
      <div className="max-h-[66vh] space-y-2 overflow-y-auto pr-1">
        {!data && <div className="skeleton h-24" />}
        {data?.chunks.map((c: any) => (
          <div key={c.id} className="rounded-2xl border border-line p-4">
            <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs font-bold text-muted">
              <span className="rounded-md bg-slate-100 px-1.5 py-0.5 text-ink">#{c.ord + 1}</span>
              <span>{c.source}</span><span>·</span><span>{c.tokens} ток.</span>
              {!c.has_vector && <span className="rounded-md bg-amber-50 px-1.5 py-0.5 text-amber-700">без вектора</span>}
            </div>
            <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">{c.text}</div>
          </div>
        ))}
        {data && data.chunks.length === 0 && <Empty>Ничего не найдено</Empty>}
      </div>
    </Modal>
  );
}
