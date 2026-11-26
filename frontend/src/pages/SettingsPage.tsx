// Zentrale Einstellungsseite: alles, was man selten braucht, an einem Ort.
// Links die Bereiche, rechts der Inhalt. Welche Bereiche erscheinen, hängt von den Rechten ab;
// geprüft wird jede Aktion ohnehin im Backend.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { Navigate, NavLink, useParams } from 'react-router-dom';
import { api } from '../api/client';
import {
  ACCESS_LABELS,
  ROLE_LABELS,
  type AccessLevel,
  type AccessRule,
  type AppSettings,
  type KnownSubjects,
} from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox, formatDateTime } from '../components/ui';
import { useAppSettings, useSites } from '../hooks/useMasterData';
import AuditPage from './AuditPage';
import DataPage from './DataPage';
import { LABEL_FORMATS } from './LabelsPage';
import MasterDataPage from './MasterDataPage';
import SessionsPage from './SessionsPage';
import { AuthConfigPanel, SystemPanel } from './SystemPanels';

export interface SettingsSection {
  id: string;
  label: string;
  hint: string;
}

/** Bereiche der Einstellungen, die der angemeldete Benutzer sehen darf. */
export function useSettingsSections(): SettingsSection[] {
  const { user, canEdit, isAdmin } = useAuth();
  const siteAdmin = Object.values(user?.access.sites ?? {}).includes('admin') || user?.access.default_level === 'admin';
  return [
    { id: 'zugang', label: 'Mein Zugang', hint: 'Konto, Rolle und Rechte je Standort' },
    ...(canEdit || siteAdmin || isAdmin
      ? [{ id: 'stammdaten', label: 'Stammdaten', hint: 'Standorte, Lagerorte, Kategorien, Hersteller' }]
      : []),
    ...(isAdmin
      ? [
          { id: 'berechtigungen', label: 'Berechtigungen', hint: 'Zugriff je Standort vergeben' },
          { id: 'anmeldung', label: 'Anmeldung', hint: 'Active Directory, Microsoft Entra ID' },
        ]
      : []),
    { id: 'etiketten', label: 'Etiketten und P-touch', hint: 'QR-Adresse, Format, Bandbreite' },
    { id: 'daten', label: 'Import und Export', hint: 'CSV-Dateien für Excel' },
    ...(isAdmin
      ? [
          { id: 'sitzungen', label: 'Sitzungen', hint: 'Wer ist angemeldet' },
          { id: 'audit', label: 'Audit-Log', hint: 'Wer hat was geändert' },
          { id: 'system', label: 'System', hint: 'Status, Sitzungsdauer, Anmeldehinweis' },
        ]
      : []),
  ];
}

// --- Mein Zugang -----------------------------------------------------------------

function AccountPanel() {
  const { user, levelAt, logout } = useAuth();
  const sites = useSites();
  if (!user) {
    return null;
  }
  return (
    <>
      <h1>Mein Zugang</h1>
      <section className="card">
        <dl className="facts">
          <dt>Name</dt>
          <dd>{user.display_name}</dd>
          <dt>Anmeldename</dt>
          <dd>{user.username}</dd>
          <dt>Rolle</dt>
          <dd>{user.access.global_admin ? 'Administrator (alle Standorte)' : ROLE_LABELS[user.role]}</dd>
        </dl>
        <button type="button" className="btn" onClick={logout}>
          Abmelden
        </button>
      </section>
      <section className="card">
        <h2>Rechte je Standort</h2>
        <table>
          <thead>
            <tr>
              <th>Standort</th>
              <th>Stufe</th>
            </tr>
          </thead>
          <tbody>
            {sites.data?.map((s) => (
              <tr key={s.id}>
                <td>
                  {s.code} – {s.name}
                </td>
                <td>
                  <span className={`badge level-${levelAt(s.id)}`}>{ACCESS_LABELS[levelAt(s.id)]}</span>
                </td>
              </tr>
            ))}
            {sites.data?.length === 0 && (
              <tr>
                <td colSpan={2} className="muted">
                  Für dieses Konto ist kein Standort freigegeben. Bitte an die Administration wenden.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="muted" style={{ marginBottom: 0 }}>
          lesend: Bestände und Historie sehen · ändernd: zusätzlich buchen und Artikel pflegen · administrativ:
          zusätzlich Lagerorte des Standorts verwalten
        </p>
      </section>
    </>
  );
}

// --- Berechtigungen ----------------------------------------------------------------

function AccessPanel() {
  const queryClient = useQueryClient();
  const sites = useSites(true);
  const rules = useQuery({ queryKey: ['access-rules'], queryFn: () => api<AccessRule[]>('/access/rules') });
  const subjects = useQuery({ queryKey: ['access-subjects'], queryFn: () => api<KnownSubjects>('/access/subjects') });

  const [subjectType, setSubjectType] = useState<'user' | 'group'>('user');
  const [subject, setSubject] = useState('');
  const [siteId, setSiteId] = useState('');
  const [level, setLevel] = useState<AccessLevel>('write');

  const known = subjectType === 'user' ? (subjects.data?.users ?? []) : (subjects.data?.groups ?? []);
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ['access-rules'] });

  const create = useMutation({
    mutationFn: () =>
      api<AccessRule>('/access/rules', {
        method: 'POST',
        body: {
          subject_type: subjectType,
          subject: subject.trim(),
          label: known.find((k) => k.subject === subject.trim().toLowerCase())?.label ?? null,
          site_id: siteId ? Number(siteId) : null,
          level,
        },
      }),
    onSuccess: () => {
      setSubject('');
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => api<void>(`/access/rules/${id}`, { method: 'DELETE' }),
    onSuccess: refresh,
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  return (
    <>
      <h1>Berechtigungen</h1>
      <section className="card">
        <h2>So wirken die Regeln</h2>
        <ul className="hints">
          <li>
            Anmeldung und Grundrolle kommen aus dem Verzeichnis. <strong>Ohne Regel</strong> gilt die Grundrolle für
            alle Standorte: Lagerverwalter ändernd, Leser lesend.
          </li>
          <li>
            <strong>Sobald für jemanden Regeln bestehen</strong> – direkt oder über eine seiner Gruppen –, gelten nur
            noch diese: Standorte ohne Regel sieht er nicht.
          </li>
          <li>
            Eine Regel für genau einen Standort geht „alle Standorte“ vor, eine Regel für den Benutzer selbst geht einer
            Gruppenregel vor.
          </li>
          <li>Administratoren (Grundrolle) haben immer überall Zugriff. Änderungen gelten sofort.</li>
        </ul>
      </section>

      <section className="card">
        <h2>Neue Regel</h2>
        <form className="form-grid" onSubmit={onSubmit}>
          <label>
            Für
            <select
              value={subjectType}
              onChange={(e) => {
                setSubjectType(e.target.value as 'user' | 'group');
                setSubject('');
              }}
            >
              <option value="user">Benutzer</option>
              <option value="group">Gruppe</option>
            </select>
          </label>
          <label>
            {subjectType === 'user' ? 'Anmeldename' : 'Gruppe (DN, App-Rolle oder Gruppen-ID)'}
            <input
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              list="known-subjects"
              placeholder={subjectType === 'user' ? 'z. B. mmuster' : 'z. B. CN=RZ1-Team,OU=Groups,DC=…'}
              autoCapitalize="off"
              spellCheck={false}
              required
            />
            <datalist id="known-subjects">
              {known.map((k) => (
                <option key={k.subject} value={k.subject}>
                  {k.label}
                </option>
              ))}
            </datalist>
          </label>
          <label>
            Standort
            <select value={siteId} onChange={(e) => setSiteId(e.target.value)}>
              <option value="">Alle Standorte</option>
              {sites.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} – {s.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Stufe
            <select value={level} onChange={(e) => setLevel(e.target.value as AccessLevel)}>
              {(['read', 'write', 'admin', 'none'] as AccessLevel[]).map((l) => (
                <option key={l} value={l}>
                  {ACCESS_LABELS[l]}
                </option>
              ))}
            </select>
          </label>
          <div className="span-2">
            <button type="submit" className="btn btn-primary" disabled={create.isPending}>
              Regel hinzufügen
            </button>
          </div>
        </form>
        <p className="muted" style={{ marginBottom: 0 }}>
          Zur Auswahl stehen Benutzer und Gruppen, die sich schon einmal angemeldet haben; andere lassen sich eintippen.
        </p>
        <ErrorBox error={create.error ?? remove.error} />
      </section>

      <section className="card">
        <h2>Bestehende Regeln</h2>
        <ErrorBox error={rules.error} />
        <table>
          <thead>
            <tr>
              <th>Für</th>
              <th>Standort</th>
              <th>Stufe</th>
              <th>Angelegt</th>
              <th aria-label="Aktion" />
            </tr>
          </thead>
          <tbody>
            {rules.data?.map((r) => (
              <tr key={r.id}>
                <td>
                  <strong>{r.label ?? r.subject}</strong>
                  <br />
                  <span className="muted">
                    {r.subject_type === 'user' ? 'Benutzer' : 'Gruppe'} · {r.subject}
                  </span>
                </td>
                <td>{r.site_code ?? 'Alle Standorte'}</td>
                <td>
                  <span className={`badge level-${r.level}`}>{ACCESS_LABELS[r.level]}</span>
                </td>
                <td>
                  {formatDateTime(r.created_at)}
                  <br />
                  <span className="muted">{r.created_by}</span>
                </td>
                <td className="num">
                  <button type="button" className="btn btn-danger" onClick={() => remove.mutate(r.id)}>
                    Entfernen
                  </button>
                </td>
              </tr>
            ))}
            {rules.data?.length === 0 && (
              <tr>
                <td colSpan={5} className="muted">
                  Keine Regeln – es gilt für alle die Grundrolle aus dem Verzeichnis.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </>
  );
}

// --- Etiketten und P-touch ---------------------------------------------------------

function LabelSettingsPanel() {
  const { isAdmin } = useAuth();
  const queryClient = useQueryClient();
  const settings = useAppSettings();
  const [form, setForm] = useState<AppSettings | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (settings.data && form === null) {
      setForm(settings.data);
    }
  }, [settings.data, form]);

  const save = useMutation({
    mutationFn: (values: AppSettings) => api<AppSettings>('/settings', { method: 'PUT', body: values }),
    onSuccess: (result) => {
      queryClient.setQueryData(['settings'], result);
      setForm(result);
      setSaved(true);
    },
  });

  if (!form) {
    return <ErrorBox error={settings.error} />;
  }
  const set = <K extends keyof AppSettings>(key: K, value: AppSettings[K]) => {
    setSaved(false);
    setForm({ ...form, [key]: value });
  };

  return (
    <>
      <h1>Etiketten und P-touch</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ ...form, label_base_url: form.label_base_url.trim(), ptouch_printer: form.ptouch_printer.trim() });
        }}
      >
        <section className="card">
          <h2>QR-Code</h2>
          <label>
            Adresse im QR-Code
            <input
              value={form.label_base_url}
              onChange={(e) => set('label_base_url', e.target.value)}
              placeholder={window.location.origin}
              disabled={!isAdmin}
            />
          </label>
          <p className="muted">
            Die Adresse, unter der die Handys Lagerfuchs erreichen. Sie steht in jedem Etikett, gefolgt von der
            Artikelnummer. Leer = die Adresse, unter der Lagerfuchs gerade aufgerufen wird.
          </p>
          <label>
            Standardformat beim Drucken aus dem Browser
            <select value={form.label_format} onChange={(e) => set('label_format', e.target.value)} disabled={!isAdmin}>
              {LABEL_FORMATS.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          </label>
        </section>

        <section className="card">
          <h2>Brother P-touch</h2>
          <div className="form-grid">
            <label>
              Bandbreite
              <select
                value={form.ptouch_tape_mm}
                onChange={(e) => set('ptouch_tape_mm', Number(e.target.value) as AppSettings['ptouch_tape_mm'])}
                disabled={!isAdmin}
              >
                {[12, 18, 24, 36].map((mm) => (
                  <option key={mm} value={mm}>
                    {mm} mm
                  </option>
                ))}
              </select>
            </label>
            <label>
              Druckername in Windows (optional)
              <input
                value={form.ptouch_printer}
                onChange={(e) => set('ptouch_printer', e.target.value)}
                placeholder="z. B. Brother PT-P900W"
                disabled={!isAdmin}
              />
            </label>
          </div>
          <p className="muted" style={{ marginBottom: 0 }}>
            Auf der Seite „Etiketten“ lassen sich Dateien für P-touch Editor herunterladen: je Artikel ein fertiges
            Etikett (.lbx) mit QR-Code, Artikelnummer und Bezeichnung, oder eine Datenliste (.csv) für die
            Datenbankfunktion des Editors.
          </p>
        </section>

        <ErrorBox error={save.error} />
        {saved && <div className="alert alert-success">Gespeichert.</div>}
        {isAdmin ? (
          <button type="submit" className="btn btn-primary" disabled={save.isPending}>
            Speichern
          </button>
        ) : (
          <p className="muted">Diese Einstellungen ändert die Administration.</p>
        )}
      </form>
    </>
  );
}

// --- Seite --------------------------------------------------------------------------

export default function SettingsPage() {
  const { section } = useParams();
  const sections = useSettingsSections();
  const current = sections.find((s) => s.id === section);

  if (!current) {
    return <Navigate to={`/einstellungen/${sections[0].id}`} replace />;
  }

  return (
    <div className="settings">
      <nav className="settings-nav no-print" aria-label="Einstellungen">
        <div className="settings-title">Einstellungen</div>
        {sections.map((s) => (
          <NavLink key={s.id} to={`/einstellungen/${s.id}`}>
            <strong>{s.label}</strong>
            <span>{s.hint}</span>
          </NavLink>
        ))}
      </nav>
      <div className="settings-body">
        {current.id === 'zugang' && <AccountPanel />}
        {current.id === 'stammdaten' && <MasterDataPage />}
        {current.id === 'berechtigungen' && <AccessPanel />}
        {current.id === 'etiketten' && <LabelSettingsPanel />}
        {current.id === 'daten' && <DataPage />}
        {current.id === 'sitzungen' && <SessionsPage />}
        {current.id === 'audit' && <AuditPage />}
        {current.id === 'anmeldung' && <AuthConfigPanel />}
        {current.id === 'system' && <SystemPanel />}
      </div>
    </div>
  );
}
