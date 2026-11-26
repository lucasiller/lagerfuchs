// Schlanker Fetch-Wrapper für die Lagerfuchs-API.
//
// Die Sitzung liegt in einem HttpOnly-Cookie, das der Browser automatisch mitsendet –
// JavaScript kann es weder lesen noch stehlen lassen. Jede Anfrage trägt zusätzlich den
// Header X-Requested-With: Ohne ihn lehnt der Server schreibende Zugriffe ab (CSRF-Schutz).

const API_BASE = '/api/v1';

export const UNAUTHORIZED_EVENT = 'lagerfuchs:unauthorized';

// fetch scheitert ohne Antwort, wenn der Server nicht erreichbar ist – oder wenn ein vorgeschalteter
// Zugang (z. B. der Entra-Anwendungsproxy) die Anfrage zur Anmeldung umleitet, weil dessen Sitzung
// abgelaufen ist. In beiden Fällen hilft ein Neuladen der Seite.
const OFFLINE_MESSAGE =
  'Keine Verbindung zu Lagerfuchs. Bitte die Seite neu laden – war sie lange geöffnet, ist die Anmeldung am Zugang abgelaufen.';

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  params?: Params;
  /** true: ein 401 meldet den Benutzer nicht ab (Anmeldung, Sitzungsprüfung beim Start) */
  silent401?: boolean;
}

function errorMessage(status: number, payload: unknown): string {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    // Validierungsfehler von FastAPI
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg ?? ''}`)
      .join('; ');
  }
  if (status === 429) {
    return 'Zu viele Anmeldeversuche – bitte kurz warten.';
  }
  return `Fehler ${status}`;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options.params ?? {})) {
    if (value !== null && value !== undefined && value !== '') {
      query.set(key, String(value));
    }
  }
  const url = `${API_BASE}${path}${query.size > 0 ? `?${query.toString()}` : ''}`;

  const headers: Record<string, string> = { 'X-Requested-With': 'Lagerfuchs' };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  const response = await fetch(url, {
    method: options.method ?? 'GET',
    headers,
    credentials: 'same-origin',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  }).catch(() => {
    throw new ApiError(0, OFFLINE_MESSAGE);
  });

  if (response.status === 204) {
    return undefined as T;
  }
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && !options.silent401) {
      // Sitzung abgelaufen oder widerrufen → AuthContext zeigt die Anmeldung
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(response.status, errorMessage(response.status, payload));
  }
  return payload as T;
}

/** Datei vom Server abrufen (POST mit JSON) und im Browser als Download speichern. */
export async function download(path: string, body: unknown): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'X-Requested-With': 'Lagerfuchs', 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify(body),
  }).catch(() => {
    throw new ApiError(0, OFFLINE_MESSAGE);
  });
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    if (response.status === 401) {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(response.status, errorMessage(response.status, payload));
  }
  const filename = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') ?? '')?.[1] ?? 'download';
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
