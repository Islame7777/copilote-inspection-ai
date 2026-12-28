const { test, expect } = require('@playwright/test');
const fs = require('node:fs/promises');
const path = require('node:path');

const sampleImage = path.join(__dirname, '..', 'data', 'raw', 'mvtec-ad', 'metal_nut', 'test', 'good', '000.png');

test('l’éditeur corrige une inspection réelle et met la correction en file', async ({ page, request }) => {
  const image = await fs.readFile(sampleImage);
  const createdResponse = await request.post('/inspections', {
    multipart: {
      image: { name: 'metal_nut_good_000.png', mimeType: 'image/png', buffer: image },
      piece_type: 'surface_acier',
      provenance: 'test',
    },
  });
  expect(createdResponse.ok()).toBeTruthy();
  const created = await createdResponse.json();
  const realDetections = created.detections?.results?.defauts || [];
  expect(realDetections.length).toBeGreaterThan(0);

  page.on('dialog', async dialog => {
    const answer = dialog.message().toLowerCase().includes('technicien')
      ? 'Playwright E2E'
      : dialog.message().toLowerCase().includes('classe') ? 'crazing' : 'patches';
    await dialog.accept(answer);
  });
  await page.goto('/app');
  await page.screenshot({ path: 'docs/screenshots/dashboard.png', fullPage: true });
  await page.locator('[data-page="history"]').first().click();
  const row = page.locator('tr').filter({ hasText: `#${created.id}` });
  await expect(row).toBeVisible();
  await row.getByRole('button', { name: 'Consulter' }).click();
  await expect(page.locator('#detail-canvas')).toBeVisible();
  await page.screenshot({ path: 'docs/screenshots/correction-before.png', fullPage: true });

  await page.locator('[data-action="correction-class"][data-index="0"]').click();
  if (realDetections.length > 1) {
    await page.locator('[data-action="correction-delete"][data-index="1"]').click();
  }
  await page.locator('[data-action="annotation-toggle"]').click();
  const canvas = page.locator('#detail-canvas');
  await canvas.scrollIntoViewIfNeeded();
  const bounds = await canvas.boundingBox();
  // Keep pointerdown below the dialog's sticky title bar.
  await page.mouse.move(bounds.x + bounds.width * 0.12, bounds.y + Math.max(120, bounds.height * 0.14));
  await page.mouse.down();
  await page.mouse.move(bounds.x + bounds.width * 0.34, bounds.y + bounds.height * 0.38);
  await page.mouse.up();
  await expect(page.locator('#annotation-count')).toContainText('2 boite(s) ajoutee(s)');
  await page.locator('#correction-technician').fill('Playwright E2E');
  const savedResponse = page.waitForResponse(response =>
    response.request().method() === 'POST' && /\/inspections\/\d+\/corrections$/.test(response.url()));
  await page.locator('[data-action="save-annotation"]').click();
  expect((await savedResponse).ok()).toBeTruthy();

  const queueResponse = await request.get('/learning/queue?limit=10');
  expect(queueResponse.ok()).toBeTruthy();
  const queue = (await queueResponse.json()).corrections;
  const saved = queue.find(item => Number(item.inspection_id) === Number(created.id));
  expect(saved).toBeTruthy();
  expect(saved.details.boites_ajoutees_ou_corrigees.length).toBeGreaterThanOrEqual(2);
  expect(saved.details.detections_supprimees).toContain(0);
});
