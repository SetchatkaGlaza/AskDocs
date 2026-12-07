import { Bell, Database, KeyRound, Loader2, PlugZap, RotateCcw, Save, Send, SlidersHorizontal, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { num, tokens } from "../lib/format";
import { useBot } from "./bot";
import { Button, Card, Field, inputCls, PageHead, Toggle, useToast } from "./ui";

type Model = { id: string; name: string; price_in: number | null; price_out: number | null; context: number | null };

const price = (v: number | null) => (v === null || v === undefined ? "?" : num(Number(v), Number(v) < 10 ? 2 : 1));

export default function SettingsPage() {
  const { refresh, system } = useBot();
  const toast = useToast();
  const [ai, setAi] = useState<any>(null);
  const [key, setKey] = useState("");
  const [n, setN] = useState<any>(null);
  const [chatModels, setChatModels] = useState<Model[]>([]);
  const [embedModels, setEmbedModels] = useState<Model[]>([]);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    api("/api/admin/settings/ai").then(setAi);
    api("/api/admin/settings/notify").then(setN);
    api<Model[]>("/api/admin/models?kind=chat").then(setChatModels).catch(() => {});
    api<Model[]>("/api/admin/models?kind=embedding").then(setEmbedModels).catch(() => {});
  }, []);
  if (!ai || !n) return <div className="skeleton h-96" />;

  async function saveAi(extra: any = {}) {
    setBusy("ai");
    try {
      const body: any = { chat_model: ai.chat_model, embed_model: ai.embed_model, threshold: ai.threshold,
                          daily_token_budget: ai.daily_token_budget, temperature: ai.temperature, ...extra };
      if (key.trim()) body.api_key = key.trim();
      const before = ai.embed_model;
      const r = await api("/api/admin/settings/ai", { method: "PUT", json: body });
      setAi(r);
      setKey("");
      toast(body.api_key !== undefined ? (body.api_key ? "Ключ сохранён" : "Ключ удалён: включён демо-режим") : "Сохранено");
      if (r.embed_model !== before || body.api_key !== undefined) toast("Переиндексируйте базу знаний под новую модель эмбеддингов");
      refresh();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy("");
    }
  }
  async function testKey() {
    setBusy("test");
    try {
      if (key.trim()) await saveAi();
      const r = await api("/api/admin/settings/ai/test", { method: "POST" });
      toast(`Polza AI отвечает: ${r.model}, ${r.dims} измерений, ${r.ms} мс`);
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy("");
    }
  }
  async function saveNotify(test = false) {
    setBusy(test ? "tg" : "n");
    try {
      setN(await api("/api/admin/settings/notify", { method: "PUT", json: n }));
      if (test) {
        await api("/api/admin/settings/notify/test", { method: "POST" });
        toast("Тестовое сообщение отправлено в Telegram");
      } else toast("Сохранено");
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy("");
    }
  }
  async function reset() {
    if (!confirm("Пересоздать демо-данные? Диалоги, заявки и документы вернутся к исходным. Ключ и Telegram сохранятся.")) return;
    setBusy("reset");
    try {
      await api("/api/admin/demo/reset", { method: "POST" });
      toast("Демо-данные восстановлены");
      setTimeout(() => location.reload(), 700);
    } catch (e: any) {
      toast(e.message, "err");
      setBusy("");
    }
  }

  const cm = chatModels.find((m) => m.id === ai.chat_model);
  const em = embedModels.find((m) => m.id === ai.embed_model);
  // примерная цена одного ответа: ~2 500 токенов контекста + 250 токенов ответа
  const perAnswer = cm && cm.price_in !== null && cm.price_out !== null ? (2500 * Number(cm.price_in) + 250 * Number(cm.price_out)) / 1e6 : null;

  return (
    <>
      <PageHead title="Настройки ИИ" sub="Ключ Polza AI, модели, порог похожести и уведомления в Telegram" />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card className="p-5 sm:p-6">
            <div className="mb-1 flex items-center gap-2 font-extrabold"><KeyRound className="size-5 text-brand" /> Ключ Polza AI</div>
            <p className="mb-4 text-sm text-muted">Один ключ на ответы и эмбеддинги. Оплата в рублях, модели OpenAI, Anthropic, Google, DeepSeek, GigaChat. Ключ хранится на сервере и не попадает в браузер посетителя.</p>
            <div className={`mb-4 flex items-center gap-3 rounded-2xl p-3.5 text-sm ${ai.has_key ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}>
              {ai.has_key ? <PlugZap className="size-5 flex-none" /> : <Sparkles className="size-5 flex-none" />}
              <div className="flex-1">
                {ai.has_key
                  ? <><b>Подключено</b>: {ai.key_mask} {ai.key_source === "env" ? "(из файла .env)" : "(указан в админке)"}</>
                  : <><b>Демо-режим.</b> Поиск по документам работает локально, ответ собирается из найденных фрагментов без нейросети.</>}
              </div>
              {ai.has_key && ai.key_source === "admin" && <Button variant="ghost" onClick={() => saveAi({ api_key: "" })}>Удалить</Button>}
            </div>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input className={inputCls} type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={ai.has_key ? "Новый ключ, чтобы заменить" : "Вставьте ключ API"} autoComplete="off" />
              <Button busy={busy === "test"} className="whitespace-nowrap" icon={<PlugZap className="size-4" />} onClick={testKey} disabled={!ai.has_key && !key.trim()}>Проверить</Button>
              <Button variant="primary" className="whitespace-nowrap" busy={busy === "ai"} onClick={() => saveAi()} disabled={!key.trim()}>Сохранить ключ</Button>
            </div>
            <div className="mt-2 text-xs text-slate-400">Ключ создаётся в личном кабинете polza.ai. Можно также указать POLZA_API_KEY в файле .env.</div>
          </Card>

          <Card className="space-y-4 p-5 sm:p-6">
            <div className="flex items-center gap-2 font-extrabold"><SlidersHorizontal className="size-5 text-brand" /> Модели и поиск</div>
            <Field label="Модель для ответов" hint={cm ? `${price(cm.price_in)} ₽ / ${price(cm.price_out)} ₽ за 1 млн токенов (вход / выход)${perAnswer !== null ? ` · один ответ примерно ${num(perAnswer, 3)} ₽` : ""}` : "Список моделей с поддержкой function calling, цены из Polza"}>
              <ModelSelect value={ai.chat_model} models={chatModels} onChange={(v) => setAi({ ...ai, chat_model: v })} fallback={ai.defaults.chat_model} />
            </Field>
            <Field label="Модель эмбеддингов" hint={em ? `${price(em.price_in)} ₽ за 1 млн токенов. После смены модели нужна переиндексация базы знаний.` : "После смены модели нужна переиндексация базы знаний"}>
              <ModelSelect value={ai.embed_model} models={embedModels} onChange={(v) => setAi({ ...ai, embed_model: v })} fallback={ai.defaults.embed_model} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={`Порог похожести: ${ai.threshold ? ai.threshold.toFixed(2) : "авто"}`} hint="Ниже порога бот не отвечает сам, а зовёт менеджера. Подбирайте в песочнице.">
                <div className="flex items-center gap-3 pt-2">
                  <input type="range" min={0} max={0.7} step={0.01} value={ai.threshold} onChange={(e) => setAi({ ...ai, threshold: Number(e.target.value) })} className="flex-1 accent-[var(--color-brand)]" />
                  <button onClick={() => setAi({ ...ai, threshold: 0 })} className="text-xs font-bold text-brand">авто</button>
                </div>
              </Field>
              <Field label={`Температура: ${num(ai.temperature, 1)}`} hint="0,2 = точные ответы по документам, без фантазий">
                <input type="range" min={0} max={1} step={0.1} value={ai.temperature} onChange={(e) => setAi({ ...ai, temperature: Number(e.target.value) })} className="mt-3 w-full accent-[var(--color-brand)]" />
              </Field>
            </div>
            <Field label="Дневной лимит токенов" hint={`Сегодня использовано ${tokens(system?.used_today ?? 0)}. После лимита бот отвечает без нейросети и продолжает собирать заявки.`}>
              <input type="number" min={0} step={10000} className={inputCls} value={ai.daily_token_budget} onChange={(e) => setAi({ ...ai, daily_token_budget: Number(e.target.value) })} />
            </Field>
            <Button variant="primary" busy={busy === "ai"} icon={<Save className="size-4" />} onClick={() => saveAi()}>Сохранить</Button>
          </Card>
        </div>

        <div className="space-y-4">
          <Card className="space-y-4 p-5 sm:p-6">
            <div className="flex items-center gap-2 font-extrabold"><Bell className="size-5 text-brand" /> Уведомления в Telegram</div>
            <p className="text-sm text-muted">Создайте бота у @BotFather, добавьте его в чат менеджеров и укажите chat_id. Заявки будут приходить с текстом вопроса и ссылкой на диалог.</p>
            <Field label="Токен бота"><input className={inputCls} value={n.tg_bot_token} onChange={(e) => setN({ ...n, tg_bot_token: e.target.value })} placeholder="123456:ABC..." autoComplete="off" /></Field>
            <Field label="chat_id" hint="Для группы начинается с -100"><input className={inputCls} value={n.tg_chat_id} onChange={(e) => setN({ ...n, tg_chat_id: e.target.value })} placeholder="-1001234567890" /></Field>
            <Toggle checked={n.notify_on_lead} onChange={(v) => setN({ ...n, notify_on_lead: v })} label="Новая заявка" hint="Имя, контакт, запрос и ссылка на переписку" />
            <Toggle checked={n.notify_on_unanswered} onChange={(v) => setN({ ...n, notify_on_unanswered: v })} label="Вопрос без ответа" hint="Чтобы сразу дополнить базу знаний" />
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" busy={busy === "n"} onClick={() => saveNotify()}>Сохранить</Button>
              <Button busy={busy === "tg"} icon={<Send className="size-4" />} onClick={() => saveNotify(true)}>Отправить тест</Button>
            </div>
          </Card>
          <Card className="p-5 sm:p-6">
            <div className="mb-2 flex items-center gap-2 font-extrabold"><Database className="size-5 text-brand" /> Демо-данные</div>
            <p className="mb-4 text-sm text-muted">Вернуть исходные документы «ПромКаркас», диалоги и заявки за 30 дней. Ключ Polza и Telegram останутся.</p>
            <Button variant="danger" busy={busy === "reset"} icon={busy === "reset" ? <Loader2 className="size-4 animate-spin" /> : <RotateCcw className="size-4" />} onClick={reset}>Вернуть демо-данные</Button>
          </Card>
        </div>
      </div>
    </>
  );
}

function ModelSelect({ value, models, onChange, fallback }: { value: string; models: Model[]; onChange: (v: string) => void; fallback: string }) {
  const list = models.length ? models : [{ id: value || fallback, name: value || fallback, price_in: null, price_out: null, context: null }];
  const has = list.some((m) => m.id === value);
  return (
    <select className={inputCls} value={value} onChange={(e) => onChange(e.target.value)}>
      {!has && <option value={value}>{value}</option>}
      {list.map((m) => (
        <option key={m.id} value={m.id}>
          {m.id}{m.price_in !== null ? `  ·  ${price(m.price_in)}${m.price_out !== null && m.price_out !== undefined ? ` / ${price(m.price_out)}` : ""} ₽` : ""}{m.id === fallback ? "  (по умолчанию)" : ""}
        </option>
      ))}
    </select>
  );
}
