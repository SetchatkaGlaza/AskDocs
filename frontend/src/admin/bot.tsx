import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../lib/api";

export type System = {
  mode: "demo" | "polza"; key_source: string; chat_model: string; embed_model: string;
  index_models: Record<string, number>; needs_reindex: boolean; budget: number; used_today: number; over_budget: boolean;
  bots: { id: string; name: string }[]; public_url: string;
  limits: { history: number; rate: number; window: number; chunk_tokens: number; chunk_overlap: number; top_k: number };
};

type Ctx = { bot: string; setBot: (id: string) => void; system: System | null; refresh: () => void };
const BotCtx = createContext<Ctx>({ bot: "", setBot: () => {}, system: null, refresh: () => {} });
export const useBot = () => useContext(BotCtx);

export function BotProvider({ children }: { children: ReactNode }) {
  const [system, setSystem] = useState<System | null>(null);
  const [bot, setBotState] = useState(localStorage.getItem("askdocs_bot") || "");
  const refresh = useCallback(() => {
    api<System>("/api/admin/system").then((s) => {
      setSystem(s);
      setBotState((b) => (b && s.bots.some((x) => x.id === b) ? b : s.bots[0]?.id || ""));
    }).catch(() => {});
  }, []);
  useEffect(refresh, [refresh]);
  const setBot = (id: string) => { localStorage.setItem("askdocs_bot", id); setBotState(id); };
  if (!system || !bot) return <div className="grid min-h-screen place-items-center text-slate-400">Загрузка…</div>;
  return <BotCtx.Provider value={{ bot, setBot, system, refresh }}>{children}</BotCtx.Provider>;
}
