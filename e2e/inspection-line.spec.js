const { test, expect } = require('@playwright/test');

const baseUrl = process.env.VISTARA_E2E_BASE_URL || 'http://127.0.0.1:8000';
const token = 'a'.repeat(43);
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/xioAAAAASUVORK5CYII=', 'base64');

async function openLine(page) {
  await page.goto(`${baseUrl}/app`);
  await page.locator('[data-page-link="line"]').click();
  await expect(page.locator('.line-factory')).toBeVisible();
}

async function mockSocket(page) {
  await page.addInitScript(() => {
    class MockWebSocket {
      static OPEN = 1;
      constructor(url) {
        this.url = url; this.readyState = 0; window.__vistaraSent = [];
        window.__vistaraSocket = this;
        setTimeout(() => {
          this.readyState = 1; this.onopen?.();
          this.onmessage?.({ data: JSON.stringify({ type: 'ready', frames: 0 }) });
        }, 0);
      }
      send(payload) { window.__vistaraSent.push(JSON.parse(payload)); }
      emit(payload) { this.onmessage?.({ data: typeof payload === 'string' ? payload : JSON.stringify(payload) }); }
      close() { this.readyState = 3; this.onclose?.(); }
    }
    window.WebSocket = MockWebSocket;
  });
}

test('le bouton crée et affiche le QR renvoyé par le backend', async ({ page }) => {
  await page.route('**/patchcore/objects', route => route.fulfill({
    contentType: 'application/json', body: JSON.stringify({ objects: [] }),
  }));
  await page.route('**/mobile/sessions', route => route.fulfill({
    contentType: 'application/json', body: JSON.stringify({
      token, url: `https://vistara-line-check.trycloudflare.com/mobile/${token}`,
      qr_url: `/mobile/sessions/${token}/qr.png`, connection_mode: 'cloudflare', expires_in: 900,
    }),
  }));
  await page.route(`**/mobile/sessions/${token}/qr.png`, route => route.fulfill({
    status: 200, contentType: 'image/png', body: png,
  }));
  await openLine(page);
  await page.locator('[data-action="line-connect-phone"]').click();
  await page.locator('[data-action="line-create-session"]').click();
  await expect(page.locator('#line-qr-image')).toBeVisible();
  await expect(page.locator('#line-qr-image-status')).toContainText('QR prêt');
  await expect(page.locator('.line-qr-result a')).toContainText('trycloudflare.com');
});

test('plusieurs captures persistées rendent chaque pièce et verdict sur le convoyeur', async ({ page }) => {
  await page.route('**/patchcore/objects', route => route.fulfill({
    contentType: 'application/json', body: JSON.stringify({ objects: [] }),
  }));
  await page.route(`**/mobile/sessions/${token}/captures/**`, route => route.fulfill({
    status: 200, contentType: 'image/jpeg', body: png,
  }));
  await openLine(page);
  await page.evaluate(() => window.renderLineCaptures([
    { inspection_id: 31, object_id: 'clou-test', object_name: 'Clou de test', score: 0.1,
      threshold: 0.25, verdict: 'normal', image_url: `/mobile/sessions/${'a'.repeat(43)}/captures/31/image` },
    { inspection_id: 32, object_id: 'clou-test', object_name: 'Clou de test', score: 0.8,
      threshold: 0.25, verdict: 'anomaly', image_url: `/mobile/sessions/${'a'.repeat(43)}/captures/32/image` },
  ]));
  await expect(page.locator('.line-captured-piece')).toHaveCount(2);
  await expect(page.locator('#line-capture-list')).toContainText('#31');
  await expect(page.locator('#line-capture-list')).toContainText('#32');
  await expect(page.locator('#line-capture-list')).toContainText('Anomalie signalée');
});
