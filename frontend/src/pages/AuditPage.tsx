// Audit-Log: wer hat wann was geändert – mit Filtern, Suche und lesbarer Darstellung.
import { useQuery } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { api } from '../api/client';
import { ACCESS_LABELS, type AccessLevel, type AuditEntry, type Page } from '../api/types';
import { ErrorBox, Pager } from '../components/ui';

const PAGE_SIZE = 50;

interface Facets {
  usernames: string[];
  entity_types: string[];
  actions: string[];
}

const ENTITY_LABELS: Record<string, string> = {
  article: 'Artikel',
  site: 'Standort',
  storage_location: 'Lagerort',
  category: 'Kategorie',
  manufacturer: 'Hersteller',
  access_rule: 'Berechtigung',
  session: 'Sitzung',
  settings: 'Etiketten-Einstellungen',
  system_config: 'Systemkonfiguration',
  local_admin: 'Lokaler Administrator',
};

const ACTION_LABELS: Record<string, string> = {
  create: 'angelegt',
  update: 'geändert',
  delete: 'gelöscht',
  activate: 'reaktiviert',
  deactivate: 'deaktiviert',
  movement_in: 'Wareneingang',
  movement_out: 'Warenausgang',
  movement_transfer: 'Umlagerung',
  import: 'Import',
  revoke: 'widerrufen',
  reset: 'zurückgesetzt',
  login: 'Anmeldung',
};

/** Farbe der Aktion: grün = neu/Zugang, rot = entfernt/Abgang, blau = Änderung. */
function actionTone(action: string): string {
  if (['create', 'activate', 'movement_in', 'import'].includes(action)) {
    return 'badge-in';
  }
  if (['delete', 'deactivate', 'movement_out', 'revoke'].includes(action)) {
    return 'badge-out';
  }
  return 'badge-transfer';
}

const FIELD_LABELS: Record<string, string> = {
  article_number: 'Artikelnummer',
  name: 'Bezeichnung',
  code: 'Kürzel',
  address: 'Adresse',
  category_id: 'Kategorie',
  manufacturer_id: 'Hersteller',
  site_id: 'Standort',
  description: 'Beschreibung',
  serial_number: 'Seriennummer',
  cable_length_m: 'Kabellänge (m)',
  unit: 'Einheit',
  min_stock: 'Mindestbestand',
  notes: 'Bemerkungen',
  attributes: 'Zusatzmerkmale',
  is_active: 'Aktiv',
  quantity: 'Menge',
  source: 'Von',
  target: 'Nach',
  reference: 'Referenz',
  movement_id: 'Buchung',
  subject: 'Für',
  subject_type: 'Art',
  level: 'Stufe',
  username: 'Benutzer',
  rows: 'Zeilen',
  created: 'neu angelegt',
  updated: 'geändert',
  stock_booked: 'Erstbestände gebucht',
  new_categories: 'neue Kategorien',
  new_manufacturers: 'neue Hersteller',
  label_base_url: 'Adresse im QR-Code',
  label_format: 'Etikettenformat',
  ptouch_tape_mm: 'P-touch-Band (mm)',
  ptouch_printer: 'P-touch-Drucker',
  auth_mode: 'Anmeldeverfahren',
  login_notice: 'Anmeldehinweis',
  session_idle_minutes: 'Inaktivität (Minuten)',
  session_max_hours: 'Höchstdauer (Stunden)',
  session_recheck_minutes: 'Rollenprüfung (Minuten)',
  cookie_samesite: 'Cookie-Einstellung',
  fields: 'Felder',
  forced: 'trotz fehlgeschlagenem Test',
  via: 'über',
};

function fieldLabel(key: string): string {
  return FIELD_LABELS[key] ?? key.replace(/^ldap_/, 'LDAP: ').replace(/^entra_/, 'Entra: ').replace(/_/g, ' ');
}

function show(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '–';
  }
  if (typeof value === 'boolean') {
    return value ? 'ja' : 'nein';
  }
  if (typeof value === 'string' && value in ACCESS_LABELS) {
    return ACCESS_LABELS[value as AccessLevel];
  }
  if (Array.isArray(value)) {
    return value.length === 0 ? '–' : value.join(', ');
  }
  if (typeof value === 'object') {
    return JSON.stringify(value);
  }
  return String(value);
}

function isChange(value: unknown): value is { old: unknown; new: unknown } {
  return typeof value === 'object' && value !== null && 'old' in value && 'new' in value;
}

/** Aus den gespeicherten Details eine lesbare Liste machen. */
function Details({ entry }: { entry: AuditEntry }) {
  const c = entry.changes;

  // Lagerbewegung: ein Satz statt einzelner Felder
  if (entry.action.startsWith('movement_')) {
    const route = [c.source ? `von ${show(c.source)}` : '', c.target ? `nach ${show(c.target)}` : ''].filter(Boolean).join(' ');
    return (
      <span>
        <strong>{show(c.quantity)}</strong> {route}
        {c.reference ? <span className="muted"> · {show(c.reference)}</span> : null}
      </span>
    );
  }

  // Anlegen/Löschen: die Werte stehen gebündelt unter "new" bzw. "deleted"
  const nested = (c.new ?? c.deleted) as Record<string, unknown> | undefined;
  const source: Record<string, unknown> = nested && typeof nested === 'object' ? nested : c;
  const rows: ReactNode[] = [];
  for (const [key, value] of Object.entries(source)) {
    if (isChange(value)) {
      rows.push(
        <li key={key}>
          <span className="muted">{fieldLabel(key)}:</span> <s>{show(value.old)}</s> → <strong>{show(value.new)}</strong>
        </li>,
      );
    } else if (value !== null && value !== '' && !(typeof value === 'object' && Object.keys(value as object).length === 0)) {
      rows.push(
        <li key={key}>
          <span className="muted">{fieldLabel(key)}:</span> {show(value)}
        </li>,
      );
    }
  }
  if (rows.length === 0) {
    return <span className="muted">–</span>;
  }
  return <ul className="audit-details">{rows}</ul>;
}

function dateTime(iso: string): { day: string; time: string } {
  const d = new Date(iso);
  return {
    day: d.toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' }),
    time: d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
  };
}

function isoDate(daysAgo: number): string {
  const d = new Date();
  d.setDate(d.getDate() - daysAgo);
  // lokales Datum, nicht UTC
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

export default function AuditPage() {
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [username, setUsername] = useState('');
  const [entityType, setEntityType] = useState('');
  const [action, setAction] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(1);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQ(search.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const facets = useQuery({ queryKey: ['audit-facets'], queryFn: () => api<Facets>('/audit/facets'), staleTime: 60_000 });
  const params = { q, username, entity_type: entityType, action, date_from: from, date_to: to, page, page_size: PAGE_SIZE };
  const audit = useQuery({
    queryKey: ['audit', params],
    queryFn: () => api<Page<AuditEntry>>('/audit', { params }),
    placeholderData: (previous) => previous,
  });

  const change = (setter: (value: string) => void) => (e: { target: { value: string } }) => {
    setter(e.target.value);
    setPage(1);
  };
  const range = (days: number | null) => {
    setFrom(days === null ? '' : isoDate(days));
    setTo('');
    setPage(1);
  };
  const filtered = Boolean(q || username || entityType || action || from || to);
  const reset = () => {
    setSearch('');
    setQ('');
    setUsername('');
    setEntityType('');
    setAction('');
    setFrom('');
    setTo('');
    setPage(1);
  };

  // Aktionen für die Auswahlliste: Lagerbewegungen zusammengefasst, danach die einzelnen
  const actions = facets.data?.actions ?? [];
  const hasMovements = actions.some((a) => a.startsWith('movement_'));

  // Tageszeilen: Einträge desselben Tages unter einer Überschrift
  let lastDay = '';

  return (
    <>
      <h1>Audit-Log</h1>
      <p className="lead">Jede Änderung mit Benutzer und Zeitpunkt. Einträge lassen sich nicht ändern oder löschen.</p>

      <div className="card audit-filters">
        <input
          type="search"
          placeholder="Suchen: Artikelnummer, Wert, Benutzer …"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Suche im Audit-Log"
        />
        <div className="filters">
          <select value={username} onChange={change(setUsername)} aria-label="Benutzer">
            <option value="">Alle Benutzer</option>
            {facets.data?.usernames.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
          <select value={entityType} onChange={change(setEntityType)} aria-label="Objekt">
            <option value="">Alle Objekte</option>
            {facets.data?.entity_types.map((t) => (
              <option key={t} value={t}>
                {ENTITY_LABELS[t] ?? t}
              </option>
            ))}
          </select>
          <select value={action} onChange={change(setAction)} aria-label="Aktion">
            <option value="">Alle Aktionen</option>
            {hasMovements && <option value="movement">Alle Lagerbewegungen</option>}
            {actions.map((a) => (
              <option key={a} value={a}>
                {ACTION_LABELS[a] ?? a}
              </option>
            ))}
          </select>
          <label className="check">
            von
            <input type="date" value={from} onChange={change(setFrom)} />
          </label>
          <label className="check">
            bis
            <input type="date" value={to} onChange={change(setTo)} />
          </label>
        </div>
        <div className="chip-row">
          <button type="button" className={`chip ${from === isoDate(0) && !to ? 'selected' : ''}`} onClick={() => range(0)}>
            Heute
          </button>
          <button type="button" className={`chip ${from === isoDate(7) && !to ? 'selected' : ''}`} onClick={() => range(7)}>
            7 Tage
          </button>
          <button type="button" className={`chip ${from === isoDate(30) && !to ? 'selected' : ''}`} onClick={() => range(30)}>
            30 Tage
          </button>
          <span className="spacer" />
          <span className="muted audit-count">
            {audit.data ? `${audit.data.total} ${audit.data.total === 1 ? 'Eintrag' : 'Einträge'}` : ''}
          </span>
          {filtered && (
            <button type="button" className="btn btn-ghost" onClick={reset}>
              Filter zurücksetzen
            </button>
          )}
        </div>
      </div>

      <ErrorBox error={audit.error ?? facets.error} />

      <div className="card">
        <table className="audit-table">
          <thead>
            <tr>
              <th>Uhrzeit</th>
              <th>Benutzer</th>
              <th>Aktion</th>
              <th>Objekt</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {audit.data?.items.flatMap((entry) => {
              const { day, time } = dateTime(entry.created_at);
              const rows: ReactNode[] = [];
              if (day !== lastDay) {
                lastDay = day;
                rows.push(
                  <tr key={`day-${entry.id}`} className="audit-day">
                    <td colSpan={5}>{day}</td>
                  </tr>,
                );
              }
              rows.push(
                <tr key={entry.id}>
                  <td className="num">{time}</td>
                  <td>
                    <button type="button" className="link-button" title="Nur diesen Benutzer zeigen" onClick={() => change(setUsername)({ target: { value: entry.username } })}>
                      {entry.username}
                    </button>
                  </td>
                  <td>
                    <span className={`badge ${actionTone(entry.action)}`}>{ACTION_LABELS[entry.action] ?? entry.action}</span>
                  </td>
                  <td>
                    <span className="muted">{ENTITY_LABELS[entry.entity_type] ?? entry.entity_type}</span>
                    {(entry.entity_label || entry.entity_id) && (
                      <>
                        <br />
                        <strong>{entry.entity_label ?? `#${entry.entity_id}`}</strong>
                      </>
                    )}
                  </td>
                  <td>
                    <Details entry={entry} />
                  </td>
                </tr>,
              );
              return rows;
            })}
            {audit.data?.items.length === 0 && (
              <tr>
                <td colSpan={5} className="muted">
                  {filtered ? 'Keine Einträge zu diesen Filtern.' : 'Noch keine Einträge.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <Pager page={page} pageSize={PAGE_SIZE} total={audit.data?.total ?? 0} onChange={setPage} />
      </div>
    </>
  );
}
