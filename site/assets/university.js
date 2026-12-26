(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clone = value => JSON.parse(JSON.stringify(value));
  const key = 'edulab.university.workflow.v2';
  const learners = [{id:'learner-a',name:'学生 A',classId:'db-a'},{id:'learner-b',name:'学生 B',classId:'db-a'},{id:'learner-c',name:'学生 C',classId:'db-b'}];
  const classrooms = [{id:'db-a',name:'数据库一班'},{id:'db-b',name:'数据库二班'}];
  const fresh = () => ({version:2,nodes:clone(UNIVERSITY_DATA.nodes),edges:clone(UNIVERSITY_DATA.edges),sources:[],progress:{},assignments:[],submissions:{},role:'student',learner:'learner-a'});
  let state = fresh();
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (saved?.version === 2 && Array.isArray(saved.nodes) && saved.nodes.length && saved.nodes.length <= 60 && Array.isArray(saved.edges) && Array.isArray(saved.sources) && Array.isArray(saved.assignments) && saved.progress && saved.submissions && learners.some(l=>l.id===saved.learner)) {
      state=saved;
      state.nodes=state.nodes.filter(n=>n && /^[A-Za-z0-9_-]+$/.test(n.id) && typeof n.name==='string' && typeof n.text==='string');
      if(!state.nodes.length)state=fresh();
      state.edges=state.edges.filter(e=>Array.isArray(e)&&e.length===2&&e.every(id=>state.nodes.some(n=>n.id===id)));
    }
  } catch {}
  let selected=state.nodes.some(n=>n.id==='sql')?'sql':state.nodes[0].id, panel='learn', query='', pathMode=false;
  let candidates=[], paper=[], quiz=[], activeTask=null, readingSequence=0;
  const node = id => state.nodes.find(n=>n.id===id);
  const learner = () => learners.find(l=>l.id===state.learner);
  const classroomName = id => classrooms.find(c=>c.id===id)?.name || '';
  const status = text => {$('workspace-status').textContent=text;};
  const persist = () => {try{localStorage.setItem(key,JSON.stringify(state));}catch{status('浏览器未能保存记录。请导出或清理本地空间；本页仍可继续体验。');}};
  const identity = () => 'id-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8);
  const progress = id => state.progress[`${state.learner}:${id}`] || {};
  function updateProgress(id, values){const k=`${state.learner}:${id}`;state.progress[k]={...progress(id),...values};persist();}
  const submitted = (task, user=state.learner) => state.submissions[`${task.id}:${user}`];
  const expired = task => Boolean(task.deadline && new Date(task.deadline).getTime()<Date.now());
  const date = value => value ? new Date(value).toLocaleString('zh-CN',{hour12:false}) : '不限截止时间';
  const studentTasks = () => state.assignments.filter(t=>t.published && t.classId===learner().classId);
  function showPanel(value){
    panel=value;
    document.querySelectorAll('.workflow-panel').forEach(el=>el.hidden=el.id!==`panel-${value}`);
    document.querySelectorAll('[data-panel]').forEach(el=>{el.classList.toggle('active',el.dataset.panel===value);if(el.getAttribute('role')==='tab')el.setAttribute('aria-selected',String(el.dataset.panel===value));});
    if(value==='classroom')renderClassroom();
  }
  function syncRole(){
    document.querySelectorAll('[data-role]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.role===state.role)));
    $('active-learner').value=state.learner;
    $('teacher-workspace').hidden=state.role!=='teacher';
  }
  function prerequisites(id, seen=new Set(), result=[]){
    seen.add(id);
    for(const [from,to] of state.edges)if(to===id&&!seen.has(from)){prerequisites(from,seen,result);result.push(from);}
    return [...new Set(result)];
  }
  function coordinates(){
    if(state.nodes.length<=12)return state.nodes.map(n=>({...n}));
    const count=state.nodes.length, cols=Math.ceil(Math.sqrt(count*1.4)), rows=Math.ceil(count/cols);
    return state.nodes.map((n,i)=>({...n,x:65+(i%cols)*550/Math.max(1,cols-1),y:50+Math.floor(i/cols)*390/Math.max(1,rows-1)}));
  }
  function drawGraph(){
    const placed=coordinates(), parents=new Set([...prerequisites(selected),selected]);
    const found=new Set(state.nodes.filter(n=>(n.name+' '+n.text+' '+n.category).toLowerCase().includes(query.toLowerCase())).map(n=>n.id));
    $('knowledge-graph').innerHTML='<defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="#9faf9b"/></marker></defs>'+state.edges.map(([a,b])=>{
      const s=placed.find(n=>n.id===a),t=placed.find(n=>n.id===b);if(!s||!t)return '';
      const dx=t.x-s.x,dy=t.y-s.y,d=Math.hypot(dx,dy)||1,active=pathMode&&parents.has(a)&&parents.has(b);
      return `<line x1="${s.x+dx/d*31}" y1="${s.y+dy/d*31}" x2="${t.x-dx/d*34}" y2="${t.y-dy/d*34}" stroke="${active?'#c65d35':'#c3ceba'}" stroke-width="${active?2.5:1.2}" opacity="${pathMode&&!active?.18:.8}" marker-end="url(#arrow)"/>`;
    }).join('')+placed.map(n=>{
      const passed=Boolean(progress(n.id).passed), current=n.id===selected, dim=(query&&!found.has(n.id))||(pathMode&&!parents.has(n.id));
      return `<g role="button" tabindex="0" aria-label="${esc(n.name)}${passed?'，小测通过，已点亮':''}" aria-pressed="${current}" data-node="${n.id}" class="graph-node ${current?'selected':''} ${dim?'dim':''} ${passed?'passed':''}"><circle cx="${n.x}" cy="${n.y}" r="30" fill="${passed?'#b8d29d':current?'#294f44':'#f1f5e9'}" stroke="${passed?'#5e8748':'#aabe9c'}"/><text x="${n.x}" y="${n.y+4}" text-anchor="middle" font-family="sans-serif" font-size="${n.name.length>6?9:11}" fill="${current&&!passed?'#fffef9':'#294f44'}">${esc(n.name.length>9?n.name.slice(0,8)+'…':n.name)}</text>${passed?`<text x="${n.x+21}" y="${n.y-20}" fill="#426339" font-size="15">✓</text>`:''}</g>`;
    }).join('');
    $('knowledge-graph').querySelectorAll('[data-node]').forEach(el=>{
      el.addEventListener('click',()=>selectNode(el.dataset.node));
      el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();selectNode(el.dataset.node);$('knowledge-graph').querySelector(`[data-node="${el.dataset.node}"]`)?.focus();}});
    });
    $('graph-node-list').innerHTML=state.nodes.filter(n=>found.has(n.id)).map(n=>`<button type="button" data-select-node="${n.id}" class="${progress(n.id).passed?'passed':''}" aria-pressed="${n.id===selected}">${esc(n.name)}${progress(n.id).passed?' ✓':''}</button>`).join('');
    $('graph-node-list').querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>selectNode(b.dataset.selectNode)));
    $('search-status').textContent=query?`找到 ${found.size} 个匹配知识点${found.size?'，选择节点开始学习。':'，可以通过资料入图添加新的内容。'}`:pathMode?'已高亮当前知识点的先修关系。':'点击节点查看讲解和资源；小测通过后节点自动点亮。';
    $('node-count').innerHTML=`${state.nodes.length}<span>个概念</span>`;
    $('mastery-count').textContent=`${state.nodes.filter(n=>progress(n.id).passed).length} / ${state.nodes.length}`;
    $('assignment-count').innerHTML=`${studentTasks().filter(t=>!submitted(t)).length}<span>项任务</span>`;
  }
  function selectNode(id){if(!node(id))return;selected=id;quiz=[];drawGraph();renderNode();renderStudy();}
  function renderNode(){
    const n=node(selected),p=progress(selected),pre=prerequisites(selected);
    $('node-stage').textContent=p.passed?'已点亮':p.read?'已学习，待检测':p.opened?'学习中':'待学习';
    $('node-detail').innerHTML=`<span class="tag">${esc(n.category||'导入知识点')}</span><h2>${esc(n.name)}</h2><p>${esc(n.text)}</p>${n.example?`<h3>用一个例子理解</h3><p>${esc(n.example)}</p>`:''}<div class="source-citation">资料来源：${esc(n.source||'数据库课程示例')}<br>${esc(n.evidence||'示例课程节点；可以在“资料解析入图”中导入自己的内容。')}</div><h3>先修知识</h3>${pre.length?`<ol class="path-list">${pre.map(id=>`<li>${esc(node(id)?.name||id)}${progress(id).passed?' ✓':''}</li>`).join('')}</ol>`:'<p>资料中未指定先修知识。</p>'}${p.passed?`<div class="node-score">✓ 小测已通过 · 最高 ${p.bestScore} 分</div>`:''}<button type="button" class="button dark" id="go-study">${p.passed?'复习资源 / 再次小测':'学习资源与知识点小测'} ↓</button>`;
    $('go-study').addEventListener('click',()=>$('study-panel').scrollIntoView({behavior:'smooth',block:'start'}));
  }
  function renderResources(){
    const term=$('resource-query').value.trim()||node(selected).name,encoded=encodeURIComponent(term);
    const resources=[['bilibili','哔哩哔哩','视频课程与知识点讲解',`https://search.bilibili.com/all?keyword=${encoded}`],['mooc','中国大学 MOOC','高校课程与专题内容',`https://www.icourse163.org/search.htm?search=${encoded}`],['xuetang','学堂在线','公开课程与延伸学习',`https://www.xuetangx.com/search?query=${encoded}`]];
    $('resource-links').innerHTML=resources.map(([id,name,desc,url])=>`<a class="resource-link" data-resource="${id}" href="${esc(url)}" target="_blank" rel="noopener noreferrer"><div><strong>${name}</strong><small>${desc} · ${esc(term)}</small></div><span>↗</span></a>`).join('');
    $('resource-links').querySelectorAll('a').forEach(a=>a.addEventListener('click',()=>{updateProgress(selected,{opened:true,lastResource:a.dataset.resource});$('resource-status').textContent='已打开学习平台搜索页。学习完成后请自行勾选学习确认，再参加小测。';renderNode();}));
  }
  function renderStudy(){
    const n=node(selected),p=progress(selected);
    $('study-title').textContent=n.name+' · 学习与检测';
    $('study-result-badge').textContent=p.passed?'✓ 已通过检测，节点已点亮':'小测通过后自动点亮';
    $('resource-query').value=n.name;
    $('confirm-read').checked=Boolean(p.read);$('start-node-quiz').disabled=!p.read;
    $('node-quiz-questions').innerHTML='<p class="empty-state">完成左侧学习确认后，开始当前知识点的小测。</p>';
    $('submit-node-quiz').hidden=true;$('node-quiz-feedback').hidden=true;$('retry-node-quiz').hidden=true;
    $('resource-status').textContent='外链打开对应平台的搜索结果。网站无法得知你是否看完视频。';
    renderResources();
  }
  function questionMarkup(questions,prefix,answers={}){
    return questions.map((q,i)=>`<fieldset class="quiz-question"><legend>${i+1}. ${esc(q.stem)}</legend>${q.options.map((opt,j)=>`<label class="quiz-choice"><input type="radio" name="${prefix}-${i}" value="${j}" ${String(answers[i])===String(j)?'checked':''} required><span>${String.fromCharCode(65+j)}. ${esc(opt)}</span></label>`).join('')}</fieldset>`).join('');
  }
  function grade(questions,answers){const rows=questions.map((q,i)=>({ok:Number(answers[i])===q.answer,q}));return {score:Math.round(rows.filter(r=>r.ok).length/questions.length*100),rows};}
  function startQuiz(){
    if(!progress(selected).read)return;
    quiz=UniversityQuiz.questions(node(selected),state.nodes);
    if(!quiz.length){status('当前资料的正文不足以出题，请回到资料入图补充概念说明。');return;}
    $('node-quiz-questions').innerHTML=questionMarkup(quiz,'node');$('submit-node-quiz').hidden=false;$('node-quiz-feedback').hidden=true;$('retry-node-quiz').hidden=true;
  }
  $('node-quiz-form').addEventListener('submit',e=>{
    e.preventDefault();if(!quiz.length||!progress(selected).read)return;
    const data=new FormData(e.currentTarget),answers=quiz.map((_,i)=>data.get(`node-${i}`));
    if(answers.some(a=>a===null)){status('请完成全部题目后再提交。');return;}
    const result=grade(quiz,answers),p=progress(selected),passed=result.score>=80;
    updateProgress(selected,{passed:Boolean(p.passed)||passed,bestScore:Math.max(p.bestScore||0,result.score),lastScore:result.score,attempts:(p.attempts||0)+1,completedAt:passed?new Date().toISOString():p.completedAt});
    $('node-quiz-feedback').hidden=false;$('node-quiz-feedback').className='quiz-feedback'+(passed?'':' wrong');
    $('node-quiz-feedback').innerHTML=`<strong>${passed?'✓ 小测通过，知识点已点亮！':'本次未通过，请复习后再试。'} ${result.score} 分</strong><ul>${result.rows.map((r,i)=>`<li>第 ${i+1} 题：${r.ok?'正确':'正确答案 '+String.fromCharCode(65+r.q.answer)}。${esc(r.q.explanation)}</li>`).join('')}</ul>`;
    $('node-quiz-questions').querySelectorAll('input').forEach(input=>input.disabled=true);
    $('submit-node-quiz').hidden=true;$('retry-node-quiz').hidden=false;
    $('study-result-badge').textContent=progress(selected).passed?'✓ 已通过检测，节点已点亮':'未通过，请继续复习';drawGraph();renderNode();
  });

  function renderCandidates(){
    const names=[...new Set([...state.nodes.map(n=>n.name),...candidates.map(n=>n.name)])];
    $('candidate-count').textContent=`${candidates.length} 个候选知识点`;
    $('candidate-list').innerHTML=candidates.length?candidates.map((c,i)=>`<article class="candidate-item" data-candidate="${i}"><div class="candidate-title"><input type="checkbox" aria-label="导入候选 ${i+1}" data-keep checked><input type="text" class="form-input" data-name aria-label="知识点名称 ${i+1}" maxlength="40" value="${esc(c.name)}"></div><p class="candidate-evidence">原文：${esc(c.evidence)}</p><label class="field-label">知识点说明<textarea data-text rows="3" maxlength="1800">${esc(c.text)}</textarea></label><label class="field-label">先修知识<select data-prerequisite><option value="">不指定</option>${names.filter(n=>n!==c.name).map(n=>`<option value="${esc(n)}" ${n===c.prerequisite?'selected':''}>${esc(n)}</option>`).join('')}</select></label>${c.prerequisite&&!names.includes(c.prerequisite)?`<p class="field-help">资料提到“${esc(c.prerequisite)}”，当前图谱尚无对应节点，请核对后再关联。</p>`:''}</article>`).join(''):'<p class="empty-state">没有识别到候选。可以使用“# 知识点标题”或“名称：定义”的格式整理正文后重试。</p>';
    $('confirm-import').disabled=!candidates.length;
  }
  function extract(){
    const text=$('source-text').value.trim();if(text.length<20){$('file-status').textContent='请先上传或粘贴至少 20 字的课程资料。';return;}
    const result=DocumentReader.extract(text,state.nodes);candidates=result.candidates;renderCandidates();
    $('file-status').textContent=`已从正文识别 ${result.total} 个候选${result.total>24?'，本次展示前 24 个':''}。请核对名称、定义与关系。`;
  }
  $('course-file').addEventListener('change',async e=>{
    const file=e.target.files?.[0];if(!file)return;const sequence=++readingSequence;
    candidates=[];renderCandidates();$('source-text').value='';$('extract-nodes').disabled=true;$('file-status').textContent='正在读取 '+file.name+'…';
    try {const result=await DocumentReader.read(file);if(sequence!==readingSequence)return;$('source-name').value=file.name;$('source-text').value=result.text;$('file-status').textContent=result.note;extract();}
    catch(error){if(sequence===readingSequence)$('file-status').textContent='读取失败：'+(error.message||'请尝试其他文件。');}
    finally{if(sequence===readingSequence)$('extract-nodes').disabled=false;}
  });
  $('confirm-import').addEventListener('click',()=>{
    const selectedRows=[...$('candidate-list').querySelectorAll('[data-candidate]')].filter(el=>el.querySelector('[data-keep]').checked).map(el=>({name:el.querySelector('[data-name]').value.trim(),text:el.querySelector('[data-text]').value.trim(),prerequisite:el.querySelector('[data-prerequisite]').value,evidence:candidates[Number(el.dataset.candidate)].evidence}));
    if(!selectedRows.length){status('请至少选择一个知识点。');return;}
    if(selectedRows.some(c=>c.name.length<2||c.text.length<12)){status('请为每个选中节点填写名称和至少 12 字的概念说明。');return;}
    const normalized=selectedRows.map(c=>c.name.toLowerCase());if(new Set(normalized).size!==normalized.length){status('选中候选中有重名知识点，请合并或取消重复项。');return;}
    const additions=selectedRows.filter(c=>!state.nodes.some(n=>n.name.toLowerCase()===c.name.toLowerCase()));
    if(state.nodes.length+additions.length>60){status('演示图谱最多支持 60 个节点，请减少本次导入数量。');return;}
    const source=$('source-name').value.trim()||'导入资料', added=[];
    for(const c of additions){const n={id:identity(),name:c.name,text:c.text,category:'资料导入',source,evidence:c.evidence};state.nodes.push(n);added.push(n.id);}
    let relationCount=0, skipped=0;
    for(const c of selectedRows){if(!c.prerequisite)continue;const from=state.nodes.find(n=>n.name.toLowerCase()===c.prerequisite.toLowerCase()),to=state.nodes.find(n=>n.name.toLowerCase()===c.name.toLowerCase());
      if(!from||!to||from.id===to.id||prerequisites(from.id).includes(to.id)){skipped++;continue;}
      if(!state.edges.some(([a,b])=>a===from.id&&b===to.id)){state.edges.push([from.id,to.id]);relationCount++;}
    }
    state.sources.unshift({name:source,at:new Date().toISOString(),added:added.length,matched:selectedRows.length-added.length});state.sources=state.sources.slice(0,30);persist();
    status(`资料入图完成：新增 ${added.length} 个节点，匹配已有 ${selectedRows.length-added.length} 个，新增 ${relationCount} 条先修关系。${skipped?'无法成立的先修关系已跳过。':''}`);
    candidates=[];renderCandidates();renderHistory();renderNodePicker();showPanel('learn');selectNode(added[0]||state.nodes.find(n=>n.name.toLowerCase()===selectedRows[0].name.toLowerCase()).id);
  });
  function renderHistory(){$('import-history').innerHTML=state.sources.length?'<h3 style="font-size:12px">资料入图记录</h3>'+state.sources.map(s=>`<p>${esc(s.name)} · 新增 ${s.added} 个 / 匹配 ${s.matched} 个</p>`).join(''):'';}

  function renderNodePicker(){
    const checked=[...$('assignment-node-picker').querySelectorAll('input:checked')].map(i=>i.value);
    $('assignment-node-picker').innerHTML=state.nodes.map(n=>`<label><input type="checkbox" value="${n.id}" ${checked.includes(n.id)?'checked':''}>${esc(n.name)}</label>`).join('');
  }
  function renderPaper(){
    $('paper-preview').innerHTML=paper.map((q,i)=>`<article class="paper-question" data-paper-question="${i}"><header><span>第 ${i+1} 题 · ${esc(node(q.nodeId)?.name||'自定义题')}</span><button type="button" class="small-button" data-remove-question="${i}">删除</button></header><textarea rows="2" data-stem maxlength="1000" aria-label="题干 ${i+1}">${esc(q.stem)}</textarea><div class="paper-options">${q.options.map((opt,j)=>`<label>${String.fromCharCode(65+j)}<input class="form-input" data-option="${j}" maxlength="300" value="${esc(opt)}"></label>`).join('')}</div><footer><label>正确答案 <select data-correct>${q.options.map((_,j)=>`<option value="${j}" ${q.answer===j?'selected':''}>${String.fromCharCode(65+j)}</option>`).join('')}</select></label><input class="form-input" data-explanation aria-label="答案解析 ${i+1}" maxlength="1000" placeholder="答案解析" value="${esc(q.explanation)}"></footer></article>`).join('')||'<p class="field-help">尚未添加题目。选择知识点组卷，或添加自定义选择题。</p>';
    $('paper-preview').querySelectorAll('[data-remove-question]').forEach(b=>b.addEventListener('click',()=>{readPaper();paper.splice(Number(b.dataset.removeQuestion),1);renderPaper();}));
  }
  function readPaper(){
    paper=[...$('paper-preview').querySelectorAll('[data-paper-question]')].map(el=>({...paper[Number(el.dataset.paperQuestion)],stem:el.querySelector('[data-stem]').value.trim(),options:[...el.querySelectorAll('[data-option]')].map(i=>i.value.trim()),answer:Number(el.querySelector('[data-correct]').value),explanation:el.querySelector('[data-explanation]').value.trim()}));
  }
  $('build-paper').addEventListener('click',()=>{
    const ids=[...$('assignment-node-picker').querySelectorAll('input:checked')].map(i=>i.value);
    if(!ids.length){$('assignment-form-status').textContent='请先选择要考查的知识点。';return;}
    if(ids.length>10){$('assignment-form-status').textContent='每份示例测验最多选择 10 个知识点。';return;}
    readPaper();
    const generated=ids.flatMap(id=>UniversityQuiz.questions(node(id),state.nodes).slice(0,1));
    paper=generated;renderPaper();$('assignment-form-status').textContent=`已组成 ${paper.length} 道题，请核对题干与答案后发布。`;
  });
  $('add-question').addEventListener('click',()=>{
    const stem=$('custom-stem').value.trim(),raw=['a','b','c','d'].map(k=>$('custom-'+k).value.trim()),answer=Number($('custom-answer').value);
    if(!stem||!raw[0]||!raw[1]||!raw[answer]||(!raw[2]&&raw[3])){$('assignment-form-status').textContent='请填写题干、至少 A/B 两项，并选择已填写的正确答案；选项请连续填写。';return;}
    readPaper();if(paper.length>=20){$('assignment-form-status').textContent='每份测验最多 20 道题。';return;}
    paper.push({stem,options:raw.filter(Boolean),answer,explanation:$('custom-explanation').value.trim(),nodeId:''});renderPaper();
    ['stem','a','b','c','d','explanation'].forEach(k=>$('custom-'+k).value='');$('custom-answer').value='0';document.querySelector('details.custom-question').open=false;$('assignment-form-status').textContent='自定义题已加入，可在试卷中继续编辑。';
  });
  function saveAssignment(published){
    if(state.role!=='teacher')return;
    if(!$('assignment-builder').reportValidity())return;
    readPaper();const type=$('assignment-type').value,description=$('assignment-description').value.trim(),deadline=$('assignment-deadline').value;
    if(type==='quiz'&&(!paper.length||paper.some(q=>!q.stem||q.options.some(o=>!o)))){$('assignment-form-status').textContent='请先组成一份有完整题干和选项的试卷。';return;}
    if(type==='homework'&&!description){$('assignment-form-status').textContent='请填写问答作业的题干或要求。';return;}
    if(deadline&&new Date(deadline).getTime()<=Date.now()){$('assignment-form-status').textContent='截止时间应晚于当前时间。';return;}
    if(state.assignments.length>=50){$('assignment-form-status').textContent='演示最多保留 50 个任务，请重置演示后再添加。';return;}
    const task={id:identity(),classId:$('assignment-class').value,title:$('assignment-title').value.trim(),description,type,deadline:deadline?new Date(deadline).toISOString():'',published,questions:type==='quiz'?clone(paper):[],nodeIds:[...$('assignment-node-picker').querySelectorAll('input:checked')].map(i=>i.value),createdAt:new Date().toISOString()};
    state.assignments.unshift(task);persist();renderClassroom();drawGraph();
    $('assignment-form-status').textContent=published?`已发布到${classroomName(task.classId)}。切换学生视角即可作答。`:'草稿已保存，学生暂不可见。';
    $('assignment-title').value='';$('assignment-description').value='';paper=[];renderPaper();
  }
  $('assignment-builder').addEventListener('submit',e=>{e.preventDefault();saveAssignment(true);});
  $('save-assignment-draft').addEventListener('click',()=>saveAssignment(false));
  function renderClassroom(){
    const teacher=state.role==='teacher';$('teacher-workspace').hidden=!teacher;
    const shownClasses=teacher?classrooms:classrooms.filter(c=>c.id===learner().classId);
    $('classroom-summary').innerHTML=shownClasses.map(c=>{
      const members=learners.filter(l=>l.classId===c.id),tasks=state.assignments.filter(t=>t.classId===c.id&&t.published),count=tasks.reduce((sum,t)=>sum+members.filter(l=>submitted(t,l.id)).length,0);
      return `<article class="class-summary"><h3>${c.name}</h3><p>${members.length} 名演示学生 · <strong>${tasks.length}</strong> 个已发布任务 · 已提交 <strong>${count} / ${tasks.length*members.length}</strong> 份</p></article>`;
    }).join('');
    $('assignment-list-title').textContent=teacher?'已创建的班级任务':'我的班级任务 · '+classroomName(learner().classId);
    const tasks=teacher?state.assignments:studentTasks();$('assignment-list-count').textContent=tasks.length+' 项';
    $('assignment-list').innerHTML=tasks.length?tasks.map(t=>{
      const sub=submitted(t),members=learners.filter(l=>l.classId===t.classId),count=members.filter(l=>submitted(t,l.id)).length;
      return `<article class="task-card" data-task-card="${t.id}"><div><span class="tag">${classroomName(t.classId)}</span><span class="tag ${t.published?'':'orange-tag'}">${t.published?'已发布':'草稿'}</span><h3>${esc(t.title)}</h3><p>${t.type==='quiz'?t.questions.length+' 道选择题 · 自动判分':'问答作业 · 教师批改'} · ${t.deadline?'截止 '+date(t.deadline):'不限截止时间'}</p><p>${teacher?`提交进度 ${count} / ${members.length}`:sub?(sub.score===null?'已提交，等待教师批改':'已提交，得分 '+sub.score):expired(t)?'已截止，未提交':'待完成'}</p></div><div class="task-actions">${teacher&&!t.published?`<button type="button" class="small-button" data-publish-task="${t.id}">发布草稿</button>`:''}<button type="button" class="button dark" data-open-task="${t.id}">${teacher?'查看提交 / 批改':sub?'查看作答与反馈':'打开任务'}</button></div></article>`;
    }).join(''):`<p class="empty-state">${teacher?'还没有任务。选择班级，出题并发布第一份作业。':'本班暂时没有已发布任务。切换教师视角，即可向本班布置作业。'}</p>`;
    $('assignment-list').querySelectorAll('[data-open-task]').forEach(b=>b.addEventListener('click',()=>{activeTask=b.dataset.openTask;renderTask();$('task-detail-panel').scrollIntoView({behavior:'smooth',block:'start'});}));
    $('assignment-list').querySelectorAll('[data-publish-task]').forEach(b=>b.addEventListener('click',()=>{const task=state.assignments.find(t=>t.id===b.dataset.publishTask);if(expired(task)){status('该草稿截止时间已过，请重新创建任务。');return;}task.published=true;persist();renderClassroom();drawGraph();status('草稿已发布到'+classroomName(task.classId)+'。');}));
    if(activeTask)renderTask();
  }
  function renderTask(){
    const task=state.assignments.find(t=>t.id===activeTask),teacher=state.role==='teacher';
    if(!task||(!teacher&&(!task.published||task.classId!==learner().classId))){activeTask=null;$('task-detail-panel').hidden=true;return;}
    $('task-detail-panel').hidden=false;$('task-detail-title').textContent=task.title;
    const prefix=`<p class="field-help">${classroomName(task.classId)} · ${task.deadline?'截止 '+date(task.deadline):'不限截止时间'}</p><p class="task-instructions">${esc(task.description||'请完成下列题目并提交。')}</p>`;
    if(teacher){
      const members=learners.filter(l=>l.classId===task.classId);
      $('task-detail').innerHTML=prefix+`<div class="submissions-list">${members.map(l=>{
        const sub=submitted(task,l.id);
        return `<article class="submission-row"><header><strong>${l.name}</strong><span class="tag">${sub?(sub.score===null?'待批改':sub.score+' 分'):'未提交'}</span></header>${sub?`<p>提交时间：${date(sub.at)}</p><div class="submission-answer">${task.type==='homework'?esc(sub.text):task.questions.map((q,i)=>`${i+1}. ${esc(q.stem)}<br>学生选择：${esc(q.options[Number(sub.answers[i])]||'未答')}`).join('<br><br>')}</div><form class="grading-form" data-grade-user="${l.id}"><label>分数<input type="number" class="form-input" name="score" min="0" max="100" step="1" required value="${sub.score===null?'':sub.score}"></label><label class="feedback-field">教师评语<input type="text" class="form-input" name="feedback" maxlength="1000" value="${esc(sub.feedback||'')}" placeholder="指出理解情况和下一步建议"></label><button type="submit" class="small-button">保存批改</button></form>`:'<p>该学生尚未提交本次任务。</p>'}</article>`;
      }).join('')}</div>`;
      $('task-detail').querySelectorAll('[data-grade-user]').forEach(form=>form.addEventListener('submit',e=>{e.preventDefault();const sub=submitted(task,form.dataset.gradeUser),data=new FormData(form),score=Number(data.get('score'));if(!Number.isFinite(score)||score<0||score>100)return;sub.score=score;sub.feedback=String(data.get('feedback')).trim();sub.gradedBy='teacher';persist();renderClassroom();status('批改结果已保存，学生视角可查看得分与评语。');}));
    } else {
      const sub=submitted(task),isExpired=expired(task);
      $('task-detail').innerHTML=prefix+(sub?`<div class="task-feedback">${sub.score===null?'已提交，等待教师批改。':`得分：${sub.score} / 100 · ${sub.gradedBy==='teacher'?'教师批改':'自动判分'}`}<br>${esc(sub.feedback||'')}</div>`:'')+`<form id="student-task-form" class="task-detail-content">${task.type==='quiz'?questionMarkup(task.questions,'task',sub?.answers||{}):`<label for="homework-response" class="field-label">我的作答</label><textarea id="homework-response" name="response" rows="6" maxlength="10000" required>${esc(sub?.text||'')}</textarea>`}<button type="submit" class="button primary" ${isExpired?'disabled':''}>${isExpired?'已截止':sub?'更新提交':'提交作业 →'}</button><p class="field-help">${isExpired?'截止后不能继续提交。':'截止前可更新作答。班级作业成绩单独记录，不替代知识点小测。'}</p></form>`;
      if(isExpired)$('student-task-form').querySelectorAll('input,textarea').forEach(el=>el.disabled=true);
      $('student-task-form').addEventListener('submit',e=>{
        e.preventDefault();if(expired(task))return;const data=new FormData(e.currentTarget);
        let response={at:new Date().toISOString(),score:null,gradedBy:'',feedback:''};
        if(task.type==='quiz'){
          const answers=task.questions.map((_,i)=>data.get(`task-${i}`));if(answers.some(a=>a===null))return;
          const result=grade(task.questions,answers);response={...response,answers,score:result.score,gradedBy:'auto',feedback:result.rows.map((r,i)=>`第 ${i+1} 题${r.ok?'正确':'需复习'}：${r.q.explanation||'请结合课堂讲解核对。'}`).join('；')};
        }else{const text=String(data.get('response')||'').trim();if(!text)return;response.text=text;}
        state.submissions[`${task.id}:${state.learner}`]=response;persist();renderClassroom();drawGraph();status('作业已提交，教师视角的完成情况已更新。');
      });
    }
  }
  document.querySelectorAll('[data-panel]').forEach(b=>b.addEventListener('click',()=>showPanel(b.dataset.panel)));
  document.querySelectorAll('[data-role]').forEach(b=>b.addEventListener('click',()=>{state.role=b.dataset.role;activeTask=null;$('task-detail-panel').hidden=true;persist();syncRole();showPanel('classroom');}));
  $('active-learner').addEventListener('change',e=>{state.learner=e.target.value;activeTask=null;$('task-detail-panel').hidden=true;quiz=[];persist();drawGraph();renderNode();renderStudy();renderClassroom();status('已切换到'+learner().name+'，学习进度与作业按学生分别记录。');});
  $('graph-search').addEventListener('input',e=>{query=e.target.value.trim();drawGraph();});
  $('show-path').addEventListener('click',()=>{pathMode=!pathMode;$('show-path').setAttribute('aria-pressed',String(pathMode));$('show-path').textContent=pathMode?'退出先修路径':'查看先修路径';drawGraph();});
  $('show-all').addEventListener('click',()=>{query='';pathMode=false;$('graph-search').value='';$('show-path').setAttribute('aria-pressed','false');$('show-path').textContent='查看先修路径';drawGraph();});
  $('confirm-read').addEventListener('change',e=>{updateProgress(selected,{read:e.target.checked});$('start-node-quiz').disabled=!e.target.checked;renderNode();if(!e.target.checked){quiz=[];$('submit-node-quiz').hidden=true;$('node-quiz-questions').innerHTML='<p class="empty-state">请先完成学习确认。</p>';}});
  $('update-resources').addEventListener('click',renderResources);
  $('resource-query').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();renderResources();}});
  $('start-node-quiz').addEventListener('click',startQuiz);$('retry-node-quiz').addEventListener('click',startQuiz);
  $('extract-nodes').addEventListener('click',extract);
  $('try-import').addEventListener('click',()=>showPanel('upload'));
  $('use-sample').addEventListener('click',()=>{
    readingSequence++;$('extract-nodes').disabled=false;$('source-name').value='数据库课程示例资料';
    $('source-text').value='# 索引\n索引是帮助数据库快速定位记录的辅助结构，可以提升合适查询的效率，也会增加存储空间和写入维护成本。\n前置：SQL 查询\n\n# 事务\n事务把多项数据库操作组织为一个逻辑工作单元，具有原子性、一致性、隔离性和持久性。\n前置：数据库基础\n\n# 视图\n视图是基于查询定义的虚拟表，可以按业务需要呈现部分列和记录，简化查询并隐藏不必要的数据细节。\n前置：SQL 查询\n\n# 查询优化\n查询优化结合执行计划、数据分布和查询目标，选择适合的连接顺序与索引，减少不必要的数据访问。\n前置：索引';
    extract();
  });
  $('assignment-type').addEventListener('change',e=>$('quiz-authoring').hidden=e.target.value!=='quiz');
  $('close-task-detail').addEventListener('click',()=>{activeTask=null;$('task-detail-panel').hidden=true;});
  $('reset-workspace').addEventListener('click',()=>$('reset-dialog').showModal());$('cancel-reset').addEventListener('click',()=>$('reset-dialog').close());
  $('confirm-reset').addEventListener('click',()=>{readingSequence++;state=fresh();selected='sql';query='';pathMode=false;candidates=[];paper=[];quiz=[];activeTask=null;persist();$('reset-dialog').close();location.reload();});
  if(new URLSearchParams(location.search).get('role')==='teacher')state.role='teacher';
  const initialPanel=location.hash.slice(1);
  syncRole();drawGraph();renderNode();renderStudy();renderCandidates();renderHistory();renderNodePicker();renderPaper();showPanel(['upload','learn','classroom'].includes(initialPanel)?initialPanel:'learn');
})();
