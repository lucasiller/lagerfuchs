import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';
import { api } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox } from '../components/ui';
import { useCategories, useManufacturers, useSites, useStorageLocations } from '../hooks/useMasterData';

interface Row {
  id: number;
  label: string;
  is_active?: boolean;
  /** Endgültig löschbar (Server prüft trotzdem) */
  deletable?: boolean;
  /** Kurzer Hinweis, warum nicht gelöscht werden kann – z. B. „3 Artikel“ */
  usage?: string;
  usageTitle?: string;
  /** Rückfrage vor dem Löschen, falls mehr gelöscht wird als der Eintrag selbst */
  confirmText?: string;
}

/** Zeilenangaben fürs Löschen aus den Nutzungszahlen des Servers. */
function deleteInfo(articleCount: number, hasHistory = false): Pick<Row, 'deletable' | 'usage' | 'usageTitle'> {
  if (articleCount > 0) {
    return { deletable: false, usage: `${articleCount} Artikel`, usageTitle: 'Löschen erst, wenn hier keine Artikel mehr sind' };
  }
  if (hasHistory) {
    return {
      deletable: false,
      usage: 'mit Buchungen',
      usageTitle: 'Die Buchungshistorie verweist hierauf – deaktivieren statt löschen',
    };
  }
  return { deletable: true };
}

interface FieldDef {
  key: string;
  label: string;
  /** Auswahlfeld statt Texteingabe */
  options?: { value: number; label: string }[];
}

/** Liste mit Anlage-Formular, Aktiv/Inaktiv-Umschalter und – wo erlaubt – Löschen. */
function MasterDataSection({
  title,
  endpoint,
  queryKey,
  rows,
  fields,
  hint,
  alsoRefresh = [],
}: {
  title: string;
  endpoint: string;
  queryKey: string;
  rows: Row[];
  fields: FieldDef[];
  hint?: ReactNode;
  /** Weitere Listen, die nach dem Löschen neu geladen werden (Standort löscht seine Lagerorte mit) */
  alsoRefresh?: string[];
}) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>({});

  const refresh = () => queryClient.invalidateQueries({ queryKey: [queryKey] });

  const create = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {};
      for (const f of fields) {
        const value = (values[f.key] ?? '').trim();
        body[f.key] = f.options ? Number(value) : value;
      }
      return api<unknown>(endpoint, { method: 'POST', body });
    },
    onSuccess: () => {
      setValues({});
      void refresh();
    },
  });
  const toggle = useMutation({
    mutationFn: (row: Row) => api<unknown>(`${endpoint}/${row.id}`, { method: 'PATCH', body: { is_active: !row.is_active } }),
    onSuccess: () => void refresh(),
  });
  const remove = useMutation({
    mutationFn: (row: Row) => api<unknown>(`${endpoint}/${row.id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void refresh();
      for (const key of alsoRefresh) {
        void queryClient.invalidateQueries({ queryKey: [key] });
      }
    },
  });

  function confirmDelete(row: Row) {
    if (window.confirm(row.confirmText ?? `„${row.label}“ endgültig löschen?`)) {
      remove.mutate(row);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  return (
    <section className="card">
      <h2>{title}</h2>
      {hint}
      <form className="filters inline" onSubmit={onSubmit}>
        {fields.map((f) =>
          f.options ? (
            <select
              key={f.key}
              value={values[f.key] ?? ''}
              onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
              aria-label={f.label}
              required
            >
              <option value="">{f.label} wählen</option>
              {f.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          ) : (
            <input
              key={f.key}
              placeholder={f.label}
              value={values[f.key] ?? ''}
              onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
              required
            />
          ),
        )}
        <button type="submit" className="btn btn-primary" disabled={create.isPending}>
          Hinzufügen
        </button>
      </form>
      <ErrorBox error={create.error ?? toggle.error ?? remove.error} />
      <ul className="plain-list">
        {rows.map((row) => (
          <li key={row.id} className={row.is_active === false ? 'inactive' : ''}>
            <span>{row.label}</span>
            <span className="row-actions">
              {row.usage && (
                <span className="muted" title={row.usageTitle}>
                  {row.usage}
                </span>
              )}
              {row.is_active !== undefined && (
                <button type="button" className="btn btn-ghost" onClick={() => toggle.mutate(row)}>
                  {row.is_active ? 'Deaktivieren' : 'Reaktivieren'}
                </button>
              )}
              {row.deletable && (
                <button
                  type="button"
                  className="btn btn-ghost btn-danger"
                  onClick={() => confirmDelete(row)}
                  disabled={remove.isPending}
                >
                  Löschen
                </button>
              )}
            </span>
          </li>
        ))}
        {rows.length === 0 && <li className="muted">Noch keine Einträge.</li>}
      </ul>
    </section>
  );
}

export default function MasterDataPage() {
  const { canEdit, isAdmin, canAdminAt } = useAuth();
  const sites = useSites(true);
  const locations = useStorageLocations(true);
  const categories = useCategories(true);
  const manufacturers = useManufacturers();
  // Lagerorte verwaltet, wer am Standort die Stufe „administrativ“ hat
  const adminSites = (sites.data ?? []).filter((s) => s.is_active && canAdminAt(s.id));
  const locationRows = (locations.data ?? []).filter((l) => canAdminAt(l.site_id));

  return (
    <>
      <h1>Stammdaten</h1>
      <p className="muted">
        Stammdaten werden deaktiviert statt gelöscht – so bleibt die Historie nachvollziehbar. Löschen geht nur,
        solange nichts darauf verweist: Kategorien ohne Artikel (auch ohne deaktivierte), Lagerorte und Standorte
        ohne Bestand und ohne Buchungen.
      </p>
      <div className="grid grid-2">
        {isAdmin && (
        <MasterDataSection
          title="Standorte"
          endpoint="/sites"
          queryKey="sites"
          rows={(sites.data ?? []).map((s) => ({
            id: s.id,
            label: `${s.code} – ${s.name}`,
            is_active: s.is_active,
            ...deleteInfo(s.article_count, s.has_history),
            confirmText: `Standort „${s.code} – ${s.name}“ endgültig löschen? Seine Lagerorte und Berechtigungsregeln werden mit gelöscht.`,
          }))}
          alsoRefresh={['storage-locations', 'access-rules']}
          fields={[
            { key: 'code', label: 'Kürzel (z. B. RZ1)' },
            { key: 'name', label: 'Name' },
          ]}
        />
        )}
        {adminSites.length > 0 && (
        <MasterDataSection
          title="Lagerorte"
          endpoint="/storage-locations"
          queryKey="storage-locations"
          rows={locationRows.map((l) => ({
            id: l.id,
            label: `${l.site_code} / ${l.name}`,
            is_active: l.is_active,
            ...deleteInfo(l.article_count, l.has_history),
          }))}
          fields={[
            {
              key: 'site_id',
              label: 'Standort',
              options: adminSites.map((s) => ({ value: s.id, label: s.code })),
            },
            { key: 'name', label: 'Name (z. B. Schrank 3)' },
          ]}
        />
        )}
        {canEdit && (
        <MasterDataSection
          title="Kategorien"
          endpoint="/categories"
          queryKey="categories"
          rows={(categories.data ?? []).map((c) => ({
            id: c.id,
            label: c.name,
            is_active: c.is_active,
            ...deleteInfo(c.article_count),
          }))}
          fields={[{ key: 'name', label: 'Name' }]}
        />
        )}
        {canEdit && (
        <MasterDataSection
          title="Hersteller"
          endpoint="/manufacturers"
          queryKey="manufacturers"
          rows={(manufacturers.data ?? []).map((m) => ({ id: m.id, label: m.name }))}
          fields={[{ key: 'name', label: 'Name' }]}
        />
        )}
      </div>
    </>
  );
}
