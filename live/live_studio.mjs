/* Live Studio test (23 Dec 2026): the deployed Studio (GitHub Pages) against the deployed solver, no mocks.
 * Each new panel is opened and filled, and the real answer is read from the page. Prints every panel's text. */
import { chromium } from 'playwright';
const URL = process.env.STUDIO || 'https://praditya0830-ai.github.io/Idris-studio/';
const browser = await chromium.launch({ channel: 'chrome', args: ['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } }); page.setDefaultTimeout(240000);
const errs = []; page.on('pageerror', (e) => errs.push(e.message));
const res = []; const check = (n, ok, d) => { res.push([!!ok, n]); console.log((ok ? '  ok   ' : '  FAIL ') + n + ' :: ' + String(d).replace(/\s+/g, ' ').slice(0, 500)); };
await page.goto(URL + '?v=' + Date.now()); await page.waitForFunction(() => !!window.__idris && !!window.__idris.tools && !!window.__idris.tools.shaftDesignTool, null, { timeout: 120000 });
await page.evaluate(() => { const h = document.querySelector('#home'); if (h) h.remove(); document.body.classList.remove('at-home'); });
const txt = (s) => page.evaluate((x) => (document.querySelector(x) || {}).innerText || '', s);
const esc = async () => { await page.keyboard.press('Escape'); await page.waitForTimeout(200); };
const T = (n) => page.evaluate((x) => window.__idris.tools[x](), n);

await T('shaftDesignTool');
for (const [id, v] of [['#shTorque', '20'], ['#shRpm', '6000'], ['#shDp', '28'], ['#shDg', '112'], ['#shB', '24.5'], ['#shM', '1.75']]) await page.fill(id, v);
await page.click('#shGo'); await page.waitForSelector('#shOut [data-shaft], #shErr'); let t = await txt('#shOut');
check('Shaft Design (live)', /\b6[023]\d\d\b/.test(t) && !/shErr/.test(t), t); await esc();

await T('engBenchTool'); await page.fill('#ebQ', 'preload dan torsi pengencangan baut M10 kelas 8.8'); await page.click('#ebGo');
await page.waitForFunction(() => (document.querySelector('#ebOut') || {}).innerText.length > 20); t = await txt('#ebOut');
check('Engineering Bench (live)', /N|MPa|N·m/.test(t) && !/HTTP 4|HTTP 5/.test(t), t); await esc();

await T('targetCheckTool'); await page.fill('#tcQ', 'buat 20% lebih ringan'); await page.click('#tcGo');
await page.waitForFunction(() => (document.querySelector('#tcOut') || {}).innerText.length > 10); t = await txt('#tcOut');
check('Target Check (live)', t.length > 10 && !/HTTP [45]\d\d/.test(t), t); await esc();

await T('holeSizeTool'); await page.fill('#hsD', '9'); await page.click('#hsGo'); await page.waitForSelector('#hsList, #hsOut .warnbox'); t = await txt('#hsOut');
check('Hole → Bolt Size (live)', /M8/.test(t), t); await esc();

await T('provenReportsTool'); await page.waitForFunction(() => /(Proven|terbukti)/.test((document.querySelector('#prOut') || {}).innerText || '')); t = await txt('#prOut');
await page.click('#prReports'); await page.waitForFunction(() => /(reports|Laporan)/i.test((document.querySelector('#prOut') || {}).innerText || '')); const t2 = await txt('#prOut');
check('Proven Designs & Reports (live)', !/HTTP [45]\d\d/.test(t + t2), t + ' || ' + t2); await esc();

await T('serverStatusTool'); await page.waitForSelector('#ssOut [data-fea], #ssOut .warnbox.bad', { timeout: 240000 }); t = await txt('#ssOut');
check('Solver Status (live)', /OCCT/.test(t), t); await esc();

await page.evaluate(() => { window.__idris.state.part = { name: 'Plate', material: 'steel', features: [{ type: 'shape', p: { kind: 'box', L: 100, W: 60, H: 10 } }] }; });
await T('serverRebuildTool'); await page.waitForSelector('#srChecks, #srErr, #srNoKernel', { timeout: 240000 }); t = await txt('#srOut');
check('Rebuild on the Solver (live)', /60[ .,]?000/.test(t) && !/srErr/.test(t), t); await esc();

check('no page error', !errs.length, errs.slice(0, 3).join(' | '));
await browser.close();
const f = res.filter((x) => !x[0]); console.log(`\nlive studio: ${res.length - f.length}/${res.length} passed against ${URL}`); process.exit(f.length ? 1 : 0);
