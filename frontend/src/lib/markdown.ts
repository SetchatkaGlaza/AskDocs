/** Мини-markdown для ответов бота: **жирный**, списки «- », абзацы. Всё прочее экранируется (без XSS). */
export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

function inline(s: string): string {
  return escapeHtml(s)
    .replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])\*([^*\n]+?)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>")
    .replace(/\[(\d+)\]/g, "");
}

export function renderMarkdown(src: string): string {
  const lines = src.replace(/\r/g, "").split("\n");
  const out: string[] = [];
  let list: string[] = [];
  let para: string[] = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; } };
  const flushList = () => { if (list.length) { out.push(`<ul>${list.map((x) => `<li>${inline(x)}</li>`).join("")}</ul>`); list = []; } };
  for (const raw of lines) {
    const line = raw.trimEnd();
    const m = line.match(/^\s*(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (m) { flushPara(); list.push(m[1]); continue; }
    if (!line.trim()) { flushPara(); flushList(); continue; }
    flushList();
    para.push(line.replace(/^#{1,6}\s+/, ""));
  }
  flushPara();
  flushList();
  return out.join("");
}

/** Слова запроса для подсветки в песочнице: «доставки» подсветит «доставка» и «доставку» (по первым буквам). */
export function highlight(text: string, query: string): string {
  const stems = Array.from(new Set(query.toLowerCase().match(/[a-zа-яё0-9]{3,}/gi) || []))
    .map((w) => w.replace(/ё/g, "е"))
    .map((w) => (w.length > 5 ? w.slice(0, w.length - 2) : w))
    .filter((w) => !["сколько", "стоит", "какая", "какой", "какие", "есть", "для"].includes(w));
  const safe = escapeHtml(text);
  if (!stems.length) return safe;
  const re = new RegExp(`(${stems.map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})[a-zа-яё0-9]*`, "gi");
  return safe.replace(re, (m) => `<mark class="hl">${m}</mark>`);
}
