import type { ReactNode } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import { ROLE_LABELS } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { useSettingsSections } from '../pages/SettingsPage';

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

function GearIcon() {
  return (
    <Icon>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.400 15a1.650 1.650 0 0 0 .330 1.820l.060.060a2 2 0 1 1-2.830 2.830l-.060-.060a1.650 1.650 0 0 0-1.820-.330 1.650 1.650 0 0 0-1 1.510V21a2 2 0 1 1-4 0v-.090a1.650 1.650 0 0 0-1.080-1.510 1.650 1.650 0 0 0-1.820.330l-.060.060a2 2 0 1 1-2.830-2.830l.060-.060a1.650 1.650 0 0 0 .330-1.820 1.650 1.650 0 0 0-1.510-1H3a2 2 0 1 1 0-4h.090a1.650 1.650 0 0 0 1.510-1.080 1.650 1.650 0 0 0-.330-1.820l-.060-.060a2 2 0 1 1 2.830-2.830l.060.060a1.650 1.650 0 0 0 1.820.330h.080a1.650 1.650 0 0 0 1-1.510V3a2 2 0 1 1 4 0v.090a1.650 1.650 0 0 0 1 1.510 1.650 1.650 0 0 0 1.820-.330l.060-.060a2 2 0 1 1 2.830 2.830l-.060.060a1.650 1.650 0 0 0-.330 1.820v.080a1.650 1.650 0 0 0 1.510 1H21a2 2 0 1 1 0 4h-.090a1.650 1.650 0 0 0-1.510 1Z" />
    </Icon>
  );
}

export function Brand() {
  return (
    <>
      <img src="/logo.svg" alt="" />
      <span>
        Lager<strong>fuchs</strong>
      </span>
    </>
  );
}

/** Die Hauptbereiche – alles Weitere liegt gebündelt unter „Einstellungen“. */
const MAIN_NAV = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/entnahme', label: 'Buchen' },
  { to: '/artikel', label: 'Artikel' },
  { to: '/bewegungen', label: 'Lagerbewegungen' },
  { to: '/etiketten', label: 'Etiketten' },
];

export default function Layout() {
  const { user, logout } = useAuth();
  if (!user) {
    return null;
  }

  return (
    <div className="app">
      <header className="topbar no-print">
        <NavLink to="/" className="brand" aria-label="Lagerfuchs – Startseite">
          <Brand />
        </NavLink>
        <nav className="mainnav" aria-label="Hauptnavigation">
          {MAIN_NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="usermenu">
          <div className="who">
            <strong>{user.display_name}</strong>
            <span>{ROLE_LABELS[user.role]}</span>
          </div>
          <NavLink to="/einstellungen" className="icon-button" aria-label="Einstellungen" title="Einstellungen">
            <GearIcon />
          </NavLink>
          <button type="button" className="btn" onClick={logout}>
            Abmelden
          </button>
        </div>
      </header>

      <main className="content">
        <Outlet />
      </main>

      {/* Tableiste für Handy und Tablet – die Schnellbuchung steht an erster Stelle */}
      <nav className="tabbar no-print" aria-label="Navigation">
        <NavLink to="/entnahme">
          <Icon>
            <path d="M12 3 20 7.5v9L12 21l-8-4.500v-9Z" />
            <path d="M12 12v9M4 7.500l8 4.500 8-4.500" />
          </Icon>
          Buchen
        </NavLink>
        <NavLink to="/artikel">
          <Icon>
            <path d="M4 6h16M4 12h16M4 18h16" />
          </Icon>
          Artikel
        </NavLink>
        <NavLink to="/bewegungen">
          <Icon>
            <path d="M7 4v16m0 0-3-3m3 3 3-3M17 20V4m0 0-3 3m3-3 3 3" />
          </Icon>
          Bewegungen
        </NavLink>
        <NavLink to="/mehr">
          <Icon>
            <circle cx="5" cy="12" r="1.500" />
            <circle cx="12" cy="12" r="1.500" />
            <circle cx="19" cy="12" r="1.500" />
          </Icon>
          Mehr
        </NavLink>
      </nav>
    </div>
  );
}

/** Auf dem Handy: alles, was nicht in die Tableiste passt. */
export function MorePage() {
  const { user, logout } = useAuth();
  const sections = useSettingsSections();
  const links = [
    { to: '/', label: 'Dashboard', hint: 'Kennzahlen und Mindestbestände' },
    { to: '/etiketten', label: 'Etiketten', hint: 'QR-Etiketten drucken, P-touch' },
    ...sections.map((s) => ({ to: `/einstellungen/${s.id}`, label: s.label, hint: s.hint })),
  ];
  return (
    <div className="withdraw">
      <h1>Mehr</h1>
      <ul className="result-list">
        {links.map((item) => (
          <li key={item.to}>
            <Link className="result-item" to={item.to}>
              <span className="result-main">
                <strong>{item.label}</strong>
                <span>{item.hint}</span>
              </span>
              <span className="muted" aria-hidden="true">
                ›
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {user && (
        <p className="muted center-text" style={{ marginTop: '1.5rem' }}>
          Angemeldet als {user.display_name} ({ROLE_LABELS[user.role]})
        </p>
      )}
      <button type="button" className="btn btn-lg" onClick={logout}>
        Abmelden
      </button>
    </div>
  );
}
