const { chromium } = require('@playwright/test');
const fs = require('node:fs/promises');
const path = require('node:path');

const baseURL = process.env.VISTARA_SCREENSHOT_BASE || 'http://127.0.0.1:8000';
const output = path.join(__dirname, '..', 'docs', 'screenshots');

async function main() {
  await fs.mkdir(output, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 }, deviceScaleFactor: 1 });
  page.on('pageerror', error => process.stderr.write(`pageerror: ${error.message}\n`));
  try {
    await page.goto(baseURL + '/', { waitUntil: 'domcontentloaded' });
    await page.screenshot({ path: path.join(output, 'landing-sunset-scroll.png'), fullPage: true });
    await page.goto(baseURL + '/login', { waitUntil: 'domcontentloaded' });
    await page.screenshot({ path: path.join(output, 'login-local.png'), fullPage: true });
    await page.locator('.login-brand img').screenshot({ path: path.join(output, 'vistara-logo-login.png') });

    await page.goto(baseURL + '/app', { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('#page-title');
    await page.waitForFunction(() => window.echarts && window.gsap);
    await page.waitForTimeout(2400);
    if (!(await page.locator('[data-include-neu-det]').isVisible()) ||
        !(await page.getByText(/42 inspection\(s\) NEU-DET exclue/).isVisible())) {
      throw new Error('The NEU-DET exclusion label/count is not visible on the dashboard.');
    }
    await page.locator('[data-include-neu-det]').check();
    await page.getByText(/0 inspection\(s\) NEU-DET exclue/).waitFor();
    await page.locator('[data-include-neu-det]').uncheck();
    await page.getByText(/42 inspection\(s\) NEU-DET exclue/).waitFor();
    await page.screenshot({ path: path.join(output, 'dashboard-final.png'), fullPage: true });
    await page.locator('.brand img').screenshot({ path: path.join(output, 'vistara-logo-sidebar.png') });

    for (const [key, filename] of [
      ['inspect', 'inspection-final.png'],
      ['history', 'history-final.png'],
      ['equipment', 'equipment-final.png'],
      ['assistant', 'assistant-final.png'],
      ['models', 'models-final.png'],
      ['documents', 'documents-final.png'],
      ['analytics', 'analytics-final.png'],
    ]) {
      await page.locator(`[data-page-link="${key}"]`).click();
      await page.locator('#page-title').waitFor();
      await page.waitForTimeout(key === 'analytics' ? 2200 : 900);
      await page.screenshot({ path: path.join(output, filename), fullPage: true });
      if (key === 'analytics') {
        await page.locator('#analytics-defect-chart').scrollIntoViewIfNeeded();
        const target = await page.evaluate(() => {
          const node = document.querySelector('#analytics-defect-chart');
          const chart = window.echarts.getInstanceByDom(node);
          chart.on('click', params => { window.__analyticsClicked = { name: params.name, dataIndex: params.dataIndex }; });
          const labels = chart?.getOption()?.xAxis?.[0]?.data || [];
          const name = labels[0];
          if (!name) return null;
          const rect = node.getBoundingClientRect();
          const value = chart.getOption().series[0].data[0];
          const [x, y] = chart.convertToPixel({ seriesIndex: 0 }, [name, Number(value) / 2]);
          return { x: rect.left + x, y: rect.top + y, name: String(name), inside: chart.containPixel({ seriesIndex: 0 }, [x, y]) };
        });
        if (!target) throw new Error('Analytics defect chart has no clickable class.');
        process.stdout.write(`Analytics click test ${JSON.stringify(target)}\n`);
        await page.mouse.click(target.x, target.y);
        await page.waitForTimeout(700);
        const clickEvent = await page.evaluate(() => window.__analyticsClicked || null);
        if (!clickEvent || clickEvent.name !== target.name) throw new Error(`Chart click did not select ${target.name}: ${JSON.stringify(clickEvent)}`);
        await page.locator('.filter-chips').waitFor({ timeout: 3000 });
        const applied = await page.locator('.filter-chips').textContent();
        if (!applied.includes(target.name)) throw new Error(`Cross-filter did not select ${target.name}: ${applied}`);
        await page.locator('[data-action="clear-cross-filters"]').click();
      }
    }

    await page.goto(baseURL + '/static/vistara-icon.svg', { waitUntil: 'load' });
    await page.screenshot({ path: path.join(output, 'vistara-favicon-preview.png'), fullPage: true });
  } finally {
    await browser.close();
  }
}

main().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
