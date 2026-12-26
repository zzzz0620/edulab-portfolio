const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const serve = require('./static-server.cjs');

function samplePdf() {
  const stream='BT /F1 12 Tf 50 750 Td (Data Warehouse: A system that stores organized historical data for analysis.) Tj ET';
  const objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`];
  let pdf='%PDF-1.4\n',offsets=[0];objects.forEach((obj,i)=>{offsets.push(Buffer.byteLength(pdf));pdf+=`${i+1} 0 obj\n${obj}\nendobj\n`;});
  const xref=Buffer.byteLength(pdf);pdf+=`xref\n0 6\n0000000000 65535 f \n`+offsets.slice(1).map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('')+`trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return Buffer.from(pdf);
}

(async()=>{
  const host=process.env.PORTFOLIO_TEST_URL ? {base:process.env.PORTFOLIO_TEST_URL.replace(/\/?$/, '/'),close:async()=>{}} : await serve(path.resolve(__dirname,'../site'));
  const browser=await chromium.launch({headless:true,...(process.env.BROWSER_EXECUTABLE?{executablePath:process.env.BROWSER_EXECUTABLE}:{})});
  const output=path.resolve(__dirname,'../test-results');fs.mkdirSync(output,{recursive:true});
  try {
    const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(host.base+'university.html');
    assert.equal(await page.locator('#mastery-count').textContent(),'0 / 12');
    assert.equal(await page.locator('#toggle-mastery').count(),0);
    await page.locator('#tab-upload').click();
    const text='# 视图\n视图是基于查询定义的虚拟表，可以简化查询并提供不同的数据视角。\n前置：SQL 查询\n\n# 缓存\n缓存把常用数据暂时保存在访问更快的位置，可以减少重复读取的成本。\n前置：数据库基础';
    await page.locator('#course-file').setInputFiles({name:'课程笔记.txt',mimeType:'text/plain',buffer:Buffer.from(text)});
    await page.locator('[data-candidate]').first().waitFor();
    assert.equal(await page.locator('[data-candidate]').count(),2);
    await page.screenshot({path:path.join(output,'university-upload.png'),fullPage:true});
    await page.locator('#confirm-import').click();
    assert.match(await page.locator('#node-count').textContent(),/^14/);
    assert.match(await page.locator('#node-detail').textContent(),/课程笔记.txt/);
    await page.locator('#resource-query').fill('数据库 视图');await page.locator('#update-resources').click();
    const link=await page.locator('[data-resource="bilibili"]').getAttribute('href');
    assert.equal(new URL(link).searchParams.get('keyword'),'数据库 视图');
    await context.route('https://search.bilibili.com/**',route=>route.fulfill({contentType:'text/html',body:'<p>Test placeholder for external learning destination</p>'}));
    const popup=context.waitForEvent('page');await page.locator('[data-resource="bilibili"]').click();await (await popup).close();
    assert.equal(await page.locator('#mastery-count').textContent(),'0 / 14');
    await page.locator('#confirm-read').check();await page.locator('#start-node-quiz').click();
    await page.locator('[name="node-0"][value="0"]').check();await page.locator('[name="node-1"][value="0"]').check();await page.locator('#submit-node-quiz').click();
    assert.match(await page.locator('#node-quiz-feedback').textContent(),/未通过/);assert.equal(await page.locator('#mastery-count').textContent(),'0 / 14');
    await page.locator('#retry-node-quiz').click();await page.locator('[name="node-0"][value="1"]').check();await page.locator('[name="node-1"][value="2"]').check();await page.locator('#submit-node-quiz').click();
    assert.match(await page.locator('#node-quiz-feedback').textContent(),/已点亮/);assert.equal(await page.locator('#mastery-count').textContent(),'1 / 14');
    await page.reload();assert.equal(await page.locator('#mastery-count').textContent(),'1 / 14');
    await page.locator('#active-learner').selectOption('learner-b');assert.equal(await page.locator('#mastery-count').textContent(),'0 / 14');
    await page.locator('#active-learner').selectOption('learner-a');
    await page.locator('#tab-upload').click();await page.locator('#source-text').fill(text);await page.locator('#extract-nodes').click();await page.locator('#confirm-import').click();assert.match(await page.locator('#node-count').textContent(),/^14/);
    await page.locator('#tab-upload').click();
    const docx=await page.evaluate(async()=>{const zip=new JSZip();zip.file('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>缓冲池</w:t></w:r></w:p><w:p><w:r><w:t>缓冲池用于在内存中暂存数据库页面，从而减少磁盘页面的重复读取。</w:t></w:r></w:p></w:body></w:document>');return [...await zip.generateAsync({type:'uint8array'})];});
    await page.locator('#course-file').setInputFiles({name:'课程.docx',mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer:Buffer.from(docx)});
    await page.locator('[data-name]').first().waitFor();assert.equal(await page.locator('[data-name]').first().inputValue(),'缓冲池');
    await page.locator('#course-file').setInputFiles({name:'notes.pdf',mimeType:'application/pdf',buffer:samplePdf()});
    await page.waitForFunction(()=>document.getElementById('source-text').value.includes('Data Warehouse'),{timeout:20000});
    assert.match(await page.locator('#file-status').textContent(),/识别/);
    await page.locator('#course-file').setInputFiles({name:'empty.txt',mimeType:'text/plain',buffer:Buffer.alloc(0)});await page.waitForFunction(()=>document.getElementById('file-status').textContent.includes('文件为空'));

    await page.locator('[data-role="teacher"]').click();await page.locator('#assignment-title').fill('数据库随堂测验');await page.locator('#assignment-node-picker input[value="sql"]').check();await page.locator('#assignment-node-picker input[value="transaction"]').check();await page.locator('#build-paper').click();
    assert.equal(await page.locator('[data-paper-question]').count(),2);
    await page.locator('details.custom-question summary').click();await page.locator('#custom-stem').fill('课程资料应先经过哪个步骤再加入图谱？');await page.locator('#custom-a').fill('核对抽取结果');await page.locator('#custom-b').fill('直接点亮所有节点');await page.locator('#add-question').click();assert.equal(await page.locator('[data-paper-question]').count(),3);
    await page.locator('#save-assignment-draft').click();assert.match(await page.locator('#assignment-list').textContent(),/草稿/);
    await page.locator('[data-role="student"]').click();assert.equal(await page.locator('[data-task-card]').count(),0);
    await page.locator('[data-role="teacher"]').click();await page.locator('[data-publish-task]').click();
    await page.locator('[data-role="student"]').click();await page.locator('#active-learner').selectOption('learner-c');assert.equal(await page.locator('[data-task-card]').count(),0);
    await page.locator('#active-learner').selectOption('learner-a');await page.locator('[data-open-task]').click();
    await page.locator('[name="task-0"][value="1"]').check();await page.locator('[name="task-1"][value="0"]').check();await page.locator('[name="task-2"][value="0"]').check();await page.locator('#student-task-form button[type="submit"]').click();assert.match(await page.locator('.task-feedback').textContent(),/100/);
    await page.locator('[data-role="teacher"]').click();assert.match(await page.locator('#assignment-list').textContent(),/1 \/ 2/);await page.locator('[data-open-task]').click();assert.match(await page.locator('#task-detail').textContent(),/学生 B.*未提交/s);
    await page.screenshot({path:path.join(output,'university-teacher.png'),fullPage:true});
    await page.locator('#assignment-class').selectOption('db-b');await page.locator('#assignment-type').selectOption('homework');await page.locator('#assignment-title').fill('事务案例分析');await page.locator('#assignment-description').fill('用转账场景说明事务的原子性。');await page.locator('#publish-assignment').click();
    await page.locator('[data-role="student"]').click();await page.locator('#active-learner').selectOption('learner-c');await page.locator('[data-open-task]').click();await page.locator('#homework-response').fill('扣款和入账应该同时成功；若一步失败，应整体回滚。');await page.locator('#student-task-form button[type="submit"]').click();assert.match(await page.locator('.task-feedback').textContent(),/等待教师批改/);
    await page.locator('[data-role="teacher"]').click();await page.locator('[data-task-card]').filter({hasText:'事务案例分析'}).locator('[data-open-task]').click();await page.locator('[data-grade-user="learner-c"] [name="score"]').fill('88');await page.locator('[data-grade-user="learner-c"] [name="feedback"]').fill('理解正确，可以进一步说明事务回滚。');await page.locator('[data-grade-user="learner-c"] button').click();
    await page.locator('[data-role="student"]').click();await page.locator('[data-open-task]').click();assert.match(await page.locator('.task-feedback').textContent(),/88.*理解正确/s);
    await page.locator('#active-learner').selectOption('learner-a');await page.locator('#tab-learn').click();await page.locator('[data-select-node]').filter({hasText:'视图'}).click();await page.screenshot({path:path.join(output,'university-desktop.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    for(const tab of ['learn','upload','classroom']){await page.locator('#tab-'+tab).click();assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'mobile overflow '+tab);await page.screenshot({path:path.join(output,'teaching-'+tab+'-mobile.png'),fullPage:true});}
    await page.locator('#reset-workspace').click();await page.locator('#cancel-reset').click();await page.locator('#tab-learn').click();assert.equal(await page.locator('#mastery-count').textContent(),'1 / 14');
    await page.locator('#reset-workspace').click();await page.locator('#confirm-reset').click();await page.locator('#mastery-count').waitFor();assert.equal(await page.locator('#mastery-count').textContent(),'0 / 12');
    assert.deepEqual(errors,[]);
    console.log('PASS: TXT/DOCX/PDF parsing, import review/deduplication, learning links, failed/passed quiz gating, persistence, learner isolation, teacher question authoring, draft/publish, class-scoped assignments, auto grading, manual feedback, mobile layouts, reset confirmation.');
  } finally {await browser.close();await host.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
