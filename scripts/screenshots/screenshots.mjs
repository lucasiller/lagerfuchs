// Erzeugt die Bildschirmfotos für die Dokumentation (docs/bilder/).
// Aufruf über scripts/screenshots/run.sh – läuft in einem Playwright-Container gegen die
// Entwicklungsumgebung mit Demodaten und Testbenutzern.
import { chromium } from 'playwright';

const BASE = process.env.BASE_URL ?? 'https://proxy';
const OUT = process.env.OUT_DIR ?? '/out';
const PASSWORD = process.env.DEMO_PASSWORD;
if (!PASSWORD) {
  throw new Error('DEMO_PASSWORD fehlt');
}

const browser = await chromium.launch();

// Im Container fehlen die Systemschriften von Windows und macOS. Liberation Sans ist dabei und hat
// alle Schnitte – so entsprechen Schriftstärken und Zeilenumbrüche dem Bild auf einem echten Gerät.
const FONT_CSS = `:root { --font-head: 'Liberation Sans', Arial, sans-serif !important; --font-body: 'Liberation Sans', Arial, sans-serif !important; }`;
async function useDocFont(context) {
  await context.addInitScript((css) => {
    const apply = () => {
      const style = document.createElement('style');
      style.textContent = css;
      document.head.appendChild(style);
    };
    if (document.head) {
      apply();
    } else {
      document.addEventListener('DOMContentLoaded', apply);
    }
  }, FONT_CSS);
}
const HEADERS = { 'Content-Type': 'application/json', 'X-Requested-With': 'Lagerfuchs' };

async function shot(page, name, options = {}) {
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/${name}.png`, ...options });
  console.log(`  ${name}.png`);
}

async function login(page, username) {
  await page.goto(`${BASE}/`);
  await page.getByLabel('Benutzername').fill(username);
  await page.getByLabel('Passwort').fill(PASSWORD);
  await page.getByRole('button', { name: /anmelden/i }).click();
  await page.waitForSelector('.topbar');
}

/** API-Aufruf mit der Sitzung der Seite (für Beispieldaten, die nur fürs Bild gebraucht werden). */
function apiCall(page, method, path, body) {
  return page.evaluate(
    async ({ method, path, body, headers }) => {
      const response = await fetch(`/api/v1${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
      return response.status === 204 ? null : response.json();
    },
    { method, path, body, headers: HEADERS },
  );
}

// --- Desktop ---------------------------------------------------------------------------
console.log('Desktop');
const desktop = await browser.newContext({
  viewport: { width: 1280, height: 820 },
  deviceScaleFactor: 1.5,
  ignoreHTTPSErrors: true,
  locale: 'de-DE',
  timezoneId: 'Europe/Berlin',
});
await useDocFont(desktop);
const page = await desktop.newPage();

await page.goto(`${BASE}/`);
await page.waitForSelector('.login-card');
await shot(page, '01-anmeldung');

await login(page, 'admin.demo');
await shot(page, '02-dashboard');

await page.goto(`${BASE}/artikel`);
await page.waitForSelector('table.clickable tbody tr');
await shot(page, '03-artikel');

await page.goto(`${BASE}/bewegungen`);
await page.waitForSelector('table tbody tr');
await shot(page, '04-lagerbewegungen');

await page.goto(`${BASE}/etiketten`);
await page.waitForSelector('table.clickable tbody tr');
for (const index of [0, 1, 2, 5, 6, 7]) {
  await page.locator('table.clickable tbody tr').nth(index).click();
}
await page.waitForSelector('.label img');
await page.locator('.print-menu').scrollIntoViewIfNeeded();
await shot(page, '05-etiketten-druckmenue');
await page.locator('.label-sheet').scrollIntoViewIfNeeded();
await shot(page, '06-etiketten-vorschau', { clip: await clipOf(page, '.label-sheet', 24) });

await page.goto(`${BASE}/einstellungen/zugang`);
await page.waitForSelector('.settings-body table');
await shot(page, '07-einstellungen');

// Berechtigungen: zwei Beispielregeln nur für das Bild anlegen und danach wieder entfernen
const sites = await apiCall(page, 'GET', '/sites');
const site = (code) => sites.find((s) => s.code === code)?.id;
const created = [];
for (const rule of [
  { subject_type: 'user', subject: 'lager.demo', label: 'Lars Lagerverwalter', site_id: site('RZ1'), level: 'write' },
  { subject_type: 'user', subject: 'lager.demo', label: 'Lars Lagerverwalter', site_id: site('TL'), level: 'read' },
  { subject_type: 'group', subject: 'cn=lagerfuchs-leser,ou=groups,dc=lab,dc=local', label: 'lagerfuchs-leser', site_id: null, level: 'read' },
]) {
  const result = await apiCall(page, 'POST', '/access/rules', rule);
  if (result?.id) {
    created.push(result.id);
  }
}
await page.goto(`${BASE}/einstellungen/berechtigungen`);
await page.waitForSelector('.settings-body table tbody tr');
await page.getByRole('heading', { name: 'Neue Regel' }).scrollIntoViewIfNeeded();
await shot(page, '08-berechtigungen', { fullPage: true });
for (const id of created) {
  await apiCall(page, 'DELETE', `/access/rules/${id}`);
}

await page.goto(`${BASE}/einstellungen/anmeldung`);
await page.waitForSelector('.settings-body .form-grid');
await shot(page, '09-anmeldung-konfiguration');
await page.getByLabel('Anmeldename', { exact: true }).first().fill('lager.demo');
await page.getByRole('button', { name: 'Verbindung testen' }).click();
await page.waitForSelector('.checks li');
await page.locator('.checks').scrollIntoViewIfNeeded();
await shot(page, '10-anmeldung-verbindungstest', { clip: await clipOf(page, '.checks', 20, 70) });

await page.goto(`${BASE}/einstellungen/system`);
await page.waitForSelector('.facts');
await shot(page, '11-system');

await page.goto(`${BASE}/einstellungen/audit`);
await page.waitForSelector('.audit-table tbody tr');
// Auf Artikel filtern: zeigt Buchungen und Änderungen statt der Einträge, die dieses Skript selbst erzeugt
await page.locator('select[aria-label="Objekt"]').selectOption('article');
await page.waitForTimeout(600);
await shot(page, '12-audit-log');

await page.goto(`${BASE}/einstellungen/daten`);
await page.waitForSelector('.export-row');
await shot(page, '13-import-export');

await page.goto(`${BASE}/einstellungen/sitzungen`);
await page.waitForSelector('.settings-body table tbody tr');
await shot(page, '14-sitzungen');

await apiCall(page, 'POST', '/auth/logout');
await desktop.close();

// --- Handy -----------------------------------------------------------------------------
console.log('Handy');
const phone = await browser.newContext({
  viewport: { width: 390, height: 780 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
  ignoreHTTPSErrors: true,
  locale: 'de-DE',
  timezoneId: 'Europe/Berlin',
});
await useDocFont(phone);
const mobile = await phone.newPage();
await mobile.goto(`${BASE}/entnahme`);
await mobile.getByLabel('Benutzername').fill('lager.demo');
await mobile.getByLabel('Passwort').fill(PASSWORD);
await mobile.getByRole('button', { name: /anmelden/i }).click();
await mobile.waitForSelector('.tabbar');
await mobile.locator('.search-hero input').blur();
await shot(mobile, '20-handy-buchen');

await mobile.locator('.search-hero input').fill('sfp');
await mobile.waitForSelector('.result-item');
await shot(mobile, '21-handy-suche');

await mobile.locator('.result-item').filter({ hasText: 'SFP+ 10GBASE-SR' }).click();
await mobile.waitForSelector('.sheet .stepper');
await mobile.getByRole('button', { name: 'Menge um 5 erhöhen' }).click();
await shot(mobile, '22-handy-entnahme');
await mobile.getByRole('button', { name: 'Schließen' }).click();

await mobile.goto(`${BASE}/entnahme?m=transfer&code=NK-CAT6A-020`);
await mobile.waitForSelector('.sheet .stepper');
await shot(mobile, '23-handy-umlagern');

await mobile.goto(`${BASE}/mehr`);
await mobile.waitForSelector('.result-list');
await shot(mobile, '24-handy-mehr');

await mobile.evaluate(
  (headers) => fetch('/api/v1/auth/logout', { method: 'POST', headers }),
  HEADERS,
);
await phone.close();
await browser.close();
console.log('fertig');

/** Bildausschnitt um ein Element (mit Rand), begrenzt auf den sichtbaren Bereich. */
async function clipOf(page, selector, margin = 16, extraTop = 0) {
  const box = await page.locator(selector).first().boundingBox();
  const viewport = page.viewportSize();
  const x = Math.max(0, box.x - margin);
  const y = Math.max(0, box.y - margin - extraTop);
  return {
    x,
    y,
    width: Math.min(viewport.width - x, box.width + 2 * margin),
    height: Math.min(viewport.height - y, box.height + 2 * margin + extraTop),
  };
}
