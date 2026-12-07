import { lazy, Suspense, useEffect } from "react";
import { Route, Routes } from "react-router";

const AdminApp = lazy(() => import("./admin/AdminApp"));

function ToDemo() {
  useEffect(() => { location.replace("/demo/"); }, []);
  return null;
}

export default function App() {
  return (
    <Routes>
      <Route path="/admin/*" element={<Suspense fallback={<div className="p-10 text-slate-400">Загрузка…</div>}><AdminApp /></Suspense>} />
      <Route path="*" element={<ToDemo />} />
    </Routes>
  );
}
