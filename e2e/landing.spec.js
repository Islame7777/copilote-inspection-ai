const { test, expect } = require('@playwright/test');
const path = require('path');

test('landing Sunset Scroll mène au copilote distinct', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('[data-phase="sunset"]')).toBeVisible();
  await expect(page.locator('[data-phase="twilight"]')).toHaveCount(1);
  await expect(page.locator('[data-phase="night"]')).toHaveCount(1);
  await page.getByRole('link', { name: /Accéder au copilote/ }).first().click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.locator('#page-title')).toContainText('Copilote IA');
  await expect(page.locator('#assistant-composer')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Ajouter une image' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Démarrer l’enregistrement vocal' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Ouvrir la caméra' })).toBeVisible();
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Ajouter une image' }).click();
  await (await chooser).setFiles(path.resolve('docs/screenshots/vistara-logo-sidebar.png'));
  await expect(page.locator('#assistant-attachments .copilot-file-chip')).toContainText('vistara-logo-sidebar.png');
  await page.getByRole('button', { name: 'Retirer les pièces jointes' }).click();
  await expect(page.locator('#assistant-attachments .copilot-file-chip')).toHaveCount(0);
  const recorder = page.locator('[data-action="record-audio"][data-input="assistant-audio"]');
  await recorder.click();
  await expect(page.locator('#assistant-record-status')).toHaveText('Enregistrement en cours');
  await recorder.click();
  await expect(page.locator('#assistant-record-status')).toContainText(/Audio pr.{1,3}t/i);
  await page.getByRole('button', { name: 'Ouvrir la caméra' }).click();
  await expect(page).toHaveURL(/#inspect$/);
});
