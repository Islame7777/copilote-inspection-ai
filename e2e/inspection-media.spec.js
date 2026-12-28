const { test, expect } = require('@playwright/test');

const baseUrl = process.env.VISTARA_E2E_BASE_URL || 'http://127.0.0.1:8000';
const imageFile = {
  name: 'piece-test.png',
  mimeType: 'image/png',
  buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/xioAAAAASUVORK5CYII=', 'base64'),
};
const audioFile = {
  name: 'note-test.wav',
  mimeType: 'audio/wav',
  buffer: Buffer.from('RIFF0000WAVEfmt '),
};

async function openInspection(page, mode = 'live') {
  await page.goto(`${baseUrl}/app`);
  await page.locator('[data-page-link="inspect"]').click();
  await expect(page.locator('#live-video')).toBeVisible();
  if (mode === 'new') {
    await page.locator('[data-page="new"]').click();
    await expect(page.locator('#inspection-wizard')).toBeVisible();
  }
}

async function setWithChooser(page, selector, file) {
  const chooserPromise = page.waitForEvent('filechooser');
  await page.locator(selector).click();
  await (await chooserPromise).setFiles(file);
}

async function mockInspectionPost(page, id) {
  let body = '';
  await page.route('**/inspections', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    body = route.request().postDataBuffer().toString('latin1');
    await route.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ id, status: 'test' }) });
  });
  await page.route(`**/inspections/${id}/events`, route => route.fulfill({
    contentType: 'application/json', body: JSON.stringify({ events: [] }),
  }));
  await page.route(`**/inspections/${id}`, route => route.fulfill({
    contentType: 'application/json',
    body: JSON.stringify({
      id, status: 'test', provenance: 'test', equipment: 'E2E fichier',
      detections: { detector: 'test-fixture', results: { defauts: [] } },
      decision: { statut: 'test' },
    }),
  }));
  return () => body;
}

async function advanceWizardToImage(page) {
  await page.locator('#new-equipment').fill('E2E fichier');
  await page.locator('[data-action="wizard-next"]').click();
  await expect(page.locator('#new-image-library')).toBeVisible();
}

async function submitWizardImage(page, file, audio = null) {
  await advanceWizardToImage(page);
  await page.locator('#new-image-library').setInputFiles(file);
  await expect(page.locator('#image-preview img')).toBeVisible();
  await page.locator('[data-action="wizard-next"]').click();
  if (audio) {
    await setWithChooser(page, '[data-action="choose-audio-file"][data-input="new-audio"]', audio);
    await expect(page.locator('#new-audio-file-name')).toContainText(audio.name);
  }
  await page.locator('[data-action="wizard-next"]').click();
  await expect(page.locator('#wizard-submit')).toBeEnabled();
}

test('inspection directe ouvre le sélecteur image et montre un aperçu distinct du flux caméra', async ({ page }) => {
  await openInspection(page);
  await setWithChooser(page, '[data-action="choose-live-image"]', imageFile);
  await expect(page.locator('#live-image-preview img')).toBeVisible();
  await expect(page.locator('#live-image-preview')).toContainText(imageFile.name);
  await expect(page.locator('[data-action="camera-start"]')).toBeEnabled();
  await expect(page.locator('[data-action="camera-capture"]')).toBeDisabled();
});

test('image seule part en multipart vers /inspections et le détail backend s’ouvre', async ({ page }) => {
  const posted = await mockInspectionPost(page, 9201);
  await openInspection(page);
  await setWithChooser(page, '[data-action="choose-live-image"]', imageFile);
  await page.locator('[data-action="analyze-live-image"]').click();
  await expect(page.locator('#modal-title')).toHaveText('Inspection #9201');
  expect(posted()).toContain('name="image"; filename="piece-test.png"');
  expect(posted()).not.toContain('name="audio";');
});

test('image et audio sont joints à la même inspection depuis le wizard', async ({ page }) => {
  const posted = await mockInspectionPost(page, 9202);
  await openInspection(page, 'new');
  await submitWizardImage(page, imageFile, audioFile);
  await page.locator('#wizard-submit').click();
  await expect(page.locator('#modal-title')).toHaveText('Inspection #9202');
  expect(posted()).toContain('name="image"; filename="piece-test.png"');
  expect(posted()).toContain('name="audio"; filename="note-test.wav"');
});

test('audio seul est transcrit par /transcriptions et le texte retourné est affiché', async ({ page }) => {
  let postedBody = '';
  await page.route('**/transcriptions', async route => {
    if (route.request().method() !== 'POST') return route.continue();
    postedBody = route.request().postDataBuffer().toString('latin1');
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({ statut: 'ok', texte: 'texte de transcription fourni par le backend', commande: { action: 'inconnue' } }),
    });
  });
  await openInspection(page);
  await setWithChooser(page, '[data-action="choose-audio-file"][data-input="live-audio"]', audioFile);
  await expect(page.locator('#live-audio-file-name')).toContainText(audioFile.name);
  await expect(page.locator('[data-action="transcribe-audio"][data-input="live-audio"]')).toBeEnabled();
  await page.locator('[data-action="transcribe-audio"][data-input="live-audio"]').click();
  await expect(page.locator('#live-audio-result')).toContainText('texte de transcription fourni par le backend');
  expect(postedBody).toContain('name="audio"; filename="note-test.wav"');
});

test('image et audio invalides sont refusés avant toute requête', async ({ page }) => {
  let posts = 0;
  page.on('request', request => {
    if (request.method() === 'POST' && /\/(inspections|transcriptions)$/.test(new URL(request.url()).pathname)) posts++;
  });
  await openInspection(page);
  await page.locator('#live-image').setInputFiles({ name: 'not-an-image.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
  await expect(page.locator('[data-action="analyze-live-image"]')).toBeDisabled();
  await expect(page.locator('#live-image-preview')).toContainText('Format image non pris en charge');
  await page.locator('#live-audio').setInputFiles({ name: 'not-audio.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
  await expect(page.locator('[data-action="transcribe-audio"][data-input="live-audio"]')).toBeDisabled();
  await expect(page.locator('#live-audio-file-name')).toContainText('Format audio non pris en charge');
  expect(posts).toBe(0);
});

test('les erreurs API de transcription sont visibles sans fabriquer de résultat', async ({ page }) => {
  await page.route('**/transcriptions', route => route.fulfill({
    status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'modèle Whisper indisponible' }),
  }));
  await openInspection(page);
  await page.locator('#live-audio').setInputFiles(audioFile);
  await page.locator('[data-action="transcribe-audio"][data-input="live-audio"]').click();
  await expect(page.locator('#live-audio-result')).toContainText('Service de transcription ou modèle local indisponible');
  await expect(page.locator('#live-audio-result')).toContainText('modèle Whisper indisponible');
});

test('le wizard ne permet pas de continuer sans image puis active Analyser avec image valide', async ({ page }) => {
  await openInspection(page, 'new');
  await page.locator('#new-equipment').fill('E2E fichier');
  await page.locator('[data-action="wizard-next"]').click();
  await page.locator('[data-action="wizard-next"]').click();
  await expect(page.locator('#new-result')).toContainText('Choisissez, prenez ou reprenez une image');
  await page.locator('#new-image-library').setInputFiles({ name: 'bad.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
  await expect(page.locator('#image-preview')).toContainText('Format image non pris en charge');
  await expect(page.locator('#new-image').evaluate(input => input.files.length)).resolves.toBe(0);
  await page.locator('#new-image-library').setInputFiles(imageFile);
  await page.locator('[data-action="wizard-next"]').click();
  await page.locator('[data-action="wizard-next"]').click();
  await expect(page.locator('#wizard-submit')).toBeEnabled();
});
