import { Navigate, Route, Routes, useParams } from 'react-router-dom';
import { useAuth } from './auth/AuthContext';
import Layout, { MorePage } from './components/Layout';
import ArticlesPage from './pages/ArticlesPage';
import DashboardPage from './pages/DashboardPage';
import LabelsPage from './pages/LabelsPage';
import LoginPage from './pages/LoginPage';
import MovementsPage from './pages/MovementsPage';
import QuickBookPage from './pages/QuickBookPage';
import SettingsPage from './pages/SettingsPage';

/** Ziel der QR-Etiketten: /s/<Artikelnummer> öffnet den Artikel in der Schnellbuchung. */
function ScanTarget() {
  const { code = '' } = useParams();
  return <Navigate to={`/entnahme?code=${encodeURIComponent(code)}`} replace />;
}

export default function App() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="login-wrap">
        <img className="login-logo" src="/logo.svg" alt="Lagerfuchs wird geladen" />
      </div>
    );
  }
  if (!user) {
    // Die Adresse bleibt erhalten: Nach der Anmeldung erscheint direkt die gewünschte Seite
    // (z. B. der Artikel eines gescannten Etiketts).
    return <LoginPage />;
  }

  // Die Oberfläche blendet Bereiche nur aus – die eigentliche
  // Berechtigungsprüfung erfolgt immer im Backend.
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<DashboardPage />} />
        <Route path="entnahme" element={<QuickBookPage />} />
        <Route path="s/:code" element={<ScanTarget />} />
        <Route path="artikel" element={<ArticlesPage />} />
        <Route path="bewegungen" element={<MovementsPage />} />
        <Route path="etiketten" element={<LabelsPage />} />
        <Route path="mehr" element={<MorePage />} />
        <Route path="einstellungen" element={<SettingsPage />} />
        <Route path="einstellungen/:section" element={<SettingsPage />} />
        {/* frühere Adressen */}
        <Route path="stammdaten" element={<Navigate to="/einstellungen/stammdaten" replace />} />
        <Route path="daten" element={<Navigate to="/einstellungen/daten" replace />} />
        <Route path="sitzungen" element={<Navigate to="/einstellungen/sitzungen" replace />} />
        <Route path="audit" element={<Navigate to="/einstellungen/audit" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
