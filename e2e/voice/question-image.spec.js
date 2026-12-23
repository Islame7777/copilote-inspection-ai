const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const { isUsablePcmWav } = require('./wav');

const audioPath = path.resolve(process.env.VISTARA_QUESTION_WAV || 'data/voix/question-fissures.wav');
const imagePath = path.join(__dirname, '..', '..', 'data', 'uploads', '14bdfdb1bc0049fbae058e6d73db3b29_crazing_108.jpg');
const usableWav = isUsablePcmWav(audioPath);

test.skip(!usableWav, 'Fournir VISTARA_QUESTION_WAV avec une vraie voix disant « Est-ce que cette image a des fissures ? ».');
test.skip(!fs.existsSync(imagePath), 'Image locale de référence manquante.');

test('question sur fissures depuis un micro virtuel: transcription, intention, réponse et zones', async ({ page }) => {
  await page.goto('/app');
  await page.locator('[data-action="navigate-new"]').click();
  await page.locator('#new-image').setInputFiles(imagePath);
  await page.locator('#new-piece').selectOption('surface_acier');
  await page.locator('[data-action="wizard-next"]').click();
  await page.locator('[data-action="wizard-next"]').click();

  await page.locator('[data-action="record-audio"]').click();
  await page.waitForTimeout(8_000);
  await page.locator('[data-action="record-audio"]').click();
  await expect.poll(() => page.locator('#new-audio').evaluate(input => input.files.length)).toBe(1);

  await page.locator('[data-action="wizard-next"]').click();
  const inspectionResponse = page.waitForResponse(response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/inspections');
  await page.locator('#wizard-submit').click();
  const response = await inspectionResponse;
  expect(response.ok()).toBeTruthy();
  const inspection = await response.json();
  const feedback = page.locator('#new-result');

  await expect(feedback).toContainText(/fissur/i);
  await expect(feedback).toContainText('question_image');
  const question = inspection.detections?.fusion?.question_image;
  expect(question?.reponse).toMatch(/detection|détection|aucune/i);
  await expect(feedback).toContainText(question.reponse);

  if (question.detections?.length) {
    await page.locator('[data-action="open-inspection"]').click();
    await expect(page.locator('#detail-canvas')).toBeVisible();
    await expect.poll(() => page.locator('#detail-canvas').evaluate(canvas => {
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      for (let i = 3; i < pixels.length; i += 4) if (pixels[i]) return true;
      return false;
    })).toBe(true);
  } else {
    await expect(feedback).toContainText(/aucune d[eé]tection/i);
  }
});
