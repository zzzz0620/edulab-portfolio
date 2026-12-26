const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const startServer = require('./static-server.cjs');

(async () => {
  const template = fs.readFileSync(path.resolve(__dirname,'../apps/university/knowledge/templates/student.html'),'utf8');
  for (const match of template.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) {
    if (match[1].trim()) new vm.Script(match[1].replace(/{{[\s\S]*?}}/g,'0'));
  }
  const server = await startServer(path.resolve(__dirname,'../site'));
  const browser = await chromium.launch({headless:true,...(process.env.BROWSER_EXECUTABLE?{executablePath:process.env.BROWSER_EXECUTABLE}:{})});
  try {
    const page=await browser.newPage();const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(server.base);
    await page.setContent('<main id="popup"></main><span id="masteredBadge"></span>');
    await page.evaluate(()=>{
      window.graphData={nodes:[{id:'transaction',name:'事务',content:'多项操作整体成功或回滚。'}]};
      window.currentCourse='database';window.masteredIds=new Set();
      window.showPopupHtml=(title,body)=>{document.getElementById('popup').innerHTML=body;};
      window.showPopup=()=>{};window.getCookie=()=>'';
      window.updateMasteredDropdown=()=>{};window.loadPersonalStats=()=>{};window.renderGraph=()=>{};
    });
    await page.addScriptTag({path:path.resolve(__dirname,'../apps/university/knowledge/static/js/node-learning.js')});
    await page.route('**/study/node/start/',route=>route.fulfill({json:{attempt_id:'example-attempt',pass_score:80,questions:[0,1].map(i=>({stem:'理解题 '+i,options:['A','B','C','D'].map(key=>({key,text:'选项 '+key}))}))}}));
    let passed=false;
    await page.route('**/study/node/submit/',route=>route.fulfill({json:{passed,score:passed?100:50,kp_id:'transaction',course_id:'database',feedback:[{correct:true,answer:'A'},{correct:passed,answer:'C'}]}}));
    await page.evaluate(()=>openKnowledgeLesson('transaction'));
    assert.equal(await page.locator('#node-quiz-start').isDisabled(),true);
    assert.match(await page.getByRole('link',{name:'哔哩哔哩'}).getAttribute('href'),/keyword=/);
    await page.locator('#node-read-confirmed').check();
    await page.locator('#node-quiz-start').click();
    await page.locator('[name="node-answer-0"][value="A"]').check();
    await page.locator('[name="node-answer-1"][value="B"]').check();
    await page.getByRole('button',{name:'提交小测'}).click();
    await page.getByText(/尚未通过，请复习/).waitFor();
    assert.equal(await page.evaluate(()=>masteredIds.size),0);
    passed=true;
    await page.getByRole('button',{name:'重新测验'}).click();
    await page.locator('[name="node-answer-0"][value="A"]').check();
    await page.locator('[name="node-answer-1"][value="C"]').check();
    await page.getByRole('button',{name:'提交小测'}).click();
    await page.getByText(/通过小测，知识点已点亮/).waitFor();
    assert.equal(await page.evaluate(()=>masteredIds.has('transaction')),true);
    assert.equal(await page.locator('#masteredBadge').textContent(),'✅ 已掌握: 1');
    assert.deepEqual(errors,[]);
    console.log('PASS: Django graph script syntax, lesson/resource links, read confirmation, failed/passed server results and graph completion.');
  } finally {await browser.close();await server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
