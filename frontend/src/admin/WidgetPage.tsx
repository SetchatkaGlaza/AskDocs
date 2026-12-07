import { Check, Copy, ExternalLink, FileText, ImagePlus, MessageCircle, Plus, Save, Send, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useBot } from "./bot";
import { Button, Card, Field, inputCls, PageHead, Toggle, useToast } from "./ui";

const COLORS = ["#f97316", "#ea580c", "#dc2626", "#2563eb", "#0891b2", "#059669", "#7c3aed", "#0f172a"];

export default function WidgetPage() {
  const { bot, refresh } = useBot();
  const toast = useToast();
  const [b, setB] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { api(`/api/admin/bots/${bot}`).then(setB); }, [bot]);
  if (!b) return <div className="skeleton h-96" />;
  const c = b.config;
  // PUBLIC_URL не задан: подставляем адрес, по которому открыта админка
  const code = String(b.embed_code).replace('src="/', `src="${location.origin}/`);
  const set = (k: string, v: any) => setB({ ...b, config: { ...c, [k]: v } });

  async function save() {
    setBusy(true);
    try {
      setB(await api(`/api/admin/bots/${bot}`, { method: "PUT", json: { name: b.name, config: c } }));
      toast("Сохранено: виджет на сайте обновится при следующем открытии страницы");
      refresh();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  }

  function avatar(f: File) {
    if (f.size > 200_000) return toast("Картинка больше 200 КБ", "err");
    const r = new FileReader();
    r.onload = () => set("avatar", String(r.result));
    r.readAsDataURL(f);
  }

  const copy = () => {
    navigator.clipboard?.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  return (
    <>
      <PageHead title="Виджет" sub="Внешний вид чата на сайте и код для вставки">
        <a href="/demo/" target="_blank" className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-3.5 py-2.5 text-sm font-bold"><ExternalLink className="size-4" /> Демо-сайт</a>
        <Button variant="primary" busy={busy} icon={<Save className="size-4" />} onClick={save}>Сохранить</Button>
      </PageHead>

      <Card className="mb-4 p-5">
        <div className="mb-2 flex items-center justify-between gap-3">
          <div><div className="font-extrabold">Код для сайта</div><div className="text-sm text-muted">Вставьте перед закрывающим тегом &lt;/body&gt; на всех страницах. Работает на Тильде, WordPress, Битриксе и любом HTML.</div></div>
          <Button icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />} onClick={copy}>{copied ? "Скопировано" : "Копировать"}</Button>
        </div>
        <pre className="overflow-x-auto rounded-2xl bg-[#0b1020] p-4 text-[13px] text-cyan-200"><code>{code}</code></pre>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="space-y-4">
          <Card className="space-y-4 p-5 sm:p-6">
            <div className="font-extrabold">Внешний вид</div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Компания (в подсказках ИИ и Telegram)"><input className={inputCls} value={c.company} onChange={(e) => set("company", e.target.value)} /></Field>
              <Field label="Заголовок чата"><input className={inputCls} value={c.title} onChange={(e) => set("title", e.target.value)} /></Field>
              <Field label="Подзаголовок" className="sm:col-span-2"><input className={inputCls} value={c.subtitle} onChange={(e) => set("subtitle", e.target.value)} /></Field>
            </div>
            <Field label="Цвет">
              <div className="flex flex-wrap items-center gap-2">
                {COLORS.map((x) => (
                  <button key={x} onClick={() => set("color", x)} className={`grid size-9 place-items-center rounded-xl ring-offset-2 transition ${c.color === x ? "ring-2 ring-ink" : ""}`} style={{ background: x }}>{c.color === x && <Check className="size-4 text-white" />}</button>
                ))}
                <label className="flex items-center gap-2 rounded-xl border border-line px-2 py-1.5">
                  <input type="color" value={c.color} onChange={(e) => set("color", e.target.value)} className="size-6 cursor-pointer rounded border-0 bg-transparent p-0" />
                  <input value={c.color} onChange={(e) => set("color", e.target.value)} className="w-20 bg-transparent text-sm font-bold outline-none" />
                </label>
              </div>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Аватар" hint="PNG/JPG до 200 КБ. Без картинки будет первая буква компании">
                <div className="flex items-center gap-3">
                  <span className="grid size-12 place-items-center overflow-hidden rounded-2xl text-lg font-extrabold text-white" style={{ background: c.color }}>
                    {c.avatar ? <img src={c.avatar} className="size-full object-cover" /> : (c.company || "?")[0]}
                  </span>
                  <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => e.target.files?.[0] && avatar(e.target.files[0])} />
                  <Button icon={<ImagePlus className="size-4" />} onClick={() => fileRef.current?.click()}>Загрузить</Button>
                  {c.avatar && <Button variant="ghost" onClick={() => set("avatar", "")}><Trash2 className="size-4" /></Button>}
                </div>
              </Field>
              <Field label="Положение кнопки">
                <div className="inline-flex rounded-xl border border-line bg-white p-1">
                  {[["left", "Слева"], ["right", "Справа"]].map(([k, l]) => (
                    <button key={k} onClick={() => set("position", k)} className={`rounded-lg px-4 py-1.5 text-sm font-bold ${c.position === k ? "bg-ink text-white" : "text-muted"}`}>{l}</button>
                  ))}
                </div>
              </Field>
            </div>
            <Field label="Текст рядом с кнопкой"><input className={inputCls} value={c.launcher_text} onChange={(e) => set("launcher_text", e.target.value)} /></Field>
          </Card>

          <Card className="space-y-4 p-5 sm:p-6">
            <div className="font-extrabold">Тексты и поведение</div>
            <Field label="Приветствие"><textarea rows={3} className={inputCls} value={c.greeting} onChange={(e) => set("greeting", e.target.value)} /></Field>
            <Field label="Быстрые вопросы" hint="Кнопки под приветствием, до 6 штук">
              <div className="space-y-2">
                {c.suggestions.map((s: string, i: number) => (
                  <div key={i} className="flex gap-2">
                    <input className={inputCls} value={s} maxLength={80} onChange={(e) => set("suggestions", c.suggestions.map((x: string, j: number) => (j === i ? e.target.value : x)))} />
                    <Button variant="ghost" onClick={() => set("suggestions", c.suggestions.filter((_: string, j: number) => j !== i))}><X className="size-4" /></Button>
                  </div>
                ))}
                {c.suggestions.length < 6 && <Button icon={<Plus className="size-4" />} onClick={() => set("suggestions", [...c.suggestions, ""])}>Добавить вопрос</Button>}
              </div>
            </Field>
            <Field label="Ответ, если в документах ничего нет" hint="После него в чате появится форма контакта, а вопрос попадёт в «без ответа»"><textarea rows={3} className={inputCls} value={c.unanswered_text} onChange={(e) => set("unanswered_text", e.target.value)} /></Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Заголовок формы заявки"><input className={inputCls} value={c.lead_title} onChange={(e) => set("lead_title", e.target.value)} /></Field>
              <Field label="Ссылка на политику ПДн"><input className={inputCls} value={c.privacy_url} placeholder="https://company.ru/privacy" onChange={(e) => set("privacy_url", e.target.value)} /></Field>
            </div>
            <Field label="Дополнительные указания для ИИ" hint="Например: «Цены называй с НДС. На вопросы о скидках предлагай оставить телефон». Правило «отвечай только по документам» действует всегда.">
              <textarea rows={3} className={inputCls} value={c.extra_prompt} onChange={(e) => set("extra_prompt", e.target.value)} />
            </Field>
            <Toggle checked={c.show_sources} onChange={(v) => set("show_sources", v)} label="Показывать источник под ответом" hint="«Источник: Прайс-лист 2026.pdf, стр. 2»" />
          </Card>
        </div>

        <div className="xl:sticky xl:top-6 xl:self-start">
          <div className="mb-2 text-xs font-bold uppercase tracking-wide text-muted">Предпросмотр</div>
          <Preview c={c} />
        </div>
      </div>
    </>
  );
}

function Preview({ c }: { c: any }) {
  return (
    <div className="overflow-hidden rounded-[22px] bg-slate-50 shadow-[0_30px_70px_-20px_rgba(15,23,42,.35)] ring-1 ring-slate-200">
      <div className="relative flex items-center gap-3 px-4 pb-5 pt-4 text-white" style={{ background: c.color }}>
        <span className="relative grid size-11 place-items-center overflow-hidden rounded-[14px] bg-white/20 text-lg font-extrabold">
          {c.avatar ? <img src={c.avatar} className="size-full object-cover" /> : (c.company || "?")[0]}
        </span>
        <div className="min-w-0 flex-1"><div className="truncate font-extrabold">{c.title}</div><div className="truncate text-xs opacity-85">{c.subtitle}</div></div>
        <span className="grid size-8 place-items-center rounded-lg bg-white/15"><X className="size-4" /></span>
        <div className="absolute inset-x-0 -bottom-px h-3.5 rounded-t-2xl bg-slate-50" />
      </div>
      <div className="space-y-2.5 px-3.5 pb-3 pt-1 text-[14px]">
        <div className="max-w-[86%] rounded-2xl rounded-bl-md border border-slate-200 bg-white px-3 py-2.5">{c.greeting}</div>
        <div className="flex flex-wrap gap-1.5">
          {c.suggestions.filter(Boolean).map((s: string) => <span key={s} className="rounded-full border bg-white px-3 py-1.5 text-[12.5px] font-bold" style={{ borderColor: `${c.color}55` }}>{s}</span>)}
        </div>
        <div className="flex justify-end"><div className="max-w-[80%] rounded-2xl rounded-br-md px-3 py-2 text-white" style={{ background: c.color }}>Сколько стоит доставка в Череповец?</div></div>
        <div className="max-w-[86%] rounded-2xl rounded-bl-md border border-slate-200 bg-white px-3 py-2.5">
          Доставка в Череповец стоит <b>9 000 ₽ за рейс</b>, отгрузка по вторникам и пятницам.
          {c.show_sources && <div className="mt-2 flex gap-1.5 border-t border-dashed border-slate-200 pt-2 text-xs text-slate-500"><FileText className="mt-0.5 size-3.5 flex-none" style={{ color: c.color }} />Источник: <b className="text-slate-700">Доставка, оплата и гарантия.docx</b></div>}
        </div>
      </div>
      <div className="flex gap-2 border-t border-slate-100 bg-white p-3">
        <div className="flex-1 rounded-[14px] border border-slate-200 px-3 py-2.5 text-sm text-slate-400">Напишите вопрос…</div>
        <span className="grid size-11 place-items-center rounded-[14px] text-white" style={{ background: c.color }}><Send className="size-5" /></span>
      </div>
      <div className={`flex items-center gap-2 border-t border-slate-200 bg-white/60 p-3 ${c.position === "left" ? "" : "flex-row-reverse"}`}>
        <span className="grid size-12 place-items-center rounded-full text-white shadow-lg" style={{ background: c.color }}><MessageCircle className="size-6" /></span>
        <span className="rounded-2xl bg-white px-3 py-2 text-sm font-bold shadow">{c.launcher_text}</span>
      </div>
    </div>
  );
}
