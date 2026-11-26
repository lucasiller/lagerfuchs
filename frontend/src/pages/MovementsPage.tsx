import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { MOVEMENT_LABELS, type Article, type Movement, type MovementType, type Page } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox, formatDateTime, MovementBadge, Pager } from '../components/ui';
import { useSites, useStorageLocations } from '../hooks/useMasterData';

const PAGE_SIZE = 25;

function BookingForm() {
  const queryClient = useQueryClient();
  const [type, setType] = useState<MovementType>('in');
  const [articleId, setArticleId] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [sourceId, setSourceId] = useState('');
  const [targetId, setTargetId] = useState('');
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const [success, setSuccess] = useState('');

  const locations = useStorageLocations();
  // Grundgerüst: Auswahlliste aller aktiven Artikel (bei sehr großen Beständen durch Suchfeld ersetzen)
  const articles = useQuery({
    queryKey: ['articles', 'select'],
    queryFn: () => api<Page<Article>>('/articles', { params: { page_size: 500 } }),
  });

  const book = useMutation({
    mutationFn: () =>
      api<Movement>('/movements', {
        method: 'POST',
        body: {
          type,
          article_id: Number(articleId),
          quantity: Number(quantity),
          source_location_id: type !== 'in' && sourceId ? Number(sourceId) : null,
          target_location_id: type !== 'out' && targetId ? Number(targetId) : null,
          reference: reference.trim() || null,
          note: note.trim() || null,
        },
      }),
    onSuccess: (movement) => {
      setSuccess(`${MOVEMENT_LABELS[movement.type]} gebucht: ${movement.quantity} × ${movement.article_number}`);
      setQuantity('1');
      setReference('');
      setNote('');
      void queryClient.invalidateQueries({ queryKey: ['movements'] });
      void queryClient.invalidateQueries({ queryKey: ['articles'] });
      void queryClient.invalidateQueries({ queryKey: ['article'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSuccess('');
    book.mutate();
  }

  const { canWriteAt } = useAuth();
  const locationOptions = locations.data?.filter((l) => canWriteAt(l.site_id)).map((l) => (
    <option key={l.id} value={l.id}>
      {l.site_code} / {l.name}
    </option>
  ));

  return (
    <form className="card" onSubmit={onSubmit}>
      <h2>Bewegung buchen</h2>
      <div className="form-grid">
        <label>
          Art
          <select value={type} onChange={(e) => setType(e.target.value as MovementType)}>
            <option value="in">Wareneingang</option>
            <option value="out">Warenausgang</option>
            <option value="transfer">Umlagerung</option>
          </select>
        </label>
        <label>
          Artikel
          <select value={articleId} onChange={(e) => setArticleId(e.target.value)} required>
            <option value="">– bitte wählen –</option>
            {articles.data?.items.map((a) => (
              <option key={a.id} value={a.id}>
                {a.article_number} – {a.name} (Bestand: {a.total_stock})
              </option>
            ))}
          </select>
        </label>
        <label>
          Menge
          <input type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} required />
        </label>
        {type !== 'in' && (
          <label>
            Von Lagerort
            <select value={sourceId} onChange={(e) => setSourceId(e.target.value)} required>
              <option value="">– bitte wählen –</option>
              {locationOptions}
            </select>
          </label>
        )}
        {type !== 'out' && (
          <label>
            Nach Lagerort
            <select value={targetId} onChange={(e) => setTargetId(e.target.value)} required>
              <option value="">– bitte wählen –</option>
              {locationOptions}
            </select>
          </label>
        )}
        <label>
          Referenz (Ticket, Lieferschein …)
          <input value={reference} onChange={(e) => setReference(e.target.value)} maxLength={120} />
        </label>
        <label className="span-2">
          Bemerkung
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
      <ErrorBox error={book.error} />
      {success && <div className="alert alert-success">{success}</div>}
      <button type="submit" className="btn btn-primary" disabled={book.isPending}>
        Buchen
      </button>
    </form>
  );
}

export default function MovementsPage() {
  const { canEdit } = useAuth();
  const [type, setType] = useState('');
  const [siteId, setSiteId] = useState('');
  const [page, setPage] = useState(1);
  const sites = useSites();

  const params = { type, site_id: siteId, page, page_size: PAGE_SIZE };
  const movements = useQuery({
    queryKey: ['movements', params],
    queryFn: () => api<Page<Movement>>('/movements', { params }),
    placeholderData: (previous) => previous,
  });

  return (
    <>
      <h1>Lagerbewegungen</h1>
      {canEdit && <BookingForm />}

      <div className="card">
        <div className="page-head">
          <h2>Historie</h2>
          <div className="filters inline">
            <select
              value={type}
              onChange={(e) => {
                setType(e.target.value);
                setPage(1);
              }}
              aria-label="Art"
            >
              <option value="">Alle Arten</option>
              <option value="in">Wareneingang</option>
              <option value="out">Warenausgang</option>
              <option value="transfer">Umlagerung</option>
            </select>
            <select
              value={siteId}
              onChange={(e) => {
                setSiteId(e.target.value);
                setPage(1);
              }}
              aria-label="Standort"
            >
              <option value="">Alle Standorte</option>
              {sites.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} – {s.name}
                </option>
              ))}
            </select>
          </div>
        </div>
        <ErrorBox error={movements.error} />
        <table>
          <thead>
            <tr>
              <th>Zeitpunkt</th>
              <th>Art</th>
              <th>Artikel</th>
              <th className="num">Menge</th>
              <th>Von</th>
              <th>Nach</th>
              <th>Referenz</th>
              <th>Benutzer</th>
            </tr>
          </thead>
          <tbody>
            {movements.data?.items.map((m) => (
              <tr key={m.id} title={m.note ?? undefined}>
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
                <td>{m.reference ?? '–'}</td>
                <td>{m.username}</td>
              </tr>
            ))}
            {movements.data?.items.length === 0 && (
              <tr>
                <td colSpan={8} className="muted">
                  Keine Lagerbewegungen gefunden.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <Pager page={page} pageSize={PAGE_SIZE} total={movements.data?.total ?? 0} onChange={setPage} />
      </div>
    </>
  );
}
