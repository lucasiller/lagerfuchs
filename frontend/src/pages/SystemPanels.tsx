// Einstellungen für Server-Administratoren: Anmeldung (LDAP, Entra) und System.
// Alle Werte lassen sich hier ändern, ohne die .env anzufassen oder den Server neu zu starten.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { ErrorBox, formatDateTime } from '../components/ui';

type Value = string | number | boolean;

interface SystemConfig {
  values: Record<string, Value>;
  from_ui: string[];
  locked: boolean;
  callback_url: string;
  production: boolean;
}

interface Check {
  name: string;
  ok: boolean;
  detail: string;
}

interface SaveResult {
  saved: boolean;
  checks: Check[];
  config: SystemConfig;
}

const SECRETS = ['ldap_bind_password', 'entra_client_secret'];

function useSystemConfig() {
  return useQuery({ queryKey: ['system-config'], queryFn: () => api<SystemConfig>('/system/config') });
}

/** Formularzustand: lädt die wirksamen Werte und liefert beim Speichern nur das Geänderte. */
function useConfigForm(config: SystemConfig | undefined, fields: string[]) {
  const [form, setForm] = useState<Record<string, Value> | null>(null);

  useEffect(() => {
    if (config && form === null) {
      const initial: Record<string, Value> = {};
      for (const f of fields) {
        // Geheimnisse kommen nie zurück – das Feld bleibt leer und bedeutet "unverändert"
        initial[f] = SECRETS.includes(f) ? '' : (config.values[f] ?? '');
      }
      setForm(initial);
    }
  }, [config, form, fields]);

  const changes = useMemo(() => {
    const result: Record<string, Value> = {};
    if (!config || !form) {
      return result;
    }
    for (const f of fields) {
      const changed = SECRETS.includes(f) ? form[f] !== '' : form[f] !== (config.values[f] ?? '');
      if (changed) {
        result[f] = form[f];
      }
    }
    return result;
  }, [config, form, fields]);

  return {
    form,
    changes,
    set: (field: string, value: Value) => setForm((previous) => (previous ? { ...previous, [field]: value } : previous)),
    reload: () => setForm(null),
  };
}

function Checks({ checks }: { checks: Check[] }) {
  if (checks.length === 0) {
    return null;
  }
  return (
    <ul className="checks">
      {checks.map((c) => (
        <li key={c.name} className={c.ok ? 'ok' : 'fail'}>
          <span aria-hidden="true">{c.ok ? '✓' : '✕'}</span>
          <div>
            <strong>{c.name}</strong>
            {c.detail && <span>{c.detail}</span>}
          </div>
        </li>
      ))}
    </ul>
  );
}

interface FieldDef {
  key: string;
  label: string;
  hint?: string;
  type?: 'text' | 'password' | 'number' | 'checkbox' | 'textarea' | 'select';
  options?: { value: string; label: string }[];
  wide?: boolean;
  placeholder?: string;
}

function Field({
  def,
  value,
  onChange,
  disabled,
  fromUi,
  secretSet,
}: {
  def: FieldDef;
  value: Value;
  onChange: (value: Value) => void;
  disabled: boolean;
  fromUi: boolean;
  secretSet: boolean;
}) {
  const label = (
    <>
      {def.label}
      {fromUi && <em className="source"> · hier geändert</em>}
    </>
  );
  if (def.type === 'checkbox') {
    return (
      <label className={`check ${def.wide ? 'span-2' : ''}`}>
        <input type="checkbox" checked={Boolean(value)} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
        {label}
      </label>
    );
  }
  return (
    <label className={def.wide ? 'span-2' : ''}>
      {label}
      {def.type === 'select' ? (
        <select value={String(value)} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          {def.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : def.type === 'textarea' ? (
        <textarea
          rows={4}
          value={String(value)}
          disabled={disabled}
          placeholder={def.placeholder}
          spellCheck={false}
          onChange={(e) => onChange(e.target.value)}
        />
      ) : (
        <input
          type={def.type ?? 'text'}
          value={String(value)}
          disabled={disabled}
          autoComplete={def.type === 'password' ? 'new-password' : 'off'}
          spellCheck={false}
          placeholder={def.type === 'password' && secretSet ? 'gespeichert – leer lassen, um es zu behalten' : def.placeholder}
          onChange={(e) => onChange(def.type === 'number' ? Number(e.target.value) : e.target.value)}
        />
      )}
      {def.hint && <small className="hint">{def.hint}</small>}
    </label>
  );
}

// --- Anmeldung -------------------------------------------------------------------------

const LDAP_FIELDS: FieldDef[] = [
  { key: 'ldap_uri', label: 'Server', wide: true, placeholder: 'ldaps://dc01.example.org:636', hint: 'Mehrere Domain Controller mit Komma trennen. Der Hostname muss im Zertifikat des Servers stehen.' },
  { key: 'ldap_use_starttls', label: 'StartTLS verwenden (bei ldap://…:389)', type: 'checkbox' },
  { key: 'ldap_tls_verify', label: 'Serverzertifikat prüfen', type: 'checkbox' },
  { key: 'ldap_ca_cert_pem', label: 'CA-Zertifikat (PEM)', type: 'textarea', wide: true, placeholder: '-----BEGIN CERTIFICATE-----', hint: 'Zertifikat der Zertifizierungsstelle, die das LDAPS-Zertifikat ausgestellt hat. Leer = Datei aus der .env.' },
  { key: 'ldap_bind_dn', label: 'Dienstkonto (DN)', wide: true, placeholder: 'CN=svc-lagerfuchs,OU=Service Accounts,DC=example,DC=org' },
  { key: 'ldap_bind_password', label: 'Passwort des Dienstkontos', type: 'password', wide: true },
  { key: 'ldap_user_base_dn', label: 'Benutzerbasis', placeholder: 'DC=example,DC=org' },
  { key: 'ldap_user_filter', label: 'Benutzerfilter', hint: '{username} wird durch die Eingabe ersetzt' },
  { key: 'ldap_group_base_dn', label: 'Gruppenbasis', placeholder: 'DC=example,DC=org' },
  { key: 'ldap_group_filter', label: 'Gruppenfilter', hint: '{user_dn} wird durch den DN des Benutzers ersetzt' },
  { key: 'ldap_attr_display_name', label: 'Attribut für den Anzeigenamen' },
  { key: 'ldap_attr_mail', label: 'Attribut für die E-Mail-Adresse' },
  { key: 'ldap_group_admin', label: 'Gruppe der Administratoren (DN)', wide: true },
  { key: 'ldap_group_manager', label: 'Gruppe der Lagerverwalter (DN)', wide: true },
  { key: 'ldap_group_reader', label: 'Gruppe der Leser (DN)', wide: true },
];

const ENTRA_FIELDS: FieldDef[] = [
  { key: 'entra_tenant_id', label: 'Verzeichnis-ID (Mandant)' },
  { key: 'entra_client_id', label: 'Anwendungs-ID (Client)' },
  { key: 'entra_client_secret', label: 'Geheimer Clientschlüssel (Wert)', type: 'password', wide: true },
  { key: 'entra_role_admin', label: 'App-Rolle der Administratoren' },
  { key: 'entra_group_admin', label: '… oder Gruppen-ID' },
  { key: 'entra_role_manager', label: 'App-Rolle der Lagerverwalter' },
  { key: 'entra_group_manager', label: '… oder Gruppen-ID' },
  { key: 'entra_role_reader', label: 'App-Rolle der Leser' },
  { key: 'entra_group_reader', label: '… oder Gruppen-ID' },
  { key: 'entra_redirect_uri', label: 'Umleitungs-URI (nur bei abweichender Adresse)', wide: true },
  {
    key: 'entra_login_prompt',
    label: 'Bei der Anmeldung',
    type: 'select',
    wide: true,
    options: [
      { value: 'select_account', label: 'Kontoauswahl anzeigen' },
      { value: '', label: 'Bestehende Microsoft-Sitzung verwenden (für den Anwendungsproxy)' },
      { value: 'login', label: 'Immer neu anmelden' },
    ],
  },
];

const AUTH_FIELD_KEYS = ['auth_mode', ...LDAP_FIELDS.map((f) => f.key), ...ENTRA_FIELDS.map((f) => f.key)];

export function AuthConfigPanel() {
  const queryClient = useQueryClient();
  const config = useSystemConfig();
  const { form, changes, set, reload } = useConfigForm(config.data, AUTH_FIELD_KEYS);
  const [testUser, setTestUser] = useState('');
  const [testPassword, setTestPassword] = useState('');
  const [checks, setChecks] = useState<Check[]>([]);
  const [message, setMessage] = useState<{ kind: 'success' | 'error' | 'info'; text: string } | null>(null);

  const applyConfig = (next: SystemConfig) => {
    queryClient.setQueryData(['system-config'], next);
    void queryClient.invalidateQueries({ queryKey: ['auth-config'] });
    reload();
  };

  const test = useMutation({
    mutationFn: () =>
      api<Check[]>('/system/config/test', {
        method: 'POST',
        body: { values: changes, username: testUser.trim() || null, password: testPassword || null },
      }),
    onSuccess: (result) => {
      setChecks(result);
      const failed = result.filter((c) => !c.ok).length;
      setMessage(
        failed === 0
          ? { kind: 'success', text: 'Alle Prüfungen bestanden. Gespeichert wurde noch nichts.' }
          : { kind: 'error', text: `${failed} Prüfung${failed === 1 ? '' : 'en'} fehlgeschlagen.` },
      );
    },
  });

  const save = useMutation({
    mutationFn: (force: boolean) => api<SaveResult>('/system/config', { method: 'PUT', body: { values: changes, force } }),
    onSuccess: (result) => {
      setChecks(result.checks);
      if (result.saved) {
        applyConfig(result.config);
        setMessage({ kind: 'success', text: 'Gespeichert. Die neue Konfiguration gilt sofort (auf allen Serverprozessen nach wenigen Sekunden).' });
      } else {
        setMessage({ kind: 'error', text: 'Nicht gespeichert: Der Verbindungstest ist fehlgeschlagen. So könnte sich niemand mehr anmelden.' });
      }
    },
  });

  const reset = useMutation({
    mutationFn: () => api<void>('/system/config', { method: 'DELETE' }),
    onSuccess: async () => {
      applyConfig(await api<SystemConfig>('/system/config'));
      setChecks([]);
      setMessage({ kind: 'info', text: 'Zurückgesetzt – es gelten wieder die Werte aus der .env.' });
    },
  });

  if (!config.data || !form) {
    return <ErrorBox error={config.error} />;
  }
  const { locked, from_ui: fromUi, callback_url: callbackUrl } = config.data;
  const mode = String(form.auth_mode);
  const ldap = mode === 'ldap' || mode === 'both';
  const entra = mode === 'entra' || mode === 'both';
  const dirty = Object.keys(changes).length > 0;
  const busy = test.isPending || save.isPending || reset.isPending;
  const failed = checks.some((c) => !c.ok);

  const render = (defs: FieldDef[]) =>
    defs.map((def) => (
      <Field
        key={def.key}
        def={def}
        value={form[def.key]}
        disabled={locked}
        fromUi={fromUi.includes(def.key)}
        secretSet={Boolean(config.data.values[def.key])}
        onChange={(value) => set(def.key, value)}
      />
    ));

  return (
    <>
      <h1>Anmeldung</h1>
      {locked && (
        <div className="alert alert-info">
          Die Konfiguration ist in der .env gesperrt (SYSTEM_CONFIG_LOCKED). Es gelten nur die Werte der .env.
        </div>
      )}

      <section className="card">
        <h2>Verfahren</h2>
        <Field
          def={{
            key: 'auth_mode',
            label: 'Womit melden sich Benutzer an?',
            type: 'select',
            options: [
              { value: 'ldap', label: 'Active Directory (LDAP/LDAPS)' },
              { value: 'entra', label: 'Microsoft Entra ID' },
              { value: 'both', label: 'Beides anbieten' },
              { value: 'local', label: 'Nur lokaler Administrator (Ersteinrichtung)' },
            ],
          }}
          value={form.auth_mode}
          disabled={locked}
          fromUi={fromUi.includes('auth_mode')}
          secretSet={false}
          onChange={(value) => set('auth_mode', value)}
        />
        <p className="muted" style={{ marginBottom: 0 }}>
          Vor dem Speichern prüft Lagerfuchs die neue Konfiguration gegen den Verzeichnisdienst. Schlägt die Prüfung fehl,
          wird nichts übernommen – so sperrt sich niemand versehentlich aus.
        </p>
        {mode === 'local' && (
          <div className="alert alert-info" style={{ marginTop: 12, marginBottom: 0 }}>
            Nur der lokale Administrator kann sich anmelden. Für den Betrieb hier Active Directory oder Microsoft Entra ID
            einrichten.
          </div>
        )}
      </section>

      {ldap && (
        <section className="card">
          <h2>Active Directory (LDAP)</h2>
          <div className="form-grid">{render(LDAP_FIELDS)}</div>
          <h3>Mit einem Konto testen (optional)</h3>
          <div className="form-grid">
            <label>
              Anmeldename
              <input value={testUser} onChange={(e) => setTestUser(e.target.value)} autoComplete="off" placeholder="zeigt Gruppen und Rolle" />
            </label>
            <label>
              Passwort (nur für den Test, wird nicht gespeichert)
              <input type="password" value={testPassword} onChange={(e) => setTestPassword(e.target.value)} autoComplete="new-password" />
            </label>
          </div>
        </section>
      )}

      {entra && (
        <section className="card">
          <h2>Microsoft Entra ID</h2>
          <div className="form-grid">{render(ENTRA_FIELDS)}</div>
          <p className="muted" style={{ marginBottom: 0 }}>
            In der App-Registrierung als Umleitungs-URI (Plattform „Web“) eintragen:
            <br />
            <code>{callbackUrl}</code>
          </p>
        </section>
      )}

      <ErrorBox error={test.error ?? save.error ?? reset.error} />
      {message && <div className={`alert alert-${message.kind}`}>{message.text}</div>}
      <Checks checks={checks} />

      {!locked && (
        <div className="modal-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => test.mutate()}>
            {test.isPending ? 'Teste …' : 'Verbindung testen'}
          </button>
          <button type="button" className="btn btn-primary" disabled={busy || !dirty} onClick={() => save.mutate(false)}>
            {save.isPending ? 'Prüfe und speichere …' : 'Speichern'}
          </button>
          {failed && dirty && (
            <button
              type="button"
              className="btn btn-danger"
              disabled={busy}
              onClick={() => {
                if (window.confirm('Trotz fehlgeschlagenem Test speichern? Wenn die Konfiguration nicht stimmt, kann sich niemand mehr anmelden.')) {
                  save.mutate(true);
                }
              }}
            >
              Trotzdem speichern
            </button>
          )}
          <span className="spacer" />
          {fromUi.length > 0 && (
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => {
                if (window.confirm('Alle hier vorgenommenen Einstellungen verwerfen? Danach gelten wieder die Werte aus der .env.')) {
                  reset.mutate();
                }
              }}
            >
              Auf .env zurücksetzen
            </button>
          )}
        </div>
      )}

      <div style={{ marginTop: '1.25rem' }}>
        <LocalAdminCard />
      </div>

      <section className="card">
        <h2>Falls sich niemand mehr anmelden kann</h2>
        <p className="muted" style={{ margin: 0 }}>
          Mit dem lokalen Administrator anmelden und die Konfiguration korrigieren. Ist er nicht eingerichtet oder das
          Passwort verloren, hilft der Server – Passwort neu setzen:
          <br />
          <code>docker compose exec backend python -m app.cli local-admin</code>
          <br />
          oder alle Einstellungen aus der Oberfläche verwerfen, sodass wieder die .env gilt:
          <br />
          <code>docker compose exec backend python -m app.cli config-reset</code>
        </p>
      </section>
    </>
  );
}

// --- System ------------------------------------------------------------------------------

interface SystemStatus {
  version: string;
  environment: string;
  server_name: string;
  server_time: string;
  database: { version: string; schema: string; size_mb: number; user: string; restricted_user: boolean };
  counts: { articles: number; movements: number; audit_entries: number; active_sessions: number };
  last_movement_at: string | null;
  auth: { mode: string; ldap: boolean; entra: boolean; configured_in_ui: boolean; locked: boolean };
  api_docs: boolean;
  certificate: { subject: string; issuer: string; expires_at: string; days_left: number } | null;
}

const SESSION_FIELDS: FieldDef[] = [
  { key: 'session_idle_minutes', label: 'Abmeldung nach Inaktivität (Minuten)', type: 'number' },
  { key: 'session_max_hours', label: 'Höchstdauer einer Sitzung (Stunden)', type: 'number' },
  { key: 'session_recheck_minutes', label: 'Rollenprüfung im AD alle … Minuten', type: 'number' },
  {
    key: 'cookie_samesite',
    label: 'Cookie-Einstellung',
    type: 'select',
    options: [
      { value: 'lax', label: 'Standard (lax)' },
      { value: 'strict', label: 'Streng (strict)' },
      { value: 'none', label: 'Für den Teams-Tab (none)' },
    ],
  },
  {
    key: 'local_admin_networks',
    label: 'Lokaler Administrator: Anmeldung nur aus diesen Netzen',
    wide: true,
    placeholder: 'leer = von überall, z. B. 10.20.0.0/16, 192.168.5.0/24',
  },
  { key: 'login_notice', label: 'Hinweis auf der Anmeldeseite', type: 'textarea', wide: true, placeholder: 'z. B. Nur für den Dienstgebrauch.' },
];
const SESSION_FIELD_KEYS = SESSION_FIELDS.map((f) => f.key);

function Fact({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <>
      <dt>{label}</dt>
      <dd className={warn ? 'warn' : ''}>{value}</dd>
    </>
  );
}

export function SystemPanel() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['system-status'], queryFn: () => api<SystemStatus>('/system/status') });
  const config = useSystemConfig();
  const { form, changes, set, reload } = useConfigForm(config.data, SESSION_FIELD_KEYS);
  const [saved, setSaved] = useState(false);

  const save = useMutation({
    mutationFn: () => api<SaveResult>('/system/config', { method: 'PUT', body: { values: changes, force: false } }),
    onSuccess: (result) => {
      queryClient.setQueryData(['system-config'], result.config);
      void queryClient.invalidateQueries({ queryKey: ['auth-config'] });
      reload();
      setSaved(true);
    },
  });

  const s = status.data;
  const cert = s?.certificate;
  const authLabel = s ? [s.auth.ldap && 'Active Directory', s.auth.entra && 'Microsoft Entra ID'].filter(Boolean).join(' und ') || 'nur lokaler Administrator' : '';

  return (
    <>
      <h1>System</h1>
      <ErrorBox error={status.error ?? config.error} />

      {s && (
        <section className="card">
          <h2>Status</h2>
          <dl className="facts">
            <Fact label="Version" value={`${s.version} (${s.environment === 'production' ? 'Produktion' : 'Entwicklung'})`} />
            <Fact label="Adresse" value={s.server_name} />
            <Fact label="Anmeldung" value={`${authLabel}${s.auth.locked ? ' · gesperrt auf .env' : s.auth.configured_in_ui ? ' · hier konfiguriert' : ' · aus der .env'}`} />
            <Fact
              label="Zertifikat"
              value={cert ? `gültig bis ${formatDateTime(cert.expires_at)} (noch ${cert.days_left} Tage)` : 'nicht lesbar'}
              warn={cert ? cert.days_left < 30 : false}
            />
            <Fact label="Datenbank" value={`PostgreSQL ${s.database.version.split(' ')[0]} · Schema ${s.database.schema} · ${s.database.size_mb} MB`} />
            <Fact
              label="Datenbankbenutzer"
              value={`${s.database.user}${s.database.restricted_user ? ' (eingeschränkt)' : ' – Hauptbenutzer, nur für Entwicklung'}`}
              warn={!s.database.restricted_user}
            />
            <Fact label="Bestand" value={`${s.counts.articles} Artikel · ${s.counts.movements} Buchungen · ${s.counts.audit_entries} Audit-Einträge`} />
            <Fact label="Letzte Buchung" value={s.last_movement_at ? formatDateTime(s.last_movement_at) : '–'} />
            <Fact label="Aktive Sitzungen" value={String(s.counts.active_sessions)} />
            <Fact label="Swagger (/api/docs)" value={s.api_docs ? 'eingeschaltet' : 'ausgeschaltet'} warn={s.api_docs && s.environment === 'production'} />
          </dl>
          <p className="muted" style={{ margin: 0 }}>
            Datenbank, Servername, Zertifikat und Geheimnisse werden bewusst nur in der .env auf dem Server gepflegt.
          </p>
        </section>
      )}

      {config.data && form && (
        <section className="card">
          <h2>Sitzungen und Anmeldeseite</h2>
          <div className="form-grid">
            {SESSION_FIELDS.map((def) => (
              <Field
                key={def.key}
                def={def}
                value={form[def.key]}
                disabled={config.data.locked}
                fromUi={config.data.from_ui.includes(def.key)}
                secretSet={false}
                onChange={(value) => {
                  setSaved(false);
                  set(def.key, value);
                }}
              />
            ))}
          </div>
          <ErrorBox error={save.error} />
          {saved && <div className="alert alert-success">Gespeichert.</div>}
          {!config.data.locked && (
            <button type="button" className="btn btn-primary" disabled={save.isPending || Object.keys(changes).length === 0} onClick={() => save.mutate()}>
              Speichern
            </button>
          )}
        </section>
      )}
    </>
  );
}

// --- Lokaler Administrator ------------------------------------------------------------------

interface LocalAdmin {
  enabled: boolean;
  username: string;
  updated_at: string | null;
  updated_by: string | null;
  locked_until: string | null;
  networks: string;
  min_password_length: number;
}

/** Ein einzelnes lokales Konto mit vollen Rechten – für die Ersteinrichtung und den Notfall. */
export function LocalAdminCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['local-admin'], queryFn: () => api<LocalAdmin>('/system/local-admin') });
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [message, setMessage] = useState('');

  const done = (text: string) => {
    setPassword('');
    setRepeat('');
    setMessage(text);
    void queryClient.invalidateQueries({ queryKey: ['local-admin'] });
    void queryClient.invalidateQueries({ queryKey: ['auth-config'] });
  };
  const save = useMutation({
    mutationFn: () =>
      api<LocalAdmin>('/system/local-admin', {
        method: 'PUT',
        body: { username: (username || status.data?.username || 'admin').trim(), password },
      }),
    onSuccess: () => done('Gespeichert. Das Passwort wird nicht noch einmal angezeigt – bitte sicher hinterlegen.'),
  });
  const disable = useMutation({
    mutationFn: () => api<void>('/system/local-admin', { method: 'DELETE' }),
    onSuccess: () => done('Der lokale Administrator ist deaktiviert.'),
  });

  const s = status.data;
  if (!s) {
    return <ErrorBox error={status.error} />;
  }
  const mismatch = repeat !== '' && repeat !== password;
  const valid = password.length >= s.min_password_length && password === repeat;

  return (
    <section className="card">
      <h2>Lokaler Administrator</h2>
      <p>
        Ein einzelnes Konto mit vollen Rechten, das nicht aus dem Verzeichnis kommt – für die Ersteinrichtung und für
        den Notfall, wenn die Anmeldung über Microsoft oder das AD gestört ist. Alle anderen melden sich weiterhin
        über das Verzeichnis an.
      </p>
      <dl className="facts">
        <dt>Status</dt>
        <dd className={s.enabled ? '' : 'warn'}>{s.enabled ? `aktiv als „${s.username}“` : 'nicht eingerichtet'}</dd>
        {s.updated_at && (
          <>
            <dt>Passwort gesetzt</dt>
            <dd>
              {formatDateTime(s.updated_at)} · {s.updated_by}
            </dd>
          </>
        )}
        {s.locked_until && (
          <>
            <dt>Gesperrt bis</dt>
            <dd className="warn">{formatDateTime(s.locked_until)} (zu viele Fehlversuche)</dd>
          </>
        )}
        <dt>Anmeldung erlaubt aus</dt>
        <dd>{s.networks || 'allen Netzen'}</dd>
      </dl>

      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          setMessage('');
          save.mutate();
        }}
      >
        <label className="span-2">
          Anmeldename
          <input
            value={username || s.username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
          />
          <small className="hint">Darf nicht wie ein Konto im Verzeichnis heißen – dieser Name wird immer lokal geprüft.</small>
        </label>
        <label>
          {s.enabled ? 'Neues Passwort' : 'Passwort'} (mindestens {s.min_password_length} Zeichen)
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
        </label>
        <label>
          Passwort wiederholen
          <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" />
          {mismatch && <small className="hint warn">Die Eingaben stimmen nicht überein.</small>}
        </label>
        <div className="span-2 filters">
          <button type="submit" className="btn btn-primary" disabled={!valid || save.isPending}>
            {s.enabled ? 'Passwort ändern' : 'Einrichten'}
          </button>
          {s.enabled && (
            <button
              type="button"
              className="btn btn-danger"
              disabled={disable.isPending}
              onClick={() => {
                if (window.confirm('Lokalen Administrator deaktivieren? Danach ist die Anmeldung nur noch über das Verzeichnis möglich.')) {
                  disable.mutate();
                }
              }}
            >
              Deaktivieren
            </button>
          )}
        </div>
      </form>
      <ErrorBox error={save.error ?? disable.error} />
      {message && <div className="alert alert-success">{message}</div>}
      <p className="muted" style={{ marginBottom: 0 }}>
        Jede Anmeldung mit diesem Konto steht im Audit-Log. Nach fünf Fehlversuchen ist es 15 Minuten gesperrt. Unter
        „System“ lässt sich die Anmeldung auf bestimmte Netze beschränken, z. B. das Admin-Netz.
      </p>
    </section>
  );
}
