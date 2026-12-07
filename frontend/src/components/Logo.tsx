export function LogoMark({ className = "size-9" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <defs>
        <linearGradient id="adg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#22d3ee" /><stop offset=".5" stopColor="#3b82f6" /><stop offset="1" stopColor="#a855f7" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#adg)" />
      <path d="M17 18h30a5 5 0 0 1 5 5v15a5 5 0 0 1-5 5H30l-9 7v-7h-4a5 5 0 0 1-5-5V23a5 5 0 0 1 5-5z" fill="#fff" />
      <rect x="20" y="25" width="18" height="3.4" rx="1.7" fill="#3b82f6" />
      <rect x="20" y="32" width="24" height="3.4" rx="1.7" fill="#a5b4fc" />
    </svg>
  );
}

export function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <LogoMark />
      <span className={`text-[19px] font-extrabold tracking-tight ${dark ? "text-white" : "text-slate-900"}`}>Ask<span className="brand-text">Docs</span></span>
    </span>
  );
}
