/**
 * AskDocs: виджет ИИ-консультанта для любого сайта.
 *
 *   <script src="https://ваш-сервер/widget.js" data-bot="promkarkas" async></script>
 *
 * Атрибуты: data-bot (id бота, обязателен), data-open="1" (открыть сразу), data-api (адрес сервера,
 * по умолчанию тот, откуда загружен скрипт). API для сайта: window.AskDocs.open() / close() / ask("вопрос").
 * Стили живут в Shadow DOM и не конфликтуют со стилями сайта.
 */
import { renderMarkdown, escapeHtml } from "../lib/markdown";
import { readSse, type ChatEvent, type Source } from "../lib/sse";

type Config = {
  id: string; company: string; title: string; subtitle: string; greeting: string; color: string; avatar: string;
  position: "left" | "right"; launcher_text: string; suggestions: string[]; lead_title: string; privacy_url: string;
  show_sources: boolean;
};

const script = (document.currentScript as HTMLScriptElement | null) ||
  (document.querySelector("script[data-bot][src*='widget']") as HTMLScriptElement | null);

const ICON = {
  chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/><path d="M8.5 10.5h7M8.5 13.5h4"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h13M13 6l6 6-6 6"/></svg>',
  doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>',
  reset: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>',
  ok: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
};

const CSS = `
:host{all:initial}
*{box-sizing:border-box;font-family:Manrope,Inter,"Segoe UI",Roboto,system-ui,-apple-system,sans-serif}
.root{--c:#ea580c;--c-soft:color-mix(in srgb,var(--c) 10%,#fff);--c-line:color-mix(in srgb,var(--c) 30%,#fff);position:fixed;bottom:20px;z-index:2147483000;color:#0f172a;font-size:14.5px;line-height:1.5}
.root.right{right:20px}.root.left{left:20px}
.launch{display:flex;align-items:center;gap:10px;flex-direction:row-reverse}
.root.left .launch{flex-direction:row}
.fab{width:62px;height:62px;border-radius:50%;border:0;background:var(--c);color:#fff;cursor:pointer;display:grid;place-items:center;box-shadow:0 12px 30px -8px color-mix(in srgb,var(--c) 70%,transparent),0 4px 12px rgba(15,23,42,.18);transition:transform .2s}
.fab:hover{transform:scale(1.06)}.fab svg{width:28px;height:28px}
.pill{background:#fff;border-radius:16px;padding:10px 14px;font-weight:700;font-size:14px;box-shadow:0 10px 30px rgba(15,23,42,.16);cursor:pointer;animation:pop .4s .8s both;max-width:230px}
.pill small{display:block;font-weight:500;color:#64748b;font-size:12.5px}
.panel{position:absolute;bottom:0;width:390px;height:min(640px,calc(100vh - 40px));background:#f8fafc;border-radius:22px;box-shadow:0 30px 70px -20px rgba(15,23,42,.45),0 0 0 1px rgba(15,23,42,.06);display:flex;flex-direction:column;overflow:hidden;transform-origin:bottom right;animation:open .28s cubic-bezier(.2,.8,.2,1)}
.root.right .panel{right:0}.root.left .panel{left:0;transform-origin:bottom left}
.hd{background:var(--c);color:#fff;padding:16px 16px 18px;display:flex;align-items:center;gap:12px;position:relative}
.hd:after{content:"";position:absolute;inset:auto 0 -1px 0;height:14px;background:#f8fafc;border-radius:16px 16px 0 0}
.av{width:44px;height:44px;border-radius:14px;background:rgba(255,255,255,.2);display:grid;place-items:center;font-weight:800;font-size:19px;flex:none;overflow:hidden;position:relative}
.av img{width:100%;height:100%;object-fit:cover}
.av i{position:absolute;right:-1px;bottom:-1px;width:12px;height:12px;border-radius:50%;background:#22c55e;border:2px solid var(--c)}
.ttl{flex:1;min-width:0}.ttl b{display:block;font-size:16px;font-weight:800;letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ttl span{display:block;font-size:12.5px;opacity:.85;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ib{width:34px;height:34px;border-radius:10px;border:0;background:rgba(255,255,255,.16);color:#fff;display:grid;place-items:center;cursor:pointer;flex:none}
.ib:hover{background:rgba(255,255,255,.28)}.ib svg{width:17px;height:17px}
.body{flex:1;overflow-y:auto;padding:14px 14px 6px;scrollbar-width:thin;scrollbar-color:#cbd5e1 transparent}
.msg{display:flex;margin:8px 0;animation:rise .25s both}
.msg.u{justify-content:flex-end}
.b{max-width:86%;padding:10px 13px;border-radius:16px;word-wrap:break-word;overflow-wrap:anywhere}
.msg.a .b{background:#fff;border:1px solid #e5e7eb;border-bottom-left-radius:6px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.msg.u .b{background:var(--c);color:#fff;border-bottom-right-radius:6px;white-space:pre-wrap}
.b p{margin:0 0 .45em}.b p:last-child{margin:0}.b ul{margin:.2em 0 .45em;padding-left:1.15em}.b li{margin:.12em 0}.b strong{font-weight:800}
.src{margin-top:8px;padding-top:7px;border-top:1px dashed #e5e7eb;font-size:12px;color:#64748b;display:flex;gap:6px;align-items:flex-start}
.src svg{width:14px;height:14px;flex:none;margin-top:2px;color:var(--c)}
.src b{color:#334155;font-weight:700}
.typing{display:inline-flex;gap:4px;padding:4px 2px}.typing i{width:7px;height:7px;border-radius:50%;background:#94a3b8;animation:blink 1.2s infinite}
.typing i:nth-child(2){animation-delay:.15s}.typing i:nth-child(3){animation-delay:.3s}
.cursor:after{content:"";display:inline-block;width:7px;height:15px;margin-left:2px;vertical-align:-2px;background:var(--c);border-radius:2px;animation:blink 1s infinite}
.chips{display:flex;flex-wrap:wrap;gap:7px;margin:6px 0 10px}
.chip{border:1px solid var(--c-line);background:#fff;color:#0f172a;border-radius:999px;padding:7px 12px;font-size:13px;font-weight:700;cursor:pointer;transition:all .15s}
.chip:hover{background:var(--c-soft);border-color:var(--c)}
.note{text-align:center;font-size:12.5px;color:#64748b;margin:10px 18px}
.note.err{color:#b91c1c}
.card{background:#fff;border:1px solid var(--c-line);border-radius:16px;padding:14px;margin:8px 0 10px;box-shadow:0 8px 20px -14px color-mix(in srgb,var(--c) 60%,transparent);animation:rise .3s both}
.card h4{margin:0 0 10px;font-size:14.5px;font-weight:800}
.card input,.card textarea{width:100%;border:1px solid #e2e8f0;border-radius:11px;padding:9px 11px;font-size:14px;margin-bottom:8px;outline:none;background:#fff;color:#0f172a;resize:none}
.card input:focus,.card textarea:focus,.inp textarea:focus{border-color:var(--c);box-shadow:0 0 0 3px color-mix(in srgb,var(--c) 18%,transparent)}
.card .hp{position:absolute;left:-9999px;opacity:0;height:0;width:0}
.btn{width:100%;border:0;border-radius:12px;background:var(--c);color:#fff;font-weight:800;font-size:14px;padding:11px;cursor:pointer}
.btn:disabled{opacity:.6}
.fine{font-size:11.5px;color:#94a3b8;margin-top:8px}.fine a{color:inherit}
.okc{display:flex;gap:10px;align-items:center}.okc span{width:36px;height:36px;border-radius:50%;background:#dcfce7;color:#16a34a;display:grid;place-items:center;flex:none}
.okc svg{width:20px;height:20px}.okc b{display:block}.okc small{color:#64748b}
.ferr{color:#b91c1c;font-size:12.5px;margin:-2px 0 8px}
.ft{padding:10px 12px 12px;background:#fff;border-top:1px solid #eef0f4}
.inp{display:flex;gap:8px;align-items:flex-end}
.inp textarea{flex:1;border:1px solid #e2e8f0;border-radius:14px;padding:10px 12px;font-size:14.5px;resize:none;outline:none;max-height:110px;min-height:44px;line-height:1.4;color:#0f172a;background:#fff}
.send{width:44px;height:44px;border-radius:14px;border:0;background:var(--c);color:#fff;display:grid;place-items:center;cursor:pointer;flex:none;transition:opacity .15s}
.send:disabled{opacity:.45;cursor:default}.send svg{width:20px;height:20px}
.pw{text-align:center;font-size:11px;color:#94a3b8;margin-top:7px}
@keyframes open{from{opacity:0;transform:translateY(16px) scale(.96)}to{opacity:1;transform:none}}
@keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes pop{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes blink{0%,100%{opacity:.25}50%{opacity:1}}
@media (max-width:480px){.root{bottom:14px}.root.right{right:14px}.root.left{left:14px}
.panel{position:fixed;inset:0;width:auto;height:auto;border-radius:0;animation:none}.pill{display:none}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
`;

class AskDocsWidget {
  bot: string;
  api: string;
  cfg!: Config;
  host: HTMLElement;
  root: ShadowRoot;
  wrap!: HTMLDivElement;
  body!: HTMLDivElement;
  input!: HTMLTextAreaElement;
  sendBtn!: HTMLButtonElement;
  isOpen = false;
  busy = false;
  convId: string | null;
  formShown = false;
  leadSent = false;
  lastQuestion = "";

  constructor(bot: string, api: string) {
    this.bot = bot;
    this.api = api.replace(/\/$/, "");
    this.convId = this.store("conv");
    this.leadSent = this.store("lead") === "1";
    this.host = document.createElement("div");
    this.host.id = "askdocs-widget";
    this.root = this.host.attachShadow({ mode: "open" });
    document.body.appendChild(this.host);
  }

  store(k: string, v?: string | null): string | null {
    const key = `askdocs:${this.bot}:${k}`;
    try {
      if (v === undefined) return localStorage.getItem(key);
      if (v === null) localStorage.removeItem(key);
      else localStorage.setItem(key, v);
    } catch { /* приватный режим браузера */ }
    return null;
  }

  async init(autoOpen: boolean) {
    try {
      const r = await fetch(`${this.api}/api/v1/bots/${encodeURIComponent(this.bot)}/config`);
      if (!r.ok) throw new Error(String(r.status));
      this.cfg = await r.json();
    } catch (e) {
      console.warn("[AskDocs] не удалось загрузить настройки бота", e);
      return;
    }
    const style = document.createElement("style");
    style.textContent = CSS;
    this.wrap = document.createElement("div");
    this.wrap.className = `root ${this.cfg.position === "left" ? "left" : "right"}`;
    this.wrap.style.setProperty("--c", this.cfg.color || "#ea580c");
    this.root.append(style, this.wrap);
    this.renderLauncher();
    if (autoOpen || this.store("open") === "1") this.open();
  }

  avatar(): string {
    const c = this.cfg;
    const inner = c.avatar ? `<img src="${escapeHtml(c.avatar)}" alt="">` : escapeHtml((c.company || c.title || "?").trim()[0]?.toUpperCase() || "?");
    return `<div class="av">${inner}<i></i></div>`;
  }

  renderLauncher() {
    this.isOpen = false;
    const seen = this.store("seen") === "1";
    this.wrap.innerHTML = `<div class="launch"><button class="fab" aria-label="${escapeHtml(this.cfg.launcher_text)}">${ICON.chat}</button>${
      seen ? "" : `<div class="pill">${escapeHtml(this.cfg.launcher_text)}<small>${escapeHtml(this.cfg.subtitle)}</small></div>`}</div>`;
    this.wrap.querySelector(".fab")!.addEventListener("click", () => this.open());
    this.wrap.querySelector(".pill")?.addEventListener("click", () => this.open());
  }

  async open() {
    if (this.isOpen || !this.cfg) return;
    this.isOpen = true;
    this.store("seen", "1");
    this.store("open", "1");
    const c = this.cfg;
    this.wrap.innerHTML = `
      <div class="panel" role="dialog" aria-label="${escapeHtml(c.title)}">
        <div class="hd">${this.avatar()}<div class="ttl"><b>${escapeHtml(c.title)}</b><span>${escapeHtml(c.subtitle)}</span></div>
          <button class="ib" data-a="reset" title="Новый диалог">${ICON.reset}</button>
          <button class="ib" data-a="close" title="Свернуть">${ICON.close}</button></div>
        <div class="body" aria-live="polite"></div>
        <div class="ft"><div class="inp"><textarea rows="1" maxlength="1000" placeholder="Напишите вопрос…"></textarea>
          <button class="send" aria-label="Отправить" disabled>${ICON.send}</button></div>
          <div class="pw">ИИ отвечает по документам компании и может ошибаться</div></div>
      </div>`;
    this.body = this.wrap.querySelector(".body")!;
    this.input = this.wrap.querySelector("textarea")!;
    this.sendBtn = this.wrap.querySelector(".send")!;
    this.wrap.querySelector('[data-a="close"]')!.addEventListener("click", () => this.close());
    this.wrap.querySelector('[data-a="reset"]')!.addEventListener("click", () => this.reset());
    this.input.addEventListener("input", () => this.autosize());
    this.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this.submit(); }
    });
    this.sendBtn.addEventListener("click", () => this.submit());
    await this.restore();
    setTimeout(() => this.input?.focus(), 60);
  }

  close() {
    this.store("open", null);
    this.renderLauncher();
  }

  reset() {
    this.convId = null;
    this.store("conv", null);
    this.formShown = false;
    this.body.innerHTML = "";
    this.greet(true);
  }

  autosize() {
    this.input.style.height = "auto";
    this.input.style.height = `${Math.min(110, this.input.scrollHeight)}px`;
    this.sendBtn.disabled = this.busy || !this.input.value.trim();
  }

  scroll() {
    this.body.scrollTop = this.body.scrollHeight;
  }

  greet(withChips: boolean) {
    this.addBot(this.cfg.greeting);
    if (withChips && this.cfg.suggestions?.length) {
      const chips = document.createElement("div");
      chips.className = "chips";
      for (const s of this.cfg.suggestions) {
        const b = document.createElement("button");
        b.className = "chip";
        b.textContent = s;
        b.addEventListener("click", () => { chips.remove(); this.ask(s); });
        chips.appendChild(b);
      }
      this.body.appendChild(chips);
    }
  }

  async restore() {
    if (this.convId) {
      try {
        const r = await fetch(`${this.api}/api/v1/bots/${encodeURIComponent(this.bot)}/conversations/${this.convId}`);
        if (r.ok) {
          const d = await r.json();
          this.addBot(this.cfg.greeting);
          for (const m of d.messages) {
            if (m.role === "user") this.addUser(m.text);
            else this.addBot(m.text, m.sources);
          }
          this.scroll();
          return;
        }
      } catch { /* сервер недоступен: начнём заново */ }
      this.convId = null;
      this.store("conv", null);
    }
    this.greet(true);
  }

  addUser(text: string) {
    const el = document.createElement("div");
    el.className = "msg u";
    el.innerHTML = `<div class="b"></div>`;
    el.querySelector(".b")!.textContent = text;
    this.body.appendChild(el);
    this.scroll();
  }

  addBot(text: string, sources?: Source[]): HTMLDivElement {
    const el = document.createElement("div");
    el.className = "msg a";
    el.innerHTML = `<div class="b">${text ? renderMarkdown(text) : '<span class="typing"><i></i><i></i><i></i></span>'}</div>`;
    const b = el.querySelector(".b") as HTMLDivElement;
    if (sources?.length) this.addSources(b, sources);
    this.body.appendChild(el);
    this.scroll();
    return b;
  }

  addSources(b: HTMLElement, sources: Source[]) {
    if (!this.cfg.show_sources || !sources.length) return;
    const s = document.createElement("div");
    s.className = "src";
    s.innerHTML = `${ICON.doc}<div>Источник: ${sources.map((x) => `<b>${escapeHtml(x.source)}</b>`).join("; ")}</div>`;
    b.appendChild(s);
  }

  note(text: string, err = false) {
    const n = document.createElement("div");
    n.className = `note${err ? " err" : ""}`;
    n.textContent = text;
    this.body.appendChild(n);
    this.scroll();
  }

  submit() {
    const t = this.input.value.trim();
    if (!t || this.busy) return;
    this.input.value = "";
    this.autosize();
    this.ask(t);
  }

  async ask(text: string) {
    if (!this.isOpen) await this.open();
    if (this.busy) return;
    this.body.querySelector(".chips")?.remove();
    this.busy = true;
    this.sendBtn.disabled = true;
    this.lastQuestion = text;
    this.addUser(text);
    const bubble = this.addBot("");
    let answer = "";
    let sources: Source[] = [];
    let action: ChatEvent | null = null;
    try {
      const resp = await fetch(`${this.api}/api/v1/bots/${encodeURIComponent(this.bot)}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, conversation_id: this.convId, page_url: location.pathname + location.hash }),
      });
      if (!resp.ok) {
        let msg = "Не получилось отправить сообщение. Попробуйте ещё раз.";
        try {
          const d = await resp.json();
          msg = typeof d.detail === "string" ? d.detail : d.detail?.message || msg;
        } catch { /* не JSON */ }
        bubble.closest(".msg")?.remove();
        this.note(msg, true);
        return;
      }
      await readSse(resp, (e) => {
        if (e.type === "meta") {
          this.convId = e.conversation_id;
          this.store("conv", e.conversation_id);
        } else if (e.type === "delta" || e.type === "replace") {
          answer = e.type === "delta" ? answer + e.text : e.text;
          bubble.innerHTML = renderMarkdown(answer);
          bubble.classList.add("cursor");
          this.scroll();
        } else if (e.type === "sources") {
          sources = e.items;
        } else if (e.type === "action") {
          action = e;
        } else if (e.type === "error") {
          answer = answer || e.message;
          bubble.innerHTML = renderMarkdown(answer);
        }
      });
      bubble.classList.remove("cursor");
      if (!answer) bubble.innerHTML = renderMarkdown("Не получилось ответить. Попробуйте переформулировать вопрос.");
      this.addSources(bubble, sources);
      const act = action as ChatEvent | null;
      if (act && act.type === "action") {
        if (act.action === "lead_created") { this.leadSent = true; this.store("lead", "1"); }
        if (act.action === "show_form" && !this.formShown) this.showForm();
      }
    } catch {
      bubble.closest(".msg")?.remove();
      this.note("Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.", true);
    } finally {
      this.busy = false;
      this.autosize();
      this.scroll();
    }
  }

  showForm() {
    this.formShown = true;
    const c = this.cfg;
    const card = document.createElement("form");
    card.className = "card";
    card.noValidate = true;
    card.innerHTML = `<h4>${escapeHtml(c.lead_title)}</h4>
      <input name="name" placeholder="Имя" autocomplete="name" maxlength="120">
      <input name="phone" placeholder="Телефон или Telegram" autocomplete="tel" inputmode="tel" maxlength="60">
      <textarea name="comment" rows="2" maxlength="2000" placeholder="Что нужно рассчитать?"></textarea>
      <input class="hp" name="website" tabindex="-1" autocomplete="off">
      <div class="ferr" hidden></div>
      <button class="btn" type="submit">Отправить менеджеру</button>
      <div class="fine">Нажимая кнопку, вы соглашаетесь на обработку контактных данных${c.privacy_url ? ` (<a href="${escapeHtml(c.privacy_url)}" target="_blank" rel="noopener">политика</a>)` : ""}.</div>`;
    (card.querySelector('[name="comment"]') as HTMLTextAreaElement).value = this.lastQuestion;
    card.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = new FormData(card);
      const err = card.querySelector(".ferr") as HTMLDivElement;
      const phone = String(f.get("phone") || "").trim();
      if (phone.replace(/\D/g, "").length < 10 && !/^@\w{5,}$/.test(phone) && !/@.+\./.test(phone)) {
        err.textContent = "Укажите телефон, Telegram @username или e-mail";
        err.hidden = false;
        return;
      }
      const btn = card.querySelector(".btn") as HTMLButtonElement;
      btn.disabled = true;
      btn.textContent = "Отправляю…";
      try {
        const isEmail = /@.+\./.test(phone) && !phone.startsWith("@");
        const r = await fetch(`${this.api}/api/v1/bots/${encodeURIComponent(this.bot)}/leads`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: f.get("name"), phone: isEmail ? "" : phone, email: isEmail ? phone : "",
                                 comment: f.get("comment"), website: f.get("website"), conversation_id: this.convId }),
        });
        if (!r.ok) {
          const d = await r.json().catch(() => ({}));
          throw new Error(typeof d.detail === "string" ? d.detail : "Не получилось отправить");
        }
        this.leadSent = true;
        this.store("lead", "1");
        card.innerHTML = `<div class="okc"><span>${ICON.ok}</span><div><b>Заявка отправлена</b><small>Менеджер свяжется с вами в рабочее время</small></div></div>`;
      } catch (ex: any) {
        err.textContent = ex?.message || "Не получилось отправить";
        err.hidden = false;
        btn.disabled = false;
        btn.textContent = "Отправить менеджеру";
      }
    });
    this.body.appendChild(card);
    this.scroll();
  }
}

(function boot() {
  if (!script || (window as any).AskDocs?.ready) return;
  const bot = script.dataset.bot;
  if (!bot) {
    console.warn("[AskDocs] не указан data-bot");
    return;
  }
  const api = script.dataset.api || new URL(script.src, location.href).origin;
  const w = new AskDocsWidget(bot, api);
  (window as any).AskDocs = {
    ready: true,
    open: () => w.open(),
    close: () => w.close(),
    ask: (q: string) => w.ask(q),
  };
  const start = () => w.init(script.dataset.open === "1" || /[?&]askdocs=open/.test(location.search));
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
