// Etiketten mit QR-Code für die Boxen und Fächer im Lager.
// Der QR-Code enthält die Adresse https://<Lagerfuchs>/s/<Artikelnummer>: Mit der Handykamera
// gescannt, öffnet er Lagerfuchs direkt mit diesem Artikel; in der App erkennt ihn der Scanner.
//
// Zwei Wege zum Etikett:
//   - Druck aus dem Browser (A4-Bögen, Etikettendrucker)
//   - Datei für Brother P-touch Editor: fertiges Etikett (.lbx) oder Datenliste (.csv)
import { useMutation, useQuery } from '@tanstack/react-query';
import QRCode from 'qrcode';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, download } from '../api/client';
import type { Article, Page } from '../api/types';
import { ErrorBox } from '../components/ui';
import { useAppSettings, useCategories } from '../hooks/useMasterData';

interface LabelFormat {
  id: string;
  name: string;
  /** Seitenformat für @page */
  page: string;
  /** Etiketten je Blatt (0 = ein Etikett je Seite) */
  columns: number;
  width: string;
  height: string;
}

export const LABEL_FORMATS: LabelFormat[] = [
  { id: 'a4-3x8', name: 'A4-Bogen, 3 × 8 Etiketten (70 × 37 mm)', page: 'A4', columns: 3, width: '70mm', height: '37mm' },
  { id: 'a4-2x7', name: 'A4-Bogen, 2 × 7 Etiketten (99,1 × 38,1 mm)', page: 'A4', columns: 2, width: '99.1mm', height: '38.1mm' },
  { id: 'roll-62x29', name: 'Etikettendrucker, 62 × 29 mm', page: '62mm 29mm', columns: 0, width: '62mm', height: '29mm' },
  { id: 'roll-50x25', name: 'Etikettendrucker, 50 × 25 mm', page: '50mm 25mm', columns: 0, width: '50mm', height: '25mm' },
];

function Label({ article, baseUrl }: { article: Article; baseUrl: string }) {
  const [qr, setQr] = useState('');
  const target = `${baseUrl.replace(/\/+$/, '')}/s/${encodeURIComponent(article.article_number)}`;

  useEffect(() => {
    let active = true;
    QRCode.toDataURL(target, { margin: 0, width: 240, errorCorrectionLevel: 'M' })
      .then((url) => active && setQr(url))
      .catch(() => active && setQr(''));
    return () => {
      active = false;
    };
  }, [target]);

  return (
    <div className="label">
      {qr && <img src={qr} alt="" />}
      <div className="label-text">
        <strong>{article.article_number}</strong>
        <span className="label-name">{article.name}</span>
        <span className="label-meta">
          {article.cable_length_m !== null ? `${String(article.cable_length_m).replace('.', ',')} m · ` : ''}
          {article.category_name}
        </span>
      </div>
    </div>
  );
}

export default function LabelsPage() {
  const [search, setSearch] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [copies, setCopies] = useState(1);

  // Format, QR-Adresse und Bandbreite kommen aus den zentralen Einstellungen;
  // das Format lässt sich hier für den einzelnen Druck umstellen.
  const settings = useAppSettings();
  const [formatOverride, setFormatOverride] = useState<string | null>(null);
  const formatId = formatOverride ?? settings.data?.label_format ?? LABEL_FORMATS[0].id;
  const format = LABEL_FORMATS.find((f) => f.id === formatId) ?? LABEL_FORMATS[0];
  const baseUrl = settings.data?.label_base_url || window.location.origin;
  const tape = settings.data?.ptouch_tape_mm ?? 24;

  const categories = useCategories();
  const params = { q: search.trim(), category_id: categoryId, page_size: 500 };
  const articles = useQuery({
    queryKey: ['articles', 'labels', params],
    queryFn: () => api<Page<Article>>('/articles', { params }),
    placeholderData: (previous) => previous,
  });
  const items = articles.data?.items ?? [];

  // Auswahl bleibt über Suchen und Filter hinweg erhalten
  const [chosen, setChosen] = useState<Map<number, Article>>(new Map());
  function toggle(article: Article) {
    setChosen((previous) => {
      const next = new Map(previous);
      if (!next.delete(article.id)) {
        next.set(article.id, article);
      }
      return next;
    });
  }
  function selectAll(on: boolean) {
    setChosen((previous) => {
      const next = new Map(previous);
      for (const a of items) {
        if (on) {
          next.set(a.id, a);
        } else {
          next.delete(a.id);
        }
      }
      return next;
    });
  }

  const labels = useMemo(() => {
    const list: Article[] = [];
    for (const article of [...chosen.values()].sort((a, b) => a.article_number.localeCompare(b.article_number))) {
      for (let i = 0; i < copies; i += 1) {
        list.push(article);
      }
    }
    return list;
  }, [chosen, copies]);

  // Dateien für P-touch Editor
  const ptouch = useMutation({
    mutationFn: (fileFormat: 'lbx' | 'csv') =>
      download('/labels/ptouch', {
        article_ids: [...chosen.keys()],
        format: fileFormat,
        base_url: window.location.origin,
      }),
  });

  const allVisibleSelected = items.length > 0 && items.every((a) => chosen.has(a.id));
  const count = chosen.size;

  return (
    <>
      {/* Seitenformat für den Druck – abhängig vom gewählten Etikett */}
      <style>{`
        @page { size: ${format.page}; margin: 0; }
        .label-sheet { --label-w: ${format.width}; --label-h: ${format.height}; --label-cols: ${format.columns || 1}; }
      `}</style>

      <div className="no-print">
        <h1>Etiketten</h1>
        <p className="lead">
          Etiketten für Boxen und Fächer: Der QR-Code öffnet den Artikel direkt in der Schnellbuchung.
        </p>

        <div className="card filters">
          <input type="search" placeholder="Artikel suchen …" value={search} onChange={(e) => setSearch(e.target.value)} />
          <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} aria-label="Kategorie">
            <option value="">Alle Kategorien</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <label className="check">
            <input type="checkbox" checked={allVisibleSelected} onChange={(e) => selectAll(e.target.checked)} />
            alle {items.length} angezeigten auswählen
          </label>
        </div>

        <ErrorBox error={articles.error} />

        <div className="card">
          <table className="clickable">
            <thead>
              <tr>
                <th aria-label="Auswahl" />
                <th>Artikelnummer</th>
                <th>Bezeichnung</th>
                <th>Kategorie</th>
              </tr>
            </thead>
            <tbody>
              {items.map((a) => (
                <tr key={a.id} onClick={() => toggle(a)}>
                  <td>
                    <input type="checkbox" checked={chosen.has(a.id)} readOnly aria-label={`${a.article_number} auswählen`} />
                  </td>
                  <td>{a.article_number}</td>
                  <td>{a.name}</td>
                  <td>{a.category_name}</td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr>
                  <td colSpan={4} className="muted">
                    Keine Artikel gefunden.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Druck-Menü: bleibt am unteren Rand sichtbar, sobald etwas ausgewählt ist */}
        <div className={`card print-menu ${count > 0 ? 'active' : ''}`}>
          <div className="print-menu-head">
            <strong>{count === 0 ? 'Noch nichts ausgewählt' : `${count} Artikel ausgewählt`}</strong>
            <span className="muted">
              QR-Code führt zu {baseUrl}/s/… · <Link to="/einstellungen/etiketten">ändern</Link>
            </span>
          </div>

          <div className="print-options">
            <div className="print-option">
              <h2>Drucker am PC</h2>
              <div className="filters">
                <select value={formatId} onChange={(e) => setFormatOverride(e.target.value)} aria-label="Format">
                  {LABEL_FORMATS.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
                <label className="check">
                  Anzahl
                  <input
                    type="number"
                    min={1}
                    max={50}
                    value={copies}
                    style={{ width: '4.5rem' }}
                    onChange={(e) => setCopies(Math.min(50, Math.max(1, Number(e.target.value) || 1)))}
                  />
                </label>
                <button type="button" className="btn btn-primary" disabled={count === 0} onClick={() => window.print()}>
                  Drucken
                </button>
              </div>
              <p className="muted">Im Druckdialog Skalierung 100 % und „Ränder: keine“ wählen.</p>
            </div>

            <div className="print-option">
              <h2>Brother P-touch ({tape} mm Band)</h2>
              <div className="filters">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={count === 0 || ptouch.isPending}
                  onClick={() => ptouch.mutate('lbx')}
                >
                  {count > 1 ? 'Etiketten für P-touch Editor (.zip)' : 'Etikett für P-touch Editor (.lbx)'}
                </button>
                <button type="button" className="btn" disabled={count === 0 || ptouch.isPending} onClick={() => ptouch.mutate('csv')}>
                  Datenliste (.csv)
                </button>
              </div>
              <p className="muted">
                Jede .lbx-Datei ist ein fertiges Etikett mit QR-Code, Artikelnummer und Bezeichnung – in P-touch Editor
                öffnen und drucken. Die Datenliste dient dem Seriendruck über die Datenbankfunktion des Editors.
              </p>
              <ErrorBox error={ptouch.error} />
            </div>
          </div>
        </div>

        {labels.length > 0 && <h2 className="section-label">Vorschau (Browserdruck)</h2>}
      </div>

      <div className={`label-sheet ${format.columns === 0 ? 'label-roll' : ''}`}>
        {labels.map((article, index) => (
          // eslint-disable-next-line react/no-array-index-key
          <Label key={`${article.id}-${index}`} article={article} baseUrl={baseUrl} />
        ))}
      </div>
    </>
  );
}
