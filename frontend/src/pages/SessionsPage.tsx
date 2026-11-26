// Aktive Sitzungen einsehen und widerrufen (nur Administratoren).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { ROLE_LABELS, type SessionInfo } from '../api/types';
import { ErrorBox, formatDateTime } from '../components/ui';

function device(userAgent: string | null): string {
  if (!userAgent) {
    return '–';
  }
  const system = /iPhone|iPad|Android|Windows|Macintosh|Linux/.exec(userAgent)?.[0] ?? 'Unbekannt';
  const browser = /Teams|Edg|Firefox|Chrome|Safari/.exec(userAgent)?.[0]?.replace('Edg', 'Edge') ?? '';
  return `${system}${browser ? ` · ${browser}` : ''}`;
}

export default function SessionsPage() {
  const queryClient = useQueryClient();
  const sessions = useQuery({
    queryKey: ['sessions'],
    queryFn: () => api<SessionInfo[]>('/sessions'),
    refetchInterval: 30_000,
  });
  const revoke = useMutation({
    mutationFn: (id: number) => api<void>(`/sessions/${id}`, { method: 'DELETE' }),
    onSettled: () => void queryClient.invalidateQueries({ queryKey: ['sessions'] }),
  });

  return (
    <>
      <h1>Sitzungen</h1>
      <p className="lead">
        Wer gerade angemeldet ist. Eine widerrufene Sitzung ist sofort ungültig – der Benutzer muss sich neu anmelden.
      </p>
      <ErrorBox error={sessions.error ?? revoke.error} />
      <div className="card">
        <table>
          <thead>
            <tr>
              <th>Benutzer</th>
              <th>Rolle</th>
              <th>Anmeldung</th>
              <th>Zuletzt aktiv</th>
              <th>Gerät</th>
              <th>IP-Adresse</th>
              <th aria-label="Aktion" />
            </tr>
          </thead>
          <tbody>
            {sessions.data?.map((s) => (
              <tr key={s.id}>
                <td>
                  <strong>{s.display_name}</strong>
                  <br />
                  <span className="muted">{s.username}</span>
                </td>
                <td>{ROLE_LABELS[s.role]}</td>
                <td>
                  {formatDateTime(s.created_at)}
                  <br />
                  <span className="muted">{s.auth_via === 'entra' ? 'Microsoft' : s.auth_via === 'local' ? 'Lokales Konto' : 'Active Directory'}</span>
                </td>
                <td>{formatDateTime(s.last_seen_at)}</td>
                <td>{device(s.user_agent)}</td>
                <td>{s.client_ip ?? '–'}</td>
                <td className="num">
                  {s.current ? (
                    <span className="badge badge-transfer">diese Sitzung</span>
                  ) : (
                    <button type="button" className="btn btn-danger" disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}>
                      Widerrufen
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
