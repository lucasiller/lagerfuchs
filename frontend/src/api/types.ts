// Typen der REST-API (entsprechen backend/app/api/schemas.py)

export type Role = 'admin' | 'manager' | 'reader';
export type MovementType = 'in' | 'out' | 'transfer';

export const ROLE_LABELS: Record<Role, string> = {
  admin: 'Administrator',
  manager: 'Lagerverwalter',
  reader: 'Leser',
};

export const MOVEMENT_LABELS: Record<MovementType, string> = {
  in: 'Wareneingang',
  out: 'Warenausgang',
  transfer: 'Umlagerung',
};

export type AccessLevel = 'none' | 'read' | 'write' | 'admin';

export const ACCESS_LABELS: Record<AccessLevel, string> = {
  none: 'kein Zugriff',
  read: 'lesend',
  write: 'ändernd',
  admin: 'administrativ',
};

export const ACCESS_RANK: Record<AccessLevel, number> = { none: 0, read: 1, write: 2, admin: 3 };

/** Wirksame Rechte: Stufe je Standort; default_level gilt für alle Standorte ohne eigenen Eintrag. */
export interface Access {
  global_admin: boolean;
  default_level: AccessLevel;
  sites: Record<string, AccessLevel>;
}

export interface User {
  username: string;
  display_name: string;
  email: string | null;
  role: Role;
  access: Access;
}

export interface AccessRule {
  id: number;
  subject_type: 'user' | 'group';
  subject: string;
  label: string | null;
  site_id: number | null;
  site_code: string | null;
  level: AccessLevel;
  created_by: string;
  created_at: string;
}

export interface KnownSubjects {
  users: { subject: string; label: string }[];
  groups: { subject: string; label: string }[];
}

export interface AppSettings {
  label_base_url: string;
  label_format: string;
  ptouch_tape_mm: 12 | 18 | 24 | 36;
  ptouch_printer: string;
}

export interface LoginResponse {
  user: User;
}

export interface SessionInfo {
  id: number;
  username: string;
  display_name: string;
  role: Role;
  auth_via: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  client_ip: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface ImportMessage {
  line: number;
  article_number: string | null;
  message: string;
}

export interface ImportReport {
  dry_run: boolean;
  committed: boolean;
  rows: number;
  created: number;
  updated: number;
  unchanged: number;
  stock_booked: number;
  new_categories: string[];
  new_manufacturers: string[];
  errors: ImportMessage[];
  warnings: ImportMessage[];
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface Site {
  id: number;
  code: string;
  name: string;
  address: string | null;
  is_active: boolean;
  /** Artikel mit Bestand an den Lagerorten des Standorts */
  article_count: number;
  /** Es gibt Buchungen an Lagerorten des Standorts */
  has_history: boolean;
}

export interface StorageLocation {
  id: number;
  site_id: number;
  site_code: string;
  site_name: string;
  name: string;
  description: string | null;
  is_active: boolean;
  /** Artikel mit Bestand an diesem Lagerort */
  article_count: number;
  /** Es gibt Buchungen an diesem Lagerort */
  has_history: boolean;
}

export interface Category {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  /** Zugeordnete Artikel, deaktivierte eingeschlossen */
  article_count: number;
}

export interface Manufacturer {
  id: number;
  name: string;
}

export interface Article {
  id: number;
  article_number: string;
  name: string;
  category_id: number;
  category_name: string;
  manufacturer_id: number | null;
  manufacturer_name: string | null;
  description: string | null;
  serial_number: string | null;
  cable_length_m: number | null;
  unit: string;
  min_stock: number;
  notes: string | null;
  attributes: Record<string, unknown>;
  is_active: boolean;
  total_stock: number;
  below_min: boolean;
  created_at: string;
  updated_at: string;
}

export interface StockEntry {
  storage_location_id: number;
  storage_location_name: string;
  site_id: number;
  site_code: string;
  site_name: string;
  quantity: number;
}

export interface ArticleDetail extends Article {
  stocks: StockEntry[];
}

export interface Movement {
  id: number;
  type: MovementType;
  article_id: number;
  article_number: string;
  article_name: string;
  quantity: number;
  unit: string;
  source: string | null;
  target: string | null;
  reference: string | null;
  note: string | null;
  username: string;
  created_at: string;
}

export interface Dashboard {
  article_count: number;
  below_min_count: number;
  below_min: Article[];
  recent_movements: Movement[];
  stock_by_site: { site_id: number; code: string; name: string; quantity: number; article_count: number }[];
  stock_by_category: { category_id: number; name: string; quantity: number; article_count: number }[];
}

export interface AuditEntry {
  id: number;
  created_at: string;
  username: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  /** Lesbarer Name des Objekts, z. B. Artikelnummer und Bezeichnung */
  entity_label: string | null;
  changes: Record<string, unknown>;
}
