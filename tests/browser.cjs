const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

(async () => {
  const output = path.resolve(__dirname, '../test-results');
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ headless: true, ...(process.env.BROWSER_EXECUTABLE ? { executablePath: process.env.BROWSER_EXECUTABLE } : {}) });
  const base = process.env.PORTFOLIO_TEST_URL || pathToFileURL(path.resolve(__dirname, '../site') + path.sep).href;
  let errors = [];
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await context.newPage();
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(new URL('index.html', base).href);
    await page.getByRole('heading', {name: '把项目打开来看。'}).waitFor();
    await page.screenshot({path: path.join(output, 'portfolio-desktop.png'), fullPage: true});
    await page.locator('.source-link[data-source="apps/university"]').click();
    await page.getByRole('heading', {name:'知联 · 高校知识图谱平台'}).waitFor();
    await page.getByRole('link', {name:'返回作品集'}).click();
    await page.getByRole('link', {name:'体验教学全流程'}).click();
    await page.locator('#confirm-read').waitFor();
    await page.locator('#graph-search').fill('事务');
    assert.match(await page.locator('#search-status').textContent(), /找到 [1-9]/);
    await page.locator('#graph-search').fill('不存在的知识点');
    assert.match(await page.locator('#search-status').textContent(), /找到 0/);
    await page.getByRole('button', {name:'显示全部'}).click();
    await page.locator('[data-node="transaction"]').click();
    assert.equal(await page.locator('#mastery-count').textContent(), '0 / 12');
    await page.getByRole('button', {name:'查看先修路径'}).click();
    assert.equal(await page.locator('#show-path').getAttribute('aria-pressed'), 'true');
    await page.screenshot({path:path.join(output,'university-desktop.png'),fullPage:true});
    await page.goto(new URL('k12.html',base).href);
    await page.locator('[data-stage="L1"]').click();
    const first = await page.locator('#lesson-content').textContent();
    await page.locator('[data-stage="L4"]').click();
    assert.notEqual(await page.locator('#lesson-content').textContent(), first);
    await page.locator('[data-stage="L2"]').click();
    const correct = await page.evaluate(()=>window.LEARNING_DATA.modules[0].stages.L2.quiz.answer);
    const count = await page.locator('[data-answer]').count();
    await page.locator(`[data-answer="${(correct+1)%count}"]`).click();
    await page.locator('#submit-answer').click();
    assert.match(await page.locator('#quiz-feedback').textContent(),/再想一想/);
    assert.equal(await page.locator('[data-review]').count(),1);
    await page.getByRole('button',{name:'重新练习'}).click();
    await page.locator(`[data-answer="${correct}"]`).click();
    await page.locator('#submit-answer').click();
    assert.match(await page.locator('#quiz-feedback').textContent(),/回答正确/);
    assert.equal(await page.locator('#progress-count').textContent(),'1/10');
    assert.equal(await page.locator('[data-review]').count(),0);
    await page.reload();
    assert.equal(await page.locator('#progress-count').textContent(),'1/10');
    await page.locator('[data-stage="L3"]').click();
    assert.equal(await page.locator('#progress-count').textContent(),'0/10');
    await page.locator('[data-stage="L2"]').click();
    await page.screenshot({path:path.join(output,'k12-desktop.png'),fullPage:true});
    const downloadPromise = page.waitForEvent('download');
    await page.getByRole('button',{name:'导出学习记录'}).click();
    const download = await downloadPromise;
    assert.equal(download.suggestedFilename(),'learning-progress.json');
    await page.getByRole('button',{name:'重置学习'}).click();
    assert.equal(await page.locator('#progress-count').textContent(),'0/10');
    for(const route of ['index.html','university.html','k12.html','resume.html','project.html?project=k12']) {
      await page.setViewportSize({width:390,height:844});
      await page.goto(new URL(route,base).href);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`${route}: horizontal overflow`);
      if(route==='k12.html') {await page.locator('#module-select').selectOption('how_machine_learns');assert.match(await page.locator('#lesson-heading').textContent(),/机器/);}
      await page.screenshot({path:path.join(output,route.split('?')[0].replace('.html','-mobile.png')),fullPage:true});
    }
    await page.setViewportSize({width:1280,height:900});
    await page.goto(new URL('resume.html',base).href);
    await page.emulateMedia({media:'print'});
    await page.screenshot({path:path.join(output,'resume-print.png'),fullPage:true});
    assert.deepEqual(errors,[],'Browser JavaScript errors');
    console.log('PASS: portfolio navigation, graph search/path, K12 stage adaptation, grading, wrong-book recovery, persistence, export, mobile layout, print layout.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
