const { chromium } = require('playwright-core');

async function main() {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:8000/app');
    await page.locator('[data-page-link="documents"]').click();
    await page.locator('#doc-query').fill('Quels dangers OSHA 1910.212 pour les machines ?');
    await page.locator('#doc-search button[type="submit"]').click();
    const source = page.locator('.source-link').first();
    await source.waitFor({ state: 'visible', timeout: 15_000 });
    const label = await source.locator('strong').textContent();
    await source.click();
    await page.locator('#modal').waitFor({ state: 'visible', timeout: 15_000 });
    const passage = await page.locator('#modal blockquote').textContent();
    if (!passage.includes('point d’opération')) {
      throw new Error('La référence ouverte ne contient pas le passage attendu.');
    }
    const externalSource = page.locator('#modal a[href="https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.212"]');
    if (!(await externalSource.isVisible())) {
      throw new Error('Le lien vers la source primaire OSHA est absent ou non cliquable.');
    }
    console.log(JSON.stringify({ search_result: label, reference_opened: true,
      passage_contains_expected_fact: true, external_source_link_visible: true }));
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
