import { BookOpen, Bot, Code2, ExternalLink, FlaskConical, Inbox, LayoutDashboard, LogOut, Menu, MessagesSquare, Settings, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { Logo } from "../components/Logo";
import { api, auth } from "../lib/api";
import { useBot } from "./bot";

const NAV = [
  { to: "/admin", icon: LayoutDashboard, label: "Сводка", end: true },
  { to: "/admin/knowledge", icon: BookOpen, label: "База знаний" },
  { to: "/admin/sandbox", icon: FlaskConical, label: "Песочница поиска" },
  { to: "/admin/dialogs", icon: MessagesSquare, label: "Диалоги" },
  { to: "/admin/leads", icon: Inbox, label: "Заявки" },
  { to: "/admin/usage", icon: Wallet, label: "Расход токенов" },
  { to: "/admin/widget", icon: Code2, label: "Виджет" },
  { to: "/admin/settings", icon: Settings, label: "Настройки ИИ" },
];

export default function Layout() {
  const nav = useNavigate();
  const loc = useLocation();
  const { bot, setBot, system } = useBot();
  const [open, setOpen] = useState(false);
  const [badges, setBadges] = useState<{ leads: number; unanswered: number }>({ leads: 0, unanswered: 0 });
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => {
    Promise.all([
      api(`/api/admin/leads?size=1&status=new&bot=${bot}`),
      api(`/api/admin/conversations?size=1&filter=unanswered&bot=${bot}`),
    ]).then(([l, c]) => setBadges({ leads: l.total, unanswered: c.counts.unanswered })).catch(() => {});
  }, [loc.pathname, bot]);
  const logout = () => { auth.clear(); nav("/admin/login"); };
  const demo = system?.mode === "demo";
  return (
    <div className="min-h-screen bg-canvas lg:pl-[256px]">
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-[256px] flex-col bg-[#0b1020] p-4 text-slate-300 transition-transform lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="px-2 py-2"><Logo dark /></div>
        {system && system.bots.length > 1 ? (
          <select value={bot} onChange={(e) => setBot(e.target.value)} className="mt-5 w-full rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-sm font-bold text-white outline-none">
            {system.bots.map((b) => <option key={b.id} value={b.id} className="text-ink">{b.name}</option>)}
          </select>
        ) : (
          <div className="mt-5 flex items-center gap-2.5 rounded-xl bg-white/5 px-3 py-2.5 ring-1 ring-white/10">
            <Bot className="size-4 text-cyan-300" /><span className="truncate text-sm font-bold text-white">{system?.bots[0]?.name}</span>
          </div>
        )}
        <nav className="mt-4 flex-1 space-y-1 overflow-y-auto">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2.5 text-[14.5px] font-semibold transition ${isActive ? "bg-white/10 text-white" : "hover:bg-white/5 hover:text-white"}`}>
              <n.icon className="size-[18px]" strokeWidth={1.9} />
              <span className="flex-1">{n.label}</span>
              {n.to === "/admin/leads" && badges.leads > 0 && <span className="brand-grad rounded-full px-2 py-0.5 text-[11px] font-extrabold text-white">{badges.leads}</span>}
              {n.to === "/admin/dialogs" && badges.unanswered > 0 && <span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-[11px] font-extrabold text-amber-300" title="Диалоги с вопросами без ответа">{badges.unanswered}</span>}
            </NavLink>
          ))}
        </nav>
        <div className={`mb-3 rounded-xl p-3 text-xs leading-relaxed ring-1 ${demo ? "bg-amber-400/10 text-amber-200 ring-amber-400/20" : "bg-emerald-400/10 text-emerald-200 ring-emerald-400/20"}`}>
          <b className="block text-[13px]">{demo ? "Демо-режим без ключа" : "Подключено к Polza AI"}</b>
          {demo ? "Поиск и ответы работают локально. Для ответов нейросетью добавьте ключ в настройках." : system?.chat_model}
        </div>
        <div className="space-y-1 border-t border-white/10 pt-3">
          <a href="/demo/" target="_blank" className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold hover:bg-white/5 hover:text-white"><ExternalLink className="size-4" /> Демо-сайт с виджетом</a>
          <button onClick={logout} className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold hover:bg-white/5 hover:text-white"><LogOut className="size-4" /> Выйти</button>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
        <button onClick={() => setOpen(true)} className="grid size-10 place-items-center rounded-xl border border-line"><Menu className="size-5" /></button>
        <Logo />
      </div>
      <main className="page-in mx-auto max-w-[1320px] p-4 sm:p-7" key={loc.pathname.split("/").slice(0, 3).join("/")}>
        <Outlet />
      </main>
    </div>
  );
}
