import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type { Article, ArticleDetail, Page } from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { ErrorBox, Modal, Pager } from '../components/ui';
import { useCategories, useManufacturers, useSites, useStorageLocations } from '../hooks/useMasterData';

const PAGE_SIZE = 25;

interface FormState {
  article_number: string;
  name: string;
  category_id: string;
  manufacturer_id: string;
  description: string;
  serial_number: string;
  cable_length_m: string;
  unit: string;
  min_stock: string;
  notes: string;
  initial_stock: string;
  storage_location_id: string;
}

const EMPTY_FORM: FormState = {
  article_number: '',
  name: '',
  category_id: '',
  manufacturer_id: '',
  description: '',
  serial_number: '',
  cable_length_m: '',
  unit: 'Stk',
  min_stock: '0',
  notes: '',
  initial_stock: '0',
  storage_location_id: '',
};

function toForm(article: Article): FormState {
  return {
    ...EMPTY_FORM,
    article_number: article.article_number,
    name: article.name,
    category_id: String(article.category_id),
    manufacturer_id: article.manufacturer_id ? String(article.manufacturer_id) : '',
    description: article.description ?? '',
    serial_number: article.serial_number ?? '',
    cable_length_m: article.cable_length_m !== null ? String(article.cable_length_m) : '',
    unit: article.unit,
    min_stock: String(article.min_stock),
    notes: article.notes ?? '',
  };
}

function toPayload(form: FormState, isNew: boolean): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    article_number: form.article_number.trim(),
    name: form.name.trim(),
    category_id: Number(form.category_id),
    manufacturer_id: form.manufacturer_id ? Number(form.manufacturer_id) : null,
    description: form.description.trim() || null,
    serial_number: form.serial_number.trim() || null,
    cable_length_m: form.cable_length_m ? Number(form.cable_length_m.replace(',', '.')) : null,
    unit: form.unit.trim() || 'Stk',
    min_stock: Number(form.min_stock) || 0,
    notes: form.notes.trim() || null,
  };
  if (isNew) {
    payload.initial_stock = Number(form.initial_stock) || 0;
    payload.storage_location_id = form.storage_location_id ? Number(form.storage_location_id) : null;
  }
  return payload;
}

/** Formular zum Anlegen (article = null) oder Bearbeiten eines Artikels. */
function ArticleDialog({ article, onClose }: { article: Article | null; onClose: () => void }) {
  const { canEdit, isAdmin } = useAuth();
  const queryClient = useQueryClient();
  const isNew = article === null;
  const [form, setForm] = useState<FormState>(article ? toForm(article) : EMPTY_FORM);

  const categories = useCategories();
  const manufacturers = useManufacturers();
  const locations = useStorageLocations();
  const detail = useQuery({
    queryKey: ['article', article?.id],
    queryFn: () => api<ArticleDetail>(`/articles/${article!.id}`),
    enabled: !isNew,
  });

  function done() {
    void queryClient.invalidateQueries({ queryKey: ['articles'] });
    void queryClient.invalidateQueries({ queryKey: ['article'] });
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    onClose();
  }

  const save = useMutation({
    mutationFn: () =>
      isNew
        ? api<ArticleDetail>('/articles', { method: 'POST', body: toPayload(form, true) })
        : api<ArticleDetail>(`/articles/${article.id}`, { method: 'PATCH', body: toPayload(form, false) }),
    onSuccess: done,
  });
  const toggleActive = useMutation({
    mutationFn: () =>
      api<ArticleDetail>(`/articles/${article!.id}`, { method: 'PATCH', body: { is_active: !article!.is_active } }),
    onSuccess: done,
  });
  const remove = useMutation({
    mutationFn: () => api<void>(`/articles/${article!.id}`, { method: 'DELETE' }),
    onSuccess: done,
  });

  function field(key: keyof FormState) {
    return {
      value: form[key],
      disabled: !canEdit,
      onChange: (e: { target: { value: string } }) => setForm((prev) => ({ ...prev, [key]: e.target.value })),
    };
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <Modal title={isNew ? 'Neuer Artikel' : `Artikel ${article.article_number}`} onClose={onClose}>
      <form onSubmit={onSubmit}>
        <div className="form-grid">
          <label>
            Artikelnummer *
            <input {...field('article_number')} required maxLength={64} />
          </label>
          <label>
            Bezeichnung *
            <input {...field('name')} required maxLength={200} />
          </label>
          <label>
            Kategorie *
            <select {...field('category_id')} required>
              <option value="">– bitte wählen –</option>
              {categories.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Hersteller
            <select {...field('manufacturer_id')}>
              <option value="">– keiner –</option>
              {manufacturers.data?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Seriennummer
            <input {...field('serial_number')} maxLength={120} />
          </label>
          <label>
            Kabellänge (m)
            <input {...field('cable_length_m')} inputMode="decimal" placeholder="z. B. 3 oder 0,5" />
          </label>
          <label>
            Einheit
            <input {...field('unit')} maxLength={20} />
          </label>
          <label>
            Mindestbestand
            <input {...field('min_stock')} type="number" min={0} />
          </label>
          {isNew && (
            <>
              <label>
                Anfangsbestand
                <input {...field('initial_stock')} type="number" min={0} />
              </label>
              <label>
                Standort / Lagerort
                <select {...field('storage_location_id')} required={Number(form.initial_stock) > 0}>
                  <option value="">– bitte wählen –</option>
                  {locations.data?.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.site_code} / {l.name}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <label className="span-2">
            Beschreibung
            <textarea {...field('description')} rows={2} />
          </label>
          <label className="span-2">
            Bemerkungen
            <textarea {...field('notes')} rows={2} />
          </label>
        </div>

        {!isNew && (
          <>
            <h3>Bestand je Lagerort</h3>
            {detail.data && detail.data.stocks.length > 0 ? (
              <table>
                <thead>
                  <tr>
                    <th>Standort</th>
                    <th>Lagerort</th>
                    <th className="num">Bestand</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.data.stocks.map((s) => (
                    <tr key={s.storage_location_id}>
                      <td>
                        {s.site_code} – {s.site_name}
                      </td>
                      <td>{s.storage_location_name}</td>
                      <td className="num">
                        {s.quantity} {article.unit}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">Kein Bestand vorhanden. Bestände werden über Lagerbewegungen gebucht.</p>
            )}
          </>
        )}

        <ErrorBox error={save.error ?? toggleActive.error ?? remove.error} />

        <footer className="modal-actions">
          {!isNew && canEdit && (
            <button type="button" className="btn" onClick={() => toggleActive.mutate()}>
              {article.is_active ? 'Deaktivieren' : 'Reaktivieren'}
            </button>
          )}
          {!isNew && isAdmin && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => {
                if (window.confirm(`Artikel ${article!.article_number} endgültig löschen?`)) {
                  remove.mutate();
                }
              }}
            >
              Löschen
            </button>
          )}
          <span className="spacer" />
          <button type="button" className="btn" onClick={onClose}>
            {canEdit ? 'Abbrechen' : 'Schließen'}
          </button>
          {canEdit && (
            <button type="submit" className="btn btn-primary" disabled={save.isPending}>
              Speichern
            </button>
          )}
        </footer>
      </form>
    </Modal>
  );
}

export default function ArticlesPage() {
  const { canEdit } = useAuth();
  const [searchParams] = useSearchParams();
  const [search, setSearch] = useState(searchParams.get('q') ?? '');
  const [q, setQ] = useState(search);
  const [categoryId, setCategoryId] = useState('');
  const [manufacturerId, setManufacturerId] = useState('');
  const [siteId, setSiteId] = useState('');
  const [belowMin, setBelowMin] = useState(false);
  const [includeInactive, setIncludeInactive] = useState(false);
  const [page, setPage] = useState(1);
  // undefined = Dialog geschlossen, null = neuer Artikel
  const [editing, setEditing] = useState<Article | null | undefined>(undefined);

  const categories = useCategories();
  const manufacturers = useManufacturers();
  const sites = useSites();

  // Sucheingabe leicht verzögert übernehmen, damit nicht jeder Tastendruck eine Abfrage auslöst
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQ(search);
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const params = {
    q,
    category_id: categoryId,
    manufacturer_id: manufacturerId,
    site_id: siteId,
    below_min: belowMin,
    include_inactive: includeInactive,
    page,
    page_size: PAGE_SIZE,
  };
  const articles = useQuery({
    queryKey: ['articles', params],
    queryFn: () => api<Page<Article>>('/articles', { params }),
    placeholderData: (previous) => previous,
  });

  function filter(setter: (value: string) => void) {
    return (e: { target: { value: string } }) => {
      setter(e.target.value);
      setPage(1);
    };
  }

  return (
    <>
      <div className="page-head">
        <h1>Artikel</h1>
        {canEdit && (
          <button type="button" className="btn btn-primary" onClick={() => setEditing(null)}>
            Neuer Artikel
          </button>
        )}
      </div>

      <div className="card filters">
        <input
          type="search"
          placeholder="Suche: Artikelnummer, Bezeichnung, Seriennummer, Hersteller …"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select value={categoryId} onChange={filter(setCategoryId)} aria-label="Kategorie">
          <option value="">Alle Kategorien</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select value={manufacturerId} onChange={filter(setManufacturerId)} aria-label="Hersteller">
          <option value="">Alle Hersteller</option>
          {manufacturers.data?.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
        <select value={siteId} onChange={filter(setSiteId)} aria-label="Standort">
          <option value="">Alle Standorte</option>
          {sites.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.code} – {s.name}
            </option>
          ))}
        </select>
        <label className="check">
          <input
            type="checkbox"
            checked={belowMin}
            onChange={(e) => {
              setBelowMin(e.target.checked);
              setPage(1);
            }}
          />
          unter Mindestbestand
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(e) => {
              setIncludeInactive(e.target.checked);
              setPage(1);
            }}
          />
          inaktive anzeigen
        </label>
      </div>

      <ErrorBox error={articles.error} />

      <div className="card">
        <table className="clickable">
          <thead>
            <tr>
              <th>Artikelnummer</th>
              <th>Bezeichnung</th>
              <th>Kategorie</th>
              <th>Hersteller</th>
              <th className="num">Länge</th>
              <th className="num">Bestand</th>
              <th className="num">Min.</th>
            </tr>
          </thead>
          <tbody>
            {articles.data?.items.map((a) => (
              <tr key={a.id} className={a.is_active ? '' : 'inactive'} onClick={() => setEditing(a)}>
                <td>{a.article_number}</td>
                <td>{a.name}</td>
                <td>{a.category_name}</td>
                <td>{a.manufacturer_name ?? '–'}</td>
                <td className="num">{a.cable_length_m !== null ? `${a.cable_length_m} m` : '–'}</td>
                <td className={`num ${a.below_min ? 'warn' : ''}`}>
                  {a.total_stock} {a.unit}
                </td>
                <td className="num">{a.min_stock}</td>
              </tr>
            ))}
            {articles.data?.items.length === 0 && (
              <tr>
                <td colSpan={7} className="muted">
                  Keine Artikel gefunden.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <Pager page={page} pageSize={PAGE_SIZE} total={articles.data?.total ?? 0} onChange={setPage} />
      </div>

      {editing !== undefined && <ArticleDialog article={editing} onClose={() => setEditing(undefined)} />}
    </>
  );
}
