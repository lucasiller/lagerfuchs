// Kleine, wiederverwendbare Bausteine der Oberfläche.
import type { ReactNode } from 'react';
import { MOVEMENT_LABELS, type MovementType } from '../api/types';

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' });
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) {
    return null;
  }
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="alert alert-error" role="alert">
      {message}
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <header>
          <h2>{title}</h2>
          <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Schließen">
            ✕
          </button>
        </header>
        {children}
      </div>
    </div>
  );
}

export function Pager({
  page,
  pageSize,
  total,
  onChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onChange: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="pager">
      <span>
        {total} Einträge · Seite {page} von {pages}
      </span>
      <button type="button" className="btn" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        Zurück
      </button>
      <button type="button" className="btn" disabled={page >= pages} onClick={() => onChange(page + 1)}>
        Weiter
      </button>
    </div>
  );
}

export function MovementBadge({ type }: { type: MovementType }) {
  return <span className={`badge badge-${type}`}>{MOVEMENT_LABELS[type]}</span>;
}
