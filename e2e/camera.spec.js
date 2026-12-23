const { test, expect } = require('@playwright/test');
const fs = require('node:fs/promises');

test('flux virtuel caméra reste réactif pendant deux minutes', async ({ page }) => {
  const results = [];
  let dropped = 0;
  page.on('websocket', socket => {
    socket.on('framereceived', frame => {
      try {
        // Playwright supplies { payload }, not the payload itself.
        const message = JSON.parse(String(frame.payload));
        if (message.type === 'result') results.push(message);
        dropped = Math.max(dropped, message.frames_dropped || 0);
      } catch { /* trames binaires ou messages non JSON */ }
    });
  });
  await page.goto('/app');
  await page.screenshot({ path: 'docs/screenshots/dashboard-camera.png', fullPage: true });
  await page.locator('[data-page="inspect"]').first().click();
  await page.locator('[data-action="camera-start"]').click();
  await expect(page.locator('#live-badge')).toContainText('Connectee', { timeout: 30_000 });
  await expect.poll(() => results.length, { timeout: 30_000 }).toBeGreaterThan(0);
  await page.evaluate(() => {
    window.__vistaraEventLoopDelays = [];
    let due = performance.now() + 50;
    window.__vistaraEventLoopProbe = setInterval(() => {
      const now = performance.now();
      window.__vistaraEventLoopDelays.push(Math.max(0, now - due));
      due = now + 50;
    }, 50);
  });

  const started = Date.now();
  const responsive = [];
  while (Date.now() - started < 120_000) {
    const before = performance.now();
    await page.locator('#page-title').textContent();
    responsive.push(performance.now() - before);
    const elapsed = Date.now() - started;
    if (elapsed > 35_000 && elapsed < 50_000) {
      await page.locator('[data-action="camera-pause"]').click();
      await expect(page.locator('#live-status-text')).toContainText('En pause');
      await page.waitForTimeout(1500);
      await page.locator('[data-action="camera-pause"]').click();
      await expect(page.locator('#live-status-text')).toContainText('Analyse en cours');
    }
    await page.waitForTimeout(1000);
  }

  const latencies = results.map(row => row.inference_ms).filter(Number.isFinite).sort((a, b) => a - b);
  const p95 = latencies.length ? latencies[Math.ceil(latencies.length * 0.95) - 1] : null;
  const eventLoopDelays = await page.evaluate(() => {
    clearInterval(window.__vistaraEventLoopProbe);
    return window.__vistaraEventLoopDelays;
  });
  const stats = {
    duration_seconds: Math.round((Date.now() - started) / 1000),
    capture_fps: await page.locator('#live-camera-fps').textContent(),
    inference_fps_last: results.at(-1)?.processing_fps ?? null,
    inference_frames: results.length,
    latency_mean_ms: latencies.length ? latencies.reduce((sum, x) => sum + x, 0) / latencies.length : null,
    latency_p95_ms: p95,
    frames_dropped: dropped,
    max_playwright_action_ms: Math.max(...responsive),
    max_browser_event_loop_delay_ms: Math.max(...eventLoopDelays),
  };
  await fs.mkdir('docs/screenshots', { recursive: true });
  await fs.writeFile('docs/screenshots/camera-virtual-metrics.json', JSON.stringify(stats, null, 2));
  await page.screenshot({ path: 'docs/screenshots/camera-virtual.png', fullPage: true });
  expect(stats.duration_seconds).toBeGreaterThanOrEqual(120);
  expect(stats.max_browser_event_loop_delay_ms).toBeLessThan(250);
  expect(results.length).toBeGreaterThan(0);

  await page.locator('#live-equipment').fill('E2E virtual camera');
  await page.locator('[data-action="camera-capture"]').click();
  await expect(page.getByText(/Capture enregistree: inspection/)).toBeVisible({ timeout: 60_000 });
  await page.locator('[data-action="close-modal"]').click();
  await page.locator('[data-action="camera-stop"]').click();
  await expect(page.locator('#live-status-text')).toContainText('Arretee');
});
