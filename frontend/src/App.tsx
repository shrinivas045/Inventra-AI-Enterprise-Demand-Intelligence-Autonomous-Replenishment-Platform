import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { AiAgentsPage } from "./pages/AiAgentsPage";
import { DemandTrendPage } from "./pages/DemandTrendPage";
import { LandingPage } from "./pages/LandingPage";
import { OutlookPage } from "./pages/OutlookPage";
import { SuppliersPage } from "./pages/SuppliersPage";
import { TodayPage } from "./pages/TodayPage";
import { WhyPage } from "./pages/WhyPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route element={<AppShell />}>
          <Route path="/today" element={<TodayPage />} />
          <Route path="/outlook" element={<OutlookPage />} />
          <Route path="/why" element={<WhyPage />} />
          <Route path="/demand-trend" element={<DemandTrendPage />} />
          <Route path="/suppliers" element={<SuppliersPage />} />
          <Route path="/ai-agents" element={<AiAgentsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
