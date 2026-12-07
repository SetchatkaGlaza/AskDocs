import { Navigate, Route, Routes } from "react-router";
import { auth } from "../lib/api";
import Dashboard from "./Dashboard";
import Dialogs from "./Dialogs";
import Knowledge from "./Knowledge";
import Layout from "./Layout";
import Leads from "./Leads";
import Login from "./Login";
import Sandbox from "./Sandbox";
import SettingsPage from "./SettingsPage";
import Usage from "./Usage";
import WidgetPage from "./WidgetPage";
import { BotProvider } from "./bot";
import { ToastProvider } from "./ui";

function Private({ children }: { children: React.ReactNode }) {
  return auth.get() ? <>{children}</> : <Navigate to="/admin/login" replace />;
}

export default function AdminApp() {
  return (
    <ToastProvider>
      <Routes>
        <Route path="login" element={<Login />} />
        <Route element={<Private><BotProvider><Layout /></BotProvider></Private>}>
          <Route index element={<Dashboard />} />
          <Route path="knowledge" element={<Knowledge />} />
          <Route path="sandbox" element={<Sandbox />} />
          <Route path="dialogs" element={<Dialogs />} />
          <Route path="dialogs/:id" element={<Dialogs />} />
          <Route path="leads" element={<Leads />} />
          <Route path="usage" element={<Usage />} />
          <Route path="widget" element={<WidgetPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Routes>
    </ToastProvider>
  );
}
