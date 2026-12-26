(() => {
  const data=window.LEARNING_DATA;
  if(!data?.modules?.length){document.getElementById('lesson-content').textContent='教学数据未加载，请刷新页面。';return;}
  const escape=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const storageKey='edulab.k12.progress.v1';
  let state={stage:'L2',module:data.modules[0].id,records:{}};
  try{const saved=JSON.parse(localStorage.getItem(storageKey)||'null');if(saved&&data.stages[saved.stage]&&data.modules.some(m=>m.id===saved.module)&&saved.records&&typeof saved.records==='object'&&!Array.isArray(saved.records)){state=saved;}}catch{}
  let selected=null,answered=false,nextId=null;
  const current=()=>data.modules.find(m=>m.id===state.module);
  const content=()=>current().stages[state.stage];
  const persist=()=>{try{localStorage.setItem(storageKey,JSON.stringify(state));}catch{document.getElementById('next-reason').textContent='浏览器未允许保存，进度只在本次页面中有效。';}};
  const recordKey=id=>`${state.stage}:${id}`;
  const records=()=>data.modules.map(m=>({m,r:state.records[recordKey(m.id)]}));
  function changeModule(id){if(!data.modules.some(m=>m.id===id))return;state.module=id;selected=null;answered=false;persist();render();}
  function render(){
    document.getElementById('stage-picker').innerHTML=Object.entries(data.stages).map(([id,s])=>`<button type="button" class="stage-button" data-stage="${id}" aria-pressed="${state.stage===id}">${escape(s.name)}</button>`).join('');
    document.querySelectorAll('[data-stage]').forEach(el=>el.addEventListener('click',()=>{state.stage=el.dataset.stage;selected=null;answered=false;persist();render();}));
    document.getElementById('module-list').innerHTML=data.modules.map((m,i)=>`<button type="button" class="module-button" data-module="${m.id}" aria-pressed="${state.module===m.id}"><small>${String(i+1).padStart(2,'0')}</small>${escape(m.title)}</button>`).join('');
    document.querySelectorAll('[data-module]').forEach(el=>el.addEventListener('click',()=>changeModule(el.dataset.module)));
    const select=document.getElementById('module-select');select.innerHTML=data.modules.map(m=>`<option value="${m.id}">${escape(m.title)}</option>`).join('');select.value=state.module;
    const m=current(),c=content(),s=data.stages[state.stage];
    document.getElementById('lesson-heading').innerHTML=`<span class="tag orange-tag">${escape(s.name)} · ${escape(s.grades)}</span><h2>${escape(m.title)}</h2><p>${escape(m.summary)}</p>`;
    document.getElementById('lesson-content').textContent=c.explanation;
    document.getElementById('knowledge-points').innerHTML=m.points.map(p=>`<span>${escape(p)}</span>`).join('');
    document.getElementById('quiz-question').textContent=c.quiz.question;
    document.getElementById('quiz-options').innerHTML=c.quiz.options.map((option,i)=>`<button type="button" class="quiz-option" data-answer="${i}" aria-pressed="false"><span>${String.fromCharCode(65+i)}</span>${escape(option)}</button>`).join('');
    document.querySelectorAll('[data-answer]').forEach(el=>el.addEventListener('click',()=>{if(answered)return;selected=Number(el.dataset.answer);document.querySelectorAll('[data-answer]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.answer)===selected));document.getElementById('submit-answer').disabled=false;}));
    document.getElementById('submit-answer').disabled=true;document.getElementById('submit-answer').hidden=false;
    document.getElementById('retry-answer').hidden=true;document.getElementById('quiz-feedback').hidden=true;
    renderProgress();
  }
  function renderProgress(){
    const rows=records(),passed=rows.filter(({r})=>r?.passed).length,wrong=rows.filter(({r})=>r?.lastCorrect===false);
    document.getElementById('progress-stage').textContent=data.stages[state.stage].name;
    document.getElementById('progress-count').textContent=`${passed}/${data.modules.length}`;
    document.getElementById('progress-ring').style.setProperty('--progress',`${passed/data.modules.length*100}%`);
    const target=wrong.find(({m})=>m.id!==state.module)||rows.find(({m,r})=>m.id!==state.module&&!r?.passed)||wrong[0]||rows.find(({r})=>!r?.passed);
    nextId=target?.m.id||data.modules[0].id;
    document.getElementById('next-title').textContent=target?.m.title||'已完成本学段的示例练习';
    document.getElementById('next-reason').textContent=target?(target.r?.lastCorrect===false?'优先复习最近答错的模块，再做一次练习。':'继续探索一个尚未通过练习的知识模块。'):'可以切换学段，比较同一概念在不同阶段的讲解。';
    document.getElementById('next-module').textContent=target?'开始下一模块 →':'回到第一模块 →';
    document.getElementById('wrong-list').innerHTML=wrong.length?wrong.map(({m})=>`<li><button type="button" data-review="${m.id}">${escape(m.title)} ↗</button></li>`).join(''):'<li>当前没有待复习的错题。</li>';
    document.querySelectorAll('[data-review]').forEach(el=>el.addEventListener('click',()=>changeModule(el.dataset.review)));
  }
  document.getElementById('module-select').addEventListener('change',e=>changeModule(e.target.value));
  document.getElementById('submit-answer').addEventListener('click',()=>{
    if(selected===null||answered)return;answered=true;
    const q=content().quiz,correct=String(selected)===String(q.answer),key=recordKey(state.module),previous=state.records[key]||{};
    state.records[key]={passed:Boolean(previous.passed)||correct,lastCorrect:correct,attempts:(Number(previous.attempts)||0)+1,updatedAt:new Date().toISOString()};persist();
    document.querySelectorAll('[data-answer]').forEach(el=>el.disabled=true);
    const feedback=document.getElementById('quiz-feedback');feedback.hidden=false;feedback.className=`quiz-feedback${correct?'':' wrong'}`;
    feedback.textContent=correct?`✓ 回答正确。${q.hint||'试着用自己的例子再解释一次这个概念。'}`:`再想一想。正确答案是 ${String.fromCharCode(65+Number(q.answer))}：${q.options[Number(q.answer)]}。${q.hint||'回看上面的讲解，再练习一次。'}`;
    document.getElementById('submit-answer').hidden=true;document.getElementById('retry-answer').hidden=false;renderProgress();
  });
  document.getElementById('retry-answer').addEventListener('click',()=>{selected=null;answered=false;render();});
  document.getElementById('next-module').addEventListener('click',()=>changeModule(nextId));
  document.getElementById('reset-learning').addEventListener('click',()=>{state.records={};selected=null;answered=false;persist();render();});
  document.getElementById('export-progress').addEventListener('click',()=>{
    const report={kind:'K12 离线演示学习记录',exportedAt:new Date().toISOString(),note:'浏览器本地练习结果，不代表学习效果评测。',...state};
    const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='learning-progress.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  render();
})();
