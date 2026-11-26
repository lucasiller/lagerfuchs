import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { Dashboard } from '../api/types';
import { ErrorBox, formatDateTime, MovementBadge } from '../components/ui';

function Bars({ rows }: { rows: { key: number; label: string; quantity: number; hint: string }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.quantity));
  return (
    <div className="bars">
      {rows.map((row) => (
        <div className="bar-row" key={row.key}>
          <span className="bar-label" title={row.hint}>
            {row.label}
          </span>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(row.quantity / max) * 100}%` }} />
          </div>
          <span className="bar-value">{row.quantity}</span>
        </div>
      ))}
      {rows.length === 0 && <p className="muted">Noch keine Daten.</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { data, error, isLoading } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<Dashboard>('/dashboard'),
  });

  if (isLoading) {
    return <p className="muted">Lade Dashboard …</p>;
  }
  if (error || !data) {
    return <ErrorBox error={error ?? 'Keine Daten'} />;
  }

  return (
    <>
      <h1>Dashboard</h1>
      <div className="grid grid-3">
        <div className="card stat">
          <span className="stat-value">{data.article_count}</span>
          <span className="stat-label">aktive Artikel</span>
        </div>
        <div className={`card stat ${data.below_min_count > 0 ? 'stat-warn' : ''}`}>
          <span className="stat-value">{data.below_min_count}</span>
          <span className="stat-label">unter Mindestbestand</span>
        </div>
        <div className="card stat">
          <span className="stat-value">{data.stock_by_site.length}</span>
          <span className="stat-label">Standorte</span>
        </div>
      </div>

      <div className="grid grid-2">
        <section className="card">
          <h2>Bestand nach Standort</h2>
          <Bars
            rows={data.stock_by_site.map((s) => ({
              key: s.site_id,
              label: `${s.code} – ${s.name}`,
              quantity: s.quantity,
              hint: `${s.article_count} Artikel`,
            }))}
          />
        </section>
        <section className="card">
          <h2>Bestand nach Kategorie</h2>
          <Bars
            rows={data.stock_by_category.map((c) => ({
              key: c.category_id,
              label: c.name,
              quantity: c.quantity,
              hint: `${c.article_count} Artikel`,
            }))}
          />
        </section>
      </div>

      <section className="card">
        <h2>Artikel unter Mindestbestand</h2>
        {data.below_min.length === 0 ? (
          <p className="muted">Alle Bestände liegen über dem Mindestbestand.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Artikelnummer</th>
                <th>Bezeichnung</th>
                <th>Kategorie</th>
                <th className="num">Bestand</th>
                <th className="num">Mindestbestand</th>
              </tr>
            </thead>
            <tbody>
              {data.below_min.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link to={`/artikel?q=${encodeURIComponent(a.article_number)}`}>{a.article_number}</Link>
                  </td>
                  <td>{a.name}</td>
                  <td>{a.category_name}</td>
                  <td className="num warn">
                    {a.total_stock} {a.unit}
                  </td>
                  <td className="num">{a.min_stock}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card">
        <h2>Letzte Änderungen</h2>
        <table>
          <thead>
            <tr>
              <th>Zeitpunkt</th>
              <th>Art</th>
              <th>Artikel</th>
              <th className="num">Menge</th>
              <th>Von</th>
              <th>Nach</th>
              <th>Benutzer</th>
            </tr>
          </thead>
          <tbody>
            {data.recent_movements.map((m) => (
              <tr key={m.id}>
                <td>{formatDateTime(m.created_at)}</td>
                <td>
                  <MovementBadge type={m.type} />
                </td>
                <td>
                  {m.article_number} – {m.article_name}
                </td>
                <td className="num">
                  {m.quantity} {m.unit}
                </td>
                <td>{m.source ?? '–'}</td>
                <td>{m.target ?? '–'}</td>
                <td>{m.username}</td>
              </tr>
            ))}
            {data.recent_movements.length === 0 && (
              <tr>
                <td colSpan={7} className="muted">
                  Noch keine Lagerbewegungen.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </>
  );
}
