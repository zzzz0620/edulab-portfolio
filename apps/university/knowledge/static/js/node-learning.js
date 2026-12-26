/* Knowledge-point lesson and assessment, graded and persisted by Django. */
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  async function post(url, data) {
    const response = await fetch(url, {method:'POST', headers:{'X-CSRFToken':getCookie('csrftoken')}, body:new URLSearchParams(data)});
    if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('登录可能已过期，请刷新后重试。');
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '请求失败，请重试。');
    return result;
  }
  window.openKnowledgeLesson = function(ids) {
    const candidates = (Array.isArray(ids) ? ids : [ids]).map(id => graphData?.nodes.find(n => n.id === id)).filter(Boolean);
    if (!candidates.length) {showPopup('提示', '请先在当前课程图谱中选择知识点。');return;}
    const kp = candidates.find(n => !masteredIds.has(n.id)) || candidates[0];
    const course = currentCourse;
    const query = encodeURIComponent(kp.name);
    showPopupHtml('学习与知识点亮 · '+esc(kp.name), `<div id="node-lesson" style="text-align:left;line-height:1.8;max-height:65vh;overflow:auto">
      ${candidates.length>1?`<p>逐个完成知识点小测：</p><select id="node-lesson-picker" style="max-width:100%">${candidates.map(n=>`<option value="${esc(n.id)}" ${n.id===kp.id?'selected':''}>${esc(n.name)}</option>`).join('')}</select>`:''}
      <p style="white-space:pre-wrap">${esc(kp.content || '请先阅读课程资料，或前往学习平台检索此知识点。')}</p>
      <p><a href="https://search.bilibili.com/all?keyword=${query}" target="_blank" rel="noopener noreferrer">哔哩哔哩 ↗</a> · <a href="https://www.icourse163.org/search.htm?search=${query}" target="_blank" rel="noopener noreferrer">中国大学 MOOC ↗</a> · <a href="https://www.xuetangx.com/search?query=${query}" target="_blank" rel="noopener noreferrer">学堂在线 ↗</a></p>
      <p>打开资源不会点亮节点。完成学习后，参加两题小测；通过线为 80%，两题均正确即可点亮。</p>
      <label><input id="node-read-confirmed" type="checkbox"> 我已阅读讲解或完成外部学习</label>
      <p><button type="button" id="node-quiz-start" class="btn btn-doodle btn-teal" disabled>开始知识点小测</button></p>
      <p id="node-lesson-status" role="status"></p><div id="node-quiz-body"></div></div>`);
    const root = document.getElementById('node-lesson');
    const status = root.querySelector('#node-lesson-status');
    const button = root.querySelector('#node-quiz-start');
    root.querySelector('#node-lesson-picker')?.addEventListener('change', e => openKnowledgeLesson(e.target.value));
    root.querySelector('#node-read-confirmed').addEventListener('change', e => {button.disabled=!e.target.checked;});
    button.addEventListener('click', async () => {
      button.disabled=true;status.textContent='正在生成当前知识点的小测…';
      root.querySelector('#node-quiz-body').replaceChildren();
      try {
        const attempt=await post('/study/node/start/',{course_id:course,kp_id:kp.id,read_confirmed:'true'});
        if (!root.isConnected) return;
        status.textContent='完成两题后提交，由平台判分。';
        root.querySelector('#node-quiz-body').innerHTML=`<form id="node-assessment-form">${attempt.questions.map((q,i)=>`<fieldset style="margin:12px 0;padding:12px"><legend>${i+1}. ${esc(q.stem)}</legend>${q.options.map(o=>`<label style="display:block"><input type="radio" name="node-answer-${i}" value="${esc(o.key)}" required> ${esc(o.key)}. ${esc(o.text)}</label>`).join('')}</fieldset>`).join('')}<button class="btn btn-doodle btn-teal" type="submit">提交小测</button></form>`;
        root.querySelector('#node-assessment-form').addEventListener('submit', async e => {
          e.preventDefault();const form=e.currentTarget,submit=form.querySelector('button');submit.disabled=true;
          const data=new FormData(form),answers=attempt.questions.map((_,i)=>data.get('node-answer-'+i));
          try {
            const result=await post('/study/node/submit/',{attempt_id:attempt.attempt_id,answers:JSON.stringify(answers)});
            if (result.passed && currentCourse===result.course_id) {
              masteredIds.add(result.kp_id);document.getElementById('masteredBadge').textContent='✅ 已掌握: '+masteredIds.size;
              updateMasteredDropdown();loadPersonalStats();renderGraph();
            }
            if (!root.isConnected) return;
            status.textContent=`本次 ${result.score} 分。${result.passed?'通过小测，知识点已点亮！':'尚未通过，请复习后重新测验。'} `+result.feedback.map((r,i)=>`第 ${i+1} 题${r.correct?'正确':'需复习，正确答案 '+r.answer}`).join('；');
            form.querySelectorAll('input').forEach(input=>input.disabled=true);
            button.textContent='重新测验';button.disabled=false;
          } catch(error) {status.textContent=error.message;submit.disabled=false;}
        });
      } catch(error) {status.textContent=error.message;button.disabled=false;}
    });
  };
})();
