import { Loader2, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-3xl border border-line bg-white shadow-[var(--shadow-card)] ${className}`}>{children}</div>;
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[26px] font-extrabold tracking-tight">{title}</h1>
        {sub && <div className="mt-1 text-sm text-muted">{sub}</div>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "soft" | "danger"; busy?: boolean; icon?: ReactNode };
export function Button({ variant = "soft", busy, icon, children, className = "", ...rest }: BtnProps) {
  const v = {
    primary: "bg-ink text-white hover:bg-ink-2 shadow-[0_8px_20px_-10px_rgba(15,23,42,.6)]",
    soft: "bg-white border border-line text-ink hover:border-slate-300",
    ghost: "text-muted hover:bg-slate-100 hover:text-ink",
    danger: "bg-red-50 text-red-600 hover:bg-red-100",
  }[variant];
  return (
    <button {...rest} disabled={busy || rest.disabled} className={`inline-flex items-center justify-center gap-2 rounded-xl px-3.5 py-2.5 text-sm font-bold transition disabled:opacity-50 ${v} ${className}`}>
      {busy ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export const inputCls = "w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm outline-none transition focus:border-brand focus:ring-4 focus:ring-brand/10";

export function Field({ label, hint, children, className = "" }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1.5 block text-[12.5px] font-bold text-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}

export const STATUS: Record<string, { label: string; cls: string; dot: string }> = {
  new: { label: "Новая", cls: "bg-indigo-50 text-indigo-700", dot: "bg-indigo-500" },
  work: { label: "В работе", cls: "bg-amber-50 text-amber-700", dot: "bg-amber-500" },
  won: { label: "Сделка", cls: "bg-emerald-50 text-emerald-700", dot: "bg-emerald-500" },
  lost: { label: "Отказ", cls: "bg-slate-100 text-slate-500", dot: "bg-slate-400" },
};

export function StatusPill({ s }: { s: string }) {
  const x = STATUS[s] ?? STATUS.new;
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ${x.cls}`}><span className={`size-1.5 rounded-full ${x.dot}`} />{x.label}</span>;
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-slate-900/45 p-4 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
          <motion.div initial={{ y: 20, opacity: 0, scale: 0.98 }} animate={{ y: 0, opacity: 1, scale: 1 }} exit={{ y: 12, opacity: 0 }} className={`relative w-full rounded-3xl bg-white p-6 shadow-[var(--shadow-pop)] ${wide ? "max-w-[1240px]" : "max-w-md"}`}>
            <div className="mb-4 flex items-center justify-between gap-4">
              <h3 className="text-lg font-extrabold">{title}</h3>
              <button onClick={onClose} className="grid size-9 place-items-center rounded-full bg-slate-100 text-muted hover:bg-slate-200"><X className="size-4" /></button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

type Toast = { id: number; text: string; tone: "ok" | "err" };
const ToastCtx = createContext<(text: string, tone?: "ok" | "err") => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, text, tone }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 3200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-5 left-1/2 z-[60] flex -translate-x-1/2 flex-col items-center gap-2">
        <AnimatePresence>
          {items.map((t) => (
            <motion.div key={t.id} initial={{ y: 16, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ opacity: 0, y: 8 }} className={`rounded-2xl px-4 py-3 text-sm font-bold shadow-[var(--shadow-pop)] ${t.tone === "ok" ? "bg-ink text-white" : "bg-red-600 text-white"}`}>{t.text}</motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-2xl border border-dashed border-line p-8 text-center text-sm text-muted">{children}</div>;
}

export function Segmented<T extends string | number>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-xl border border-line bg-white p-1">
      {items.map((i) => (
        <button key={String(i.value)} onClick={() => onChange(i.value)} className={`rounded-lg px-3 py-1.5 text-sm font-bold transition ${value === i.value ? "bg-ink text-white" : "text-muted hover:text-ink"}`}>{i.label}</button>
      ))}
    </div>
  );
}

export function Kpi({ icon: Icon, label, value, sub, tone, d }: { icon: any; label: string; value: ReactNode; sub?: ReactNode; tone: string; d?: number | null }) {
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex items-start justify-between gap-2">
        <span className={`grid size-10 place-items-center rounded-xl ${tone}`}><Icon className="size-5" /></span>
        {d !== undefined && d !== null && (
          <span className={`rounded-full px-2 py-0.5 text-xs font-extrabold ${d >= 0 ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-600"}`}>{d > 0 ? "+" : ""}{d}%</span>
        )}
      </div>
      <div className="mt-3 whitespace-nowrap text-[20px] font-extrabold tracking-tight tnum sm:text-[24px]">{value}</div>
      <div className="text-[13px] font-semibold text-muted">{label}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-400">{sub}</div>}
    </Card>
  );
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className={`relative mt-0.5 h-6 w-11 flex-none rounded-full transition ${checked ? "bg-brand" : "bg-slate-200"}`}>
        <span className={`absolute top-0.5 size-5 rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-0.5"}`} />
      </button>
      <span><span className="block text-sm font-bold">{label}</span>{hint && <span className="block text-xs text-muted">{hint}</span>}</span>
    </label>
  );
}

export const KIND: Record<string, { label: string; cls: string }> = {
  pdf: { label: "PDF", cls: "bg-red-50 text-red-600" },
  docx: { label: "DOCX", cls: "bg-blue-50 text-blue-600" },
  xlsx: { label: "XLSX", cls: "bg-emerald-50 text-emerald-700" },
  url: { label: "URL", cls: "bg-violet-50 text-violet-600" },
  txt: { label: "TXT", cls: "bg-slate-100 text-slate-600" },
};

export function KindBadge({ kind }: { kind: string }) {
  const k = KIND[kind] ?? KIND.txt;
  return <span className={`grid h-9 w-11 flex-none place-items-center rounded-lg text-[11px] font-extrabold ${k.cls}`}>{k.label}</span>;
}
