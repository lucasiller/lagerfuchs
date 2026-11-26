// Schnellbuchung: Entnahme, Wareneingang und Umlagerung in drei Schritten –
// suchen oder scannen → antippen → Menge → buchen.
// Für Handy und Tablet gebaut; funktioniert genauso am PC und als Teams-Tab.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Article, ArticleDetail, Movement, MovementType, Page } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import Scanner from '../components/Scanner';
import { ErrorBox, Modal } from '../components/ui';
import { useStorageLocations } from '../hooks/useMasterData';

const LAST_SOURCE_KEY = 'lagerfuchs.lastLocation';
const LAST_TARGET_KEY = 'lagerfuchs.lastTarget';

const MODES: { value: MovementType; label: string; verb: string; done: string }[] = [
  { value: 'out', label: 'Entnahme', verb: 'entnehmen', done: 'entnommen' },
  { value: 'in', label: 'Eingang', verb: 'einbuchen', done: 'eingebucht' },
  { value: 'transfer', label: 'Umlagern', verb: 'umlagern', done: 'umgelagert' },
];

interface Selection {
  id: number;
  article_number: string;
  name: string;
}

interface Done {
  movement: Movement;
  sourceId: number | null;
  targetId: number | null;
  undone: boolean;
}

function invalidateStock(queryClient: ReturnType<typeof useQueryClient>) {
  for (const key of ['articles', 'article', 'movements', 'dashboard']) {
    void queryClient.invalidateQueries({ queryKey: [key] });
  }
}

function storedId(key: string): number | null {
  const value = Number(localStorage.getItem(key));
  return Number.isInteger(value) && value > 0 ? value : null;
}

/** Blatt mit Lagerort(en), Menge und dem einen großen Knopf. */
function BookingSheet({
  selection,
  mode,
  onModeChange,
  onClose,
  onDone,
}: {
  selection: Selection;
  mode: MovementType;
  /** Art der Buchung im Blatt wechseln – wichtig nach einem QR-Scan, der immer als Entnahme startet */
  onModeChange: (mode: MovementType) => void;
  onClose: () => void;
  onDone: (done: Done) => void;
}) {
  const { canEdit, canWriteAt } = useAuth();
  const queryClient = useQueryClient();
  const needsSource = mode !== 'in';
  const needsTarget = mode !== 'out';
  const modeInfo = MODES.find((m) => m.value === mode)!;

  const [sourceId, setSourceId] = useState<number | null>(null);
  const [targetId, setTargetId] = useState<number | null>(null);
  const [quantity, setQuantity] = useState(1);
  // Solange die vorbelegte 1 unberührt ist, ersetzt die erste Schnelltaste sie (+5 ergibt 5, nicht 6);
  // danach wird addiert (+5 und +5 ergibt 10).
  const [touched, setTouched] = useState(false);
  const [reference, setReference] = useState('');
  const [showReference, setShowReference] = useState(false);

  const detail = useQuery({
    queryKey: ['article', selection.id],
    queryFn: () => api<ArticleDetail>(`/articles/${selection.id}`),
  });
  const locations = useStorageLocations();
  // Wer buchen darf, sieht hier nur die Standorte, an denen er buchen darf; Leser sehen alle sichtbaren
  const allStocks = detail.data?.stocks ?? [];
  const stocks = canEdit ? allStocks.filter((s) => canWriteAt(s.site_id)) : allStocks;
  const unit = detail.data?.unit ?? '';

  // Vorauswahl der Quelle: zuletzt benutzter Lagerort, sonst der mit dem größten Bestand
  useEffect(() => {
    if (!needsSource || sourceId !== null || stocks.length === 0) {
      return;
    }
    const last = storedId(LAST_SOURCE_KEY);
    const preferred = stocks.find((s) => s.storage_location_id === last);
    const largest = [...stocks].sort((a, b) => b.quantity - a.quantity)[0];
    setSourceId((preferred ?? largest).storage_location_id);
  }, [needsSource, stocks, sourceId]);

  // Vorauswahl des Ziels beim Wareneingang: zuletzt benutztes Ziel, sonst wo der Artikel schon liegt
  useEffect(() => {
    if (mode !== 'in' || targetId !== null || !detail.data || !locations.data) {
      return;
    }
    const last = storedId(LAST_TARGET_KEY);
    const known = locations.data.find((l) => l.id === last) ?? locations.data.find((l) => stocks.some((s) => s.storage_location_id === l.id));
    if (known) {
      setTargetId(known.id);
    }
  }, [mode, targetId, detail.data, locations.data, stocks]);

  const available = stocks.find((s) => s.storage_location_id === sourceId)?.quantity ?? 0;
  const limit = needsSource ? available : 100_000;
  const base = touched ? quantity : 0;
  const targetOptions = (locations.data ?? []).filter(
    (l) => canWriteAt(l.site_id) && l.id !== (needsSource ? sourceId : null),
  );
  // Schnellwahl für das Ziel: Lagerorte, an denen der Artikel bereits liegt, plus das zuletzt benutzte Ziel
  const targetChips = targetOptions.filter(
    (l) => stocks.some((s) => s.storage_location_id === l.id) || l.id === storedId(LAST_TARGET_KEY) || l.id === targetId,
  );

  const valid =
    quantity >= 1 &&
    quantity <= limit &&
    (!needsSource || sourceId !== null) &&
    (!needsTarget || (targetId !== null && targetId !== sourceId));

  const book = useMutation({
    mutationFn: () =>
      api<Movement>('/movements', {
        method: 'POST',
        body: {
          type: mode,
          article_id: selection.id,
          quantity,
          source_location_id: needsSource ? sourceId : null,
          target_location_id: needsTarget ? targetId : null,
          reference: reference.trim() || null,
        },
      }),
    onSuccess: (movement) => {
      if (needsSource && sourceId) {
        localStorage.setItem(LAST_SOURCE_KEY, String(sourceId));
      }
      if (needsTarget && targetId) {
        localStorage.setItem(LAST_TARGET_KEY, String(targetId));
      }
      invalidateStock(queryClient);
      onDone({ movement, sourceId: needsSource ? sourceId : null, targetId: needsTarget ? targetId : null, undone: false });
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (valid) {
      book.mutate();
    }
  }

  const noStock = needsSource && detail.data !== undefined && stocks.length === 0;

  return (
    <div className="sheet">
      <Modal title={selection.name} onClose={onClose}>
        <p className="sheet-sub">{selection.article_number}</p>

        <div className="segmented sheet-modes" role="tablist" aria-label="Art der Buchung">
          {MODES.map((m) => (
            <button
              type="button"
              role="tab"
              key={m.value}
              aria-selected={m.value === mode}
              className={m.value === mode ? 'active' : ''}
              onClick={() => onModeChange(m.value)}
            >
              {m.label}
            </button>
          ))}
        </div>

        {(detail.isLoading || locations.isLoading) && <p className="muted">Lade Bestand …</p>}
        <ErrorBox error={detail.error ?? locations.error} />

        {noStock && (
          <div className="alert alert-info">
            {allStocks.length > 0
              ? 'Der Artikel liegt nur an Standorten, an denen du nicht buchen darfst.'
              : 'Dieser Artikel hat aktuell keinen Bestand.'}{' '}
            <button type="button" className="link-button" onClick={() => onModeChange('in')}>
              Neue Ware einbuchen
            </button>

          </div>
        )}

        {detail.data && !noStock && (
          <form onSubmit={onSubmit}>
            {needsSource && (
              <>
                <h2>{mode === 'transfer' ? 'Von' : 'Lagerort'}</h2>
                <div className="chip-row">
                  {stocks.map((s) => (
                    <button
                      type="button"
                      key={s.storage_location_id}
                      className={`chip ${s.storage_location_id === sourceId ? 'selected' : ''}`}
                      onClick={() => {
                        setSourceId(s.storage_location_id);
                        setQuantity((q) => Math.max(1, Math.min(q, s.quantity)));
                        if (targetId === s.storage_location_id) {
                          setTargetId(null);
                        }
                      }}
                    >
                      {s.site_code} / {s.storage_location_name}
                      <small>
                        {s.quantity} {unit}
                      </small>
                    </button>
                  ))}
                </div>
              </>
            )}

            {needsTarget && canEdit && (
              <>
                <h2 className={needsSource ? 'section-label' : ''}>{mode === 'transfer' ? 'Nach' : 'Lagerort'}</h2>
                {targetChips.length > 0 && (
                  <div className="chip-row" style={{ marginBottom: '0.6rem' }}>
                    {targetChips.map((l) => (
                      <button
                        type="button"
                        key={l.id}
                        className={`chip ${l.id === targetId ? 'selected' : ''}`}
                        onClick={() => setTargetId(l.id)}
                      >
                        {l.site_code} / {l.name}
                      </button>
                    ))}
                  </div>
                )}
                <select
                  className="wide"
                  aria-label="Ziel-Lagerort"
                  value={targetId ?? ''}
                  onChange={(e) => setTargetId(e.target.value ? Number(e.target.value) : null)}
                >
                  <option value="">{targetChips.length > 0 ? 'Anderer Lagerort …' : 'Lagerort wählen …'}</option>
                  {targetOptions.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.site_code} / {l.name}
                    </option>
                  ))}
                </select>
              </>
            )}

            {canEdit ? (
              <>
                <div className="stepper">
                  <button
                    type="button"
                    aria-label="Menge verringern"
                    disabled={quantity <= 1}
                    onClick={() => {
                      setTouched(true);
                      setQuantity((q) => Math.max(1, q - 1));
                    }}
                  >
                    −
                  </button>
                  <input
                    type="number"
                    inputMode="numeric"
                    aria-label="Menge"
                    min={1}
                    max={limit}
                    value={quantity}
                    onChange={(e) => {
                      setTouched(true);
                      setQuantity(Math.max(0, Math.floor(Number(e.target.value) || 0)));
                    }}
                    onFocus={(e) => e.target.select()}
                  />
                  <button
                    type="button"
                    aria-label="Menge erhöhen"
                    disabled={quantity >= limit}
                    onClick={() => {
                      setTouched(true);
                      setQuantity((q) => Math.min(limit, q + 1));
                    }}
                  >
                    +
                  </button>
                </div>
                <div className="chip-row center">
                  {/* Schnelltasten addieren auf die aktuelle Menge (bei Entnahme höchstens bis zum Bestand) */}
                  {[1, 2, 5, 10].map((n) => (
                    <button
                      type="button"
                      key={n}
                      className="chip"
                      aria-label={`Menge um ${n} erhöhen`}
                      disabled={base + n > limit}
                      onClick={() => {
                        setTouched(true);
                        setQuantity(Math.min(limit, base + n));
                      }}
                    >
                      +{n}
                    </button>
                  ))}
                </div>

                {showReference ? (
                  <label style={{ marginTop: '1.1rem' }}>
                    Referenz (Ticket, Lieferschein …)
                    <input value={reference} onChange={(e) => setReference(e.target.value)} maxLength={120} autoFocus />
                  </label>
                ) : (
                  <p className="center muted" style={{ margin: '1rem 0 0' }}>
                    <button type="button" className="btn btn-ghost" onClick={() => setShowReference(true)}>
                      Referenz hinzufügen
                    </button>
                  </p>
                )}

                {needsSource && quantity > available && (
                  <div className="alert alert-error">
                    Am gewählten Lagerort sind nur {available} {unit} vorhanden.
                  </div>
                )}
                <ErrorBox error={book.error} />

                <div className="modal-actions">
                  <button type="submit" className="btn btn-primary btn-lg" disabled={!valid || book.isPending}>
                    {book.isPending ? 'Wird gebucht …' : `${quantity} ${unit} ${modeInfo.verb}`}
                  </button>
                </div>
              </>
            ) : (
              <div className="alert alert-info" style={{ marginTop: '1.25rem' }}>
                Mit der Rolle „Leser“ kannst du Bestände ansehen, aber nichts buchen.
              </div>
            )}
          </form>
        )}
      </Modal>
    </div>
  );
}

export default function QuickBookPage() {
  const { user, canEdit } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const inputRef = useRef<HTMLInputElement>(null);

  const modeParam = searchParams.get('m');
  const mode: MovementType = modeParam === 'in' || modeParam === 'transfer' ? modeParam : 'out';
  const modeInfo = MODES.find((m) => m.value === mode)!;

  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [selection, setSelection] = useState<Selection | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [scanning, setScanning] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  function setMode(next: MovementType) {
    const params = new URLSearchParams(searchParams);
    if (next === 'out') {
      params.delete('m');
    } else {
      params.set('m', next);
    }
    setSearchParams(params, { replace: true });
  }

  useEffect(() => {
    const timer = window.setTimeout(() => setQ(search.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  // Rückmeldung nach der Buchung blendet sich von selbst aus
  useEffect(() => {
    if (!done) {
      return;
    }
    const timer = window.setTimeout(() => setDone(null), done.undone ? 3000 : 9000);
    return () => window.clearTimeout(timer);
  }, [done]);

  /** Gescannten oder verlinkten Code auflösen: exakte Artikelnummer öffnet das Blatt sofort. */
  async function openByCode(code: string) {
    setNotice(null);
    try {
      const result = await api<Page<Article>>('/articles', { params: { q: code, page_size: 20 } });
      const wanted = code.toLowerCase();
      const hit =
        result.items.find((a) => a.article_number.toLowerCase() === wanted) ??
        result.items.find((a) => a.serial_number?.toLowerCase() === wanted) ??
        (result.items.length === 1 ? result.items[0] : undefined);
      if (hit) {
        setSelection(hit);
      } else {
        // Kein eindeutiger Treffer: als Suche übernehmen
        setSearch(code);
        setQ(code);
        setNotice(result.items.length === 0 ? `Zu „${code}“ wurde kein Artikel gefunden.` : null);
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Der Artikel konnte nicht geladen werden.');
    }
  }

  // Aufruf über ein gescanntes Etikett (/s/<Nummer> → /entnahme?code=<Nummer>)
  const codeParam = searchParams.get('code');
  useEffect(() => {
    if (!codeParam) {
      return;
    }
    const params = new URLSearchParams(searchParams);
    params.delete('code');
    setSearchParams(params, { replace: true });
    void openByCode(codeParam);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [codeParam]);

  const results = useQuery({
    queryKey: ['articles', 'quick', q],
    queryFn: () => api<Page<Article>>('/articles', { params: { q, page_size: 20 } }),
    enabled: q.length > 0,
    placeholderData: (previous) => previous,
  });

  // "Zuletzt gebucht": die eigenen letzten Buchungen dieser Art, je Artikel einmal
  const recent = useQuery({
    queryKey: ['movements', 'mine', user?.username, mode],
    queryFn: () => api<Page<Movement>>('/movements', { params: { type: mode, username: user?.username, page_size: 30 } }),
  });
  const recentArticles = useMemo(() => {
    const seen = new Set<number>();
    const list: Selection[] = [];
    for (const m of recent.data?.items ?? []) {
      if (!seen.has(m.article_id)) {
        seen.add(m.article_id);
        list.push({ id: m.article_id, article_number: m.article_number, name: m.article_name });
      }
    }
    return list.slice(0, 8);
  }, [recent.data]);

  // Rückgängig = Gegenbuchung; die Historie bleibt vollständig
  const undo = useMutation({
    mutationFn: (d: Done) => {
      const m = d.movement;
      const reverse: Record<MovementType, object> = {
        out: { type: 'in', target_location_id: d.sourceId },
        in: { type: 'out', source_location_id: d.targetId },
        transfer: { type: 'transfer', source_location_id: d.targetId, target_location_id: d.sourceId },
      };
      return api<Movement>('/movements', {
        method: 'POST',
        body: { ...reverse[m.type], article_id: m.article_id, quantity: m.quantity, reference: `Storno Buchung #${m.id}` },
      });
    },
    onSuccess: (_movement, d) => {
      invalidateStock(queryClient);
      setDone({ ...d, undone: true });
    },
  });

  const items = q.length > 0 ? (results.data?.items ?? []) : [];

  // Enter (auch von Barcode-Scannern, die wie eine Tastatur tippen):
  // exakte Artikelnummer oder einziger Treffer wird direkt geöffnet
  function onSearchSubmit(event: FormEvent) {
    event.preventDefault();
    const term = search.trim();
    if (term) {
      void openByCode(term);
    }
  }

  function closeSheet() {
    setSelection(null);
    inputRef.current?.focus();
  }

  const doneText = done
    ? done.undone
      ? 'Buchung rückgängig gemacht.'
      : `${done.movement.quantity} ${done.movement.unit} ${done.movement.article_name} ${MODES.find((m) => m.value === done.movement.type)!.done}.`
    : '';

  return (
    <div className="withdraw">
      <h1>{modeInfo.label}</h1>

      <div className="segmented" role="tablist" aria-label="Art der Buchung">
        {MODES.map((m) => (
          <button
            type="button"
            role="tab"
            key={m.value}
            aria-selected={m.value === mode}
            className={m.value === mode ? 'active' : ''}
            onClick={() => setMode(m.value)}
          >
            {m.label}
          </button>
        ))}
      </div>

      <form className="search-hero" onSubmit={onSearchSubmit} role="search">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.500-3.500" />
        </svg>
        <input
          ref={inputRef}
          type="search"
          enterKeyHint="search"
          autoFocus
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          placeholder="Artikelnummer, Bezeichnung, Seriennummer"
          aria-label="Artikel suchen"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setNotice(null);
          }}
        />
        <button type="button" className="scan-button" aria-label="Etikett mit der Kamera scannen" onClick={() => setScanning(true)}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2M8 9v6M11 9v6M14 9v6M17 9v6" />
          </svg>
        </button>
      </form>

      {notice && <div className="alert alert-info">{notice}</div>}
      {!canEdit && <div className="alert alert-info">Mit der Rolle „Leser“ kannst du Bestände ansehen, aber nichts buchen.</div>}
      <ErrorBox error={results.error ?? undo.error} />

      {q.length > 0 && (
        <ul className="result-list" aria-label="Suchergebnisse">
          {items.map((a) => (
            <li key={a.id}>
              <button type="button" className="result-item" onClick={() => setSelection(a)}>
                <span className="result-main">
                  <strong>{a.name}</strong>
                  <span>
                    {a.article_number} · {a.category_name}
                    {a.manufacturer_name ? ` · ${a.manufacturer_name}` : ''}
                  </span>
                </span>
                <span className={`result-stock ${a.total_stock === 0 ? 'empty' : ''}`}>
                  {a.total_stock}
                  <small>{a.unit}</small>
                </span>
              </button>
            </li>
          ))}
          {results.isSuccess && items.length === 0 && (
            <li className="result-item muted" style={{ cursor: 'default' }}>
              Kein Artikel gefunden.
            </li>
          )}
        </ul>
      )}

      {q.length === 0 && recentArticles.length > 0 && (
        <>
          <h2 className="section-label">Zuletzt {modeInfo.done}</h2>
          <ul className="result-list">
            {recentArticles.map((a) => (
              <li key={a.id}>
                <button type="button" className="result-item" onClick={() => setSelection(a)}>
                  <span className="result-main">
                    <strong>{a.name}</strong>
                    <span>{a.article_number}</span>
                  </span>
                  <span className="muted" aria-hidden="true">
                    ›
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      {scanning && (
        <Scanner
          onClose={() => setScanning(false)}
          onResult={(code) => {
            setScanning(false);
            void openByCode(code);
          }}
        />
      )}

      {selection && (
        <BookingSheet
          key={`${selection.id}-${mode}`}
          selection={selection}
          mode={mode}
          onModeChange={setMode}
          onClose={closeSheet}
          onDone={(d) => {
            setDone(d);
            setSearch('');
            setQ('');
            closeSheet();
          }}
        />
      )}

      {done && (
        <div className="toast" role="status">
          <span>{doneText}</span>
          {!done.undone && (
            <button type="button" className="btn" disabled={undo.isPending} onClick={() => undo.mutate(done)}>
              Rückgängig
            </button>
          )}
        </div>
      )}
    </div>
  );
}
