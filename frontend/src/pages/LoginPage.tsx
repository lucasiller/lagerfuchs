import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { rememberReturnPath, useAuth } from '../auth/AuthContext';
import { ErrorBox } from '../components/ui';

interface AuthConfig {
  ldap: boolean;
  entra: boolean;
  /** Es gibt einen lokalen Administrator (Einrichtung und Notfall) */
  local: boolean;
  /** Hinweistext der Administration, z. B. „Nur für den Dienstgebrauch“ */
  notice: string;
}

function MicrosoftLogo() {
  return (
    <svg width="18" height="18" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#f25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
      <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
      <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
    </svg>
  );
}

export default function LoginPage() {
  const { login, loginError } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [showLocal, setShowLocal] = useState(false);

  // Welche Anmeldeverfahren der Server anbietet
  const config = useQuery({
    queryKey: ['auth-config'],
    queryFn: () => api<AuthConfig>('/auth/config', { silent401: true }),
    staleTime: Infinity,
  });
  const ldap = config.data?.ldap ?? false;
  const entra = config.data?.entra ?? false;
  const local = config.data?.local ?? false;

  // Das Formular gilt für das AD und für den lokalen Administrator. Gibt es nur diesen neben der
  // Microsoft-Anmeldung, bleibt es eingeklappt – reguläre Benutzer brauchen es nicht.
  const localOnly = local && !ldap;
  const showForm = ldap || (localOnly && (showLocal || !entra));

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <img className="login-logo" src="/logo.svg" alt="" />
        <h1>
          Lager<strong>fuchs</strong>
        </h1>

        {config.data?.notice && <p className="login-notice">{config.data.notice}</p>}
        <ErrorBox error={config.error} />
        {loginError && (
          <div className="alert alert-error" role="alert">
            {loginError}
          </div>
        )}
        {config.data && !ldap && !entra && !local && (
          <div className="alert alert-info">
            Es ist noch keine Anmeldung eingerichtet. Auf dem Server lässt sich ein lokaler Administrator anlegen:
            <br />
            <code>docker compose exec backend python -m app.cli local-admin</code>
          </div>
        )}

        {entra && (
          <>
            <p className="muted">Anmeldung mit dem Dienstkonto</p>
            {/* Vollständiger Seitenwechsel: Die Anmeldung findet bei Microsoft statt */}
            <a className="btn btn-primary btn-lg btn-ms" href="/api/v1/auth/entra/login" onClick={rememberReturnPath}>
              <MicrosoftLogo />
              Mit Microsoft anmelden
            </a>
          </>
        )}

        {entra && showForm && <div className="divider">oder</div>}

        {showForm && (
          <form onSubmit={onSubmit} className="login-form">
            {!entra && (
              <p className="muted">{ldap ? 'Anmeldung mit dem Active-Directory-Konto' : 'Anmeldung als lokaler Administrator'}</p>
            )}
            <label>
              Benutzername
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                autoCapitalize="off"
                autoCorrect="off"
                spellCheck={false}
                autoFocus={!entra || showLocal}
                required
              />
            </label>
            <label>
              Passwort
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </label>
            <ErrorBox error={error} />
            <button type="submit" className={`btn btn-lg ${entra ? '' : 'btn-primary'}`} disabled={busy}>
              {busy
                ? 'Anmeldung läuft …'
                : !entra
                  ? 'Anmelden'
                  : ldap
                    ? 'Mit Active Directory anmelden'
                    : 'Als lokaler Administrator anmelden'}
            </button>
          </form>
        )}

        {entra && localOnly && !showLocal && (
          <button type="button" className="btn btn-ghost login-local" onClick={() => setShowLocal(true)}>
            Lokale Anmeldung (Administration)
          </button>
        )}
      </div>
    </div>
  );
}
