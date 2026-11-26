// Import und Export als CSV (öffnet sich direkt in Excel).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { api } from '../api/client';
import type { ImportMessage, ImportReport } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox } from '../components/ui';

/** Datei als Text lesen. Excel speichert "CSV (Trennzeichen-getrennt)" in Windows-1252 –
 *  schlägt die UTF-8-Dekodierung fehl, wird deshalb so gelesen, damit Umlaute stimmen. */
async function readCsv(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    return new TextDecoder('windows-1252').decode(buffer);
  }
}

function Messages({ title, items, kind }: { title: string; items: ImportMessage[]; kind: 'error' | 'info' }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <>
      <h3>{title}</h3>
      <table>
        <thead>
          <tr>
            <th>Zeile</th>
            <th>Artikelnummer</th>
            <th>Meldung</th>
          </tr>
        </thead>
        <tbody>
          {items.map((m) => (
            <tr key={`${m.line}-${m.message}`}>
              <td>{m.line}</td>
              <td>{m.article_number ?? '–'}</td>
              <td className={kind === 'error' ? 'warn' : ''}>{m.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function ImportCard() {
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState('');
  const [content, setContent] = useState('');
  const [report, setReport] = useState<ImportReport | null>(null);

  const run = useMutation({
    mutationFn: (vars: { content: string; dryRun: boolean }) =>
      api<ImportReport>('/import/articles', { method: 'POST', body: { content: vars.content, dry_run: vars.dryRun } }),
    onSuccess: (result) => {
      setReport(result);
      if (result.committed) {
        for (const key of ['articles', 'article', 'movements', 'dashboard', 'categories', 'manufacturers']) {
          void queryClient.invalidateQueries({ queryKey: [key] });
        }
      }
    },
  });

  async function onFile(file: File | undefined) {
    setReport(null);
    run.reset();
    if (!file) {
      setFileName('');
      setContent('');
      return;
    }
    const text = await readCsv(file);
    setFileName(file.name);
    setContent(text);
    // Sofort prüfen – gespeichert wird dabei nichts
    run.mutate({ content: text, dryRun: true });
  }

  function reset() {
    setFileName('');
    setContent('');
    setReport(null);
    run.reset();
    if (fileRef.current) {
      fileRef.current.value = '';
    }
  }

  const ok = report !== null && report.errors.length === 0 && report.rows > 0;

  return (
    <section className="card">
      <h2>Import</h2>
      <p>
        Artikel und Erstbestände aus einer CSV-Datei einlesen. Die Datei wird zuerst nur geprüft; gespeichert wird
        erst nach deiner Bestätigung – und nur, wenn sie fehlerfrei ist.
      </p>
      <ul className="hints">
        <li>Schlüssel ist die Artikelnummer: unbekannte Nummern werden angelegt, bekannte geändert.</li>
        <li>Fehlende Kategorien und Hersteller werden angelegt; Standort und Lagerort müssen existieren.</li>
        <li>„Bestand“ wird nur gebucht, wo der Artikel noch keinen Bestand hat – vorhandene Bestände bleiben.</li>
      </ul>
      <div className="filters">
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv"
          aria-label="CSV-Datei auswählen"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
        <a className="btn" href="/api/v1/export/template.csv" download>
          Vorlage herunterladen
        </a>
      </div>

      {run.isPending && <p className="muted">{report?.dry_run === false ? 'Import läuft …' : 'Datei wird geprüft …'}</p>}
      <ErrorBox error={run.error} />

      {report && (
        <>
          <div className={`alert ${report.committed ? 'alert-success' : ok ? 'alert-info' : 'alert-error'}`}>
            {report.committed
              ? `Import abgeschlossen: ${fileName}`
              : ok
                ? `Prüfung erfolgreich: ${fileName} kann importiert werden.`
                : report.rows === 0
                  ? 'Die Datei enthält keine Datenzeilen.'
                  : `${report.errors.length} Fehler – es wurde nichts gespeichert. Bitte Datei korrigieren und erneut wählen.`}
          </div>
          <div className="grid grid-3">
            <div className="stat">
              <span className="stat-value">{report.created}</span>
              <span className="stat-label">neue Artikel</span>
            </div>
            <div className="stat">
              <span className="stat-value">{report.updated}</span>
              <span className="stat-label">geänderte Artikel ({report.unchanged} unverändert)</span>
            </div>
            <div className="stat">
              <span className="stat-value">{report.stock_booked}</span>
              <span className="stat-label">Erstbestände gebucht</span>
            </div>
          </div>
          {(report.new_categories.length > 0 || report.new_manufacturers.length > 0) && (
            <p className="muted">
              {report.new_categories.length > 0 && `Neue Kategorien: ${report.new_categories.join(', ')}. `}
              {report.new_manufacturers.length > 0 && `Neue Hersteller: ${report.new_manufacturers.join(', ')}.`}
            </p>
          )}
          <Messages title="Fehler" items={report.errors} kind="error" />
          <Messages title="Hinweise" items={report.warnings} kind="info" />

          <div className="modal-actions">
            {!report.committed && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={!ok || run.isPending}
                onClick={() => run.mutate({ content, dryRun: false })}
              >
                Jetzt importieren
              </button>
            )}
            <button type="button" className="btn" onClick={reset}>
              {report.committed ? 'Weitere Datei' : 'Abbrechen'}
            </button>
          </div>
        </>
      )}
    </section>
  );
}

export default function DataPage() {
  const { canEdit } = useAuth();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const range = new URLSearchParams();
  if (from) {
    range.set('date_from', from);
  }
  if (to) {
    range.set('date_to', to);
  }

  return (
    <>
      <h1>Import und Export</h1>
      <p className="lead">CSV-Dateien mit Semikolon als Trennzeichen – sie lassen sich direkt in Excel öffnen.</p>

      <section className="card">
        <h2>Export</h2>
        <div className="export-row">
          <div>
            <strong>Artikel und Bestände</strong>
            <p className="muted">Eine Zeile je Artikel und Lagerort. Die Datei kann unverändert wieder importiert werden.</p>
          </div>
          <a className="btn btn-primary" href="/api/v1/export/articles.csv" download>
            Herunterladen
          </a>
        </div>
        <div className="export-row">
          <div>
            <strong>Lagerbewegungen</strong>
            <p className="muted">Alle Buchungen mit Benutzer und Zeitpunkt, optional für einen Zeitraum.</p>
            <div className="filters inline">
              <label>
                von
                <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
              </label>
              <label>
                bis
                <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
              </label>
            </div>
          </div>
          <a className="btn btn-primary" href={`/api/v1/export/movements.csv${range.size > 0 ? `?${range.toString()}` : ''}`} download>
            Herunterladen
          </a>
        </div>
      </section>

      {canEdit ? (
        <ImportCard />
      ) : (
        <div className="alert alert-info">Der Import ist Lagerverwaltern und Administratoren vorbehalten.</div>
      )}
    </>
  );
}
