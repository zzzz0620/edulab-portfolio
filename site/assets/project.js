(() => {
  const project=new URLSearchParams(location.search).get('project');
  const cases={
    university:{name:'知联 · 高校知识图谱平台',stack:'Django · Neo4j · SQLite · RAG',demo:'university.html',problem:'课程资料通常以文档形式分散保存，知识点之间的依赖不易被学生直接看见，教师也需要把课程、班级、资料和学习记录组织在一起。',approach:'用 Django 组织课程、班级和角色业务，用 Neo4j 表达课程知识及关系，再结合文档解析、知识抽取与检索上下文辅助问答。',modules:[['knowledge/models.py','课程、班级、任务与学习状态'],['knowledge/neo4j_client.py','图谱查询与知识关联'],['extract_pipeline.py','知识点抽取与整理'],['knowledge/llm_client.py','模型调用与流式输出'],['knowledge/view_modules/','按职责组织文档与专注功能']],demoText:'浏览器演示包含新建的 12 个知识点和 14 条先修关系，支持搜索、路径查看、掌握状态与重置。它不连接原数据库或真实模型。',limits:'完整平台的图谱业务依赖 Neo4j，AI 业务依赖模型接口，RAG 需要自行准备资料和索引。当前发布不包含原课程资料、教材或学生数据。'},
    k12:{name:'星伴 · K12 智能学习平台',stack:'FastAPI · 分学段知识库 · 教学角色路由 · 学习画像',demo:'k12.html',problem:'同一个 AI 概念对不同年龄的学生需要不同的解释。单轮问答还不足以形成学习过程，需要练习、反馈和下一步建议。',approach:'按小学低年级、小学高年级、初中、高中组织内容，通过导学、伴学、诊断和实践四类角色衔接教学步骤，并将练习结果写入学习画像。',modules:[['core/stage_engine.py','四学段教学适配'],['core/knowledge/k12_ai_knowledge.py','10 个知识模块与分学段内容'],['core/agent_manager.py','教学意图路由与协作'],['core/personalization.py','学习记录、错题与建议'],['core/multimodal/','教学材料、绘本、动画和练习']],demoText:'浏览器演示直接复用原项目知识库的 40 份学段内容，支持练习判分、错题复习、分学段进度与学习记录导出。所有进度仅保存在当前浏览器。',limits:'离线讲解不代表实时大模型输出；四类老师是应用中的教学角色。完整 API 仍是本地原型，开放公网前需要完善身份认证与数据隔离。'}
  };
  const p=cases[project];if(!p)return;
  document.title=p.name+' · 技术说明';
  document.getElementById('project-notes').innerHTML=`<div class="eyebrow">TECHNICAL CASE STUDY / ${project==='university'?'01':'02'}</div><h1>${p.name}</h1><p>${p.stack}</p><h2>要解决的问题</h2><p>${p.problem}</p><h2>实现路线</h2><p>${p.approach}</p><h2>从这些源码入口看起</h2><ul>${p.modules.map(([file,desc])=>`<li><code>${file}</code> — ${desc}</li>`).join('')}</ul><h2>可以直接体验的部分</h2><p>${p.demoText}</p><p><a href="${p.demo}">打开交互演示 ↗</a></p><h2>当前边界</h2><p>${p.limits}</p><p>完整运行步骤与验证记录位于仓库 README。项目分工与个人贡献以作者补充的信息为准。</p><p><a class="source-link" data-source="apps/${project}" href="${p.demo}">返回演示 →</a></p>`;
})();
