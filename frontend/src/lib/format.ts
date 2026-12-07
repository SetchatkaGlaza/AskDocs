const nf = (d: number) => new Intl.NumberFormat("ru-RU", { minimumFractionDigits: d, maximumFractionDigits: d });

/** 12 345,6 - неразрывный пробел между разрядами заменён обычным, чтобы не ломать таблицы */
export function num(v: number, d = 0): string {
  return nf(d).format(Number.isFinite(v) ? v : 0).replace(/\u00a0/g, " ");
}

/** Рубли: копейки показываем только для малых сумм (стоимость одного ответа модели) */
export function rub(v: number): string {
  if (Math.abs(v) < 1 && v !== 0) return `${num(v, 3)} ₽`;
  if (Math.abs(v) < 100) return `${num(v, 2)} ₽`;
  return `${num(v, 0)} ₽`;
}

export function tokens(v: number): string {
  if (v >= 1e6) return `${num(v / 1e6, 2)} млн`;
  if (v >= 1e5) return `${num(v / 1e3, 0)} тыс.`;
  if (v >= 1e4) return `${num(v / 1e3, 1)} тыс.`;
  return num(v);
}

export function bytes(v: number): string {
  if (v >= 1048576) return `${num(v / 1048576, 1)} МБ`;
  if (v >= 1024) return `${num(v / 1024, 0)} КБ`;
  return `${v} Б`;
}

export function dateTime(iso: string) {
  return new Date(iso).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}
export function dateShort(iso: string) {
  return new Date(iso).toLocaleDateString("ru-RU", { day: "numeric", month: "short" });
}
export function time(iso: string) {
  return new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}
export function ago(iso: string, now = Date.now()) {
  const s = (now - new Date(iso).getTime()) / 1000;
  if (s < 60) return "только что";
  if (s < 3600) return `${Math.floor(s / 60)} мин назад`;
  if (s < 86400) return `${Math.floor(s / 3600)} ч назад`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "вчера" : `${d} дн назад`;
}

/** Изменение к прошлому периоду: +12% / -5% / null, если сравнивать не с чем */
export function delta(cur: number, prev: number): number | null {
  if (!prev) return null;
  return Math.round(((cur - prev) / prev) * 100);
}

export function plural(n: number, one: string, few: string, many: string) {
  const a = Math.abs(n) % 100, b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  if (b === 1) return one;
  return many;
}
