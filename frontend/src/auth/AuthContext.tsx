import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, UNAUTHORIZED_EVENT } from '../api/client';
import { ACCESS_RANK, type AccessLevel, type LoginResponse, type User } from '../api/types';

const RETURN_KEY = 'lagerfuchs.returnTo';

interface AuthState {
  user: User | null;
  /** true, solange beim Start geprüft wird, ob eine Sitzung besteht */
  loading: boolean;
  /** Darf an mindestens einem Standort ändern (Artikel pflegen, buchen) */
  canEdit: boolean;
  /** Globaler Administrator (Rolle aus dem Verzeichnis) */
  isAdmin: boolean;
  /** Zugriffsstufe an einem Standort */
  levelAt: (siteId: number) => AccessLevel;
  /** Darf an diesem Standort buchen */
  canWriteAt: (siteId: number) => boolean;
  /** Darf die Lagerorte dieses Standorts verwalten */
  canAdminAt: (siteId: number) => boolean;
  /** Meldung nach einer fehlgeschlagenen Microsoft-Anmeldung */
  loginError: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

/** Ergebnis der Microsoft-Anmeldung aus dem URL-Fragment lesen (#login=ok oder #login_error=…). */
function readFragment(): { error?: string } {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const ok = params.get('login') === 'ok';
  const error = params.get('login_error') ?? undefined;
  if (ok || error) {
    // Fragment aus Adresszeile und Verlauf entfernen und zur Seite zurückkehren,
    // von der aus die Anmeldung gestartet wurde (z. B. /entnahme in der installierten App)
    const returnTo = sessionStorage.getItem(RETURN_KEY);
    sessionStorage.removeItem(RETURN_KEY);
    const target = ok && returnTo?.startsWith('/') ? returnTo : window.location.pathname;
    window.history.replaceState(null, '', target);
  }
  return { error };
}

// Einmal beim Laden auswerten – noch bevor der Router die Adresse liest
const FRAGMENT = readFragment();

/** Vor dem Wechsel zu Microsoft merken, wohin es danach zurückgehen soll. */
export function rememberReturnPath(): void {
  sessionStorage.setItem(RETURN_KEY, window.location.pathname + window.location.search);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [loginError, setLoginError] = useState<string | null>(FRAGMENT.error ?? null);
  const queryClient = useQueryClient();

  // Beim Start: Besteht bereits eine Sitzung? Das weiß nur der Server (HttpOnly-Cookie).
  useEffect(() => {
    api<User>('/auth/me', { silent401: true })
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  // Rechte können sich jederzeit ändern (Regeln, Rollenentzug): beim Zurückkehren ins Fenster neu laden
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === 'visible') {
        api<User>('/auth/me').then(setUser).catch(() => undefined);
      }
    };
    document.addEventListener('visibilitychange', refresh);
    return () => document.removeEventListener('visibilitychange', refresh);
  }, []);

  const clear = useCallback(() => {
    setUser(null);
    queryClient.clear();
  }, [queryClient]);

  const logout = useCallback(() => {
    // Sitzung auf dem Server beenden; die Oberfläche wechselt sofort zur Anmeldung
    void api<void>('/auth/logout', { method: 'POST', silent401: true }).catch(() => undefined);
    clear();
  }, [clear]);

  const login = useCallback(async (username: string, password: string) => {
    const result = await api<LoginResponse>('/auth/login', {
      method: 'POST',
      body: { username, password },
      silent401: true,
    });
    setLoginError(null);
    setUser(result.user);
  }, []);

  useEffect(() => {
    window.addEventListener(UNAUTHORIZED_EVENT, clear);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, clear);
  }, [clear]);

  const value = useMemo<AuthState>(() => {
    const levelAt = (siteId: number): AccessLevel => {
      if (!user) {
        return 'none';
      }
      if (user.access.global_admin) {
        return 'admin';
      }
      return user.access.sites[String(siteId)] ?? user.access.default_level;
    };
    return {
      user,
      loading,
      canEdit: user?.role === 'admin' || user?.role === 'manager',
      isAdmin: Boolean(user?.access.global_admin),
      levelAt,
      canWriteAt: (siteId: number) => ACCESS_RANK[levelAt(siteId)] >= ACCESS_RANK.write,
      canAdminAt: (siteId: number) => ACCESS_RANK[levelAt(siteId)] >= ACCESS_RANK.admin,
      loginError,
      login,
      logout,
    };
  }, [user, loading, loginError, login, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth muss innerhalb von AuthProvider verwendet werden');
  }
  return context;
}
