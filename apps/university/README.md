# 知联 · 高校知识图谱与辅助教学平台

从课程资料出发，组织知识点及其关系，并结合课程、班级、学习记录和模型接口提供教学辅助。这是原高校项目的发布整理版，保留 Django 业务代码、数据库迁移和知识处理链路。

## 核心模块

| 路径 | 职责 |
|---|---|
| `knowledge/models.py` | 课程、班级、角色、任务、掌握状态等业务模型 |
| `knowledge/neo4j_client.py` | 课程图谱查询与关系访问 |
| `extract_pipeline.py`、`preprocess.py`、`doc_parser.py` | 文档解析、预处理与知识抽取 |
| `knowledge/llm_client.py` | 模型调用与流式输出 |
| `knowledge/view_modules/`、`knowledge/services/` | 文档、专注计时与公共服务 |
| `app.py`、`rag_builder.py` | 可选 FastAPI RAG 服务与索引构建 |

## 本地启动

建议使用 Python 3.12。在本目录执行：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Linux/macOS 激活方式为 `source .venv/bin/activate`，复制配置使用 `cp .env.example .env`。

首页 `http://127.0.0.1:8000/`，后台 `/admin/`，存活检查 `/healthz`。

首次使用应创建自己的用户和课程；本仓库不提供原数据库、默认教师密码或历史学生信息。页面和账号功能可先启动，图谱业务需要配置 Neo4j，AI 业务需要配置相应接口。

## 外部服务

本地 `.env` 支持 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` 等配置。`LLM_BASE_URL` 使用不带 `/v1` 的地址，原 Django 客户端会追加 `/v1/chat/completions`。

默认不启用图片生成。只有明确启用并配置服务后才可使用相应功能。`/healthz` 仅表示 Web 服务存活，不表示模型和图数据库已连接。

需要独立 RAG 服务时额外安装 `requirements-rag.txt`，配置自己的知识资料与索引，然后运行 `python -m uvicorn app:app --host 127.0.0.1 --port 8001`。RAG 依赖和真实数据链路本次未做端到端验证。

扫描 PDF 的 OCR 回退需要 `requirements-ocr.txt`，并在系统中安装 Poppler 和 Tesseract（包括所需语言包）。普通文本 PDF 的解析不依赖这些系统工具。

## 知识点学习与点亮

点击图谱节点进入学习，带关键词跳转 B 站、MOOC 或学堂在线。完成学习后调用 `/study/node/start/` 生成两道知识点单选题；答案保留在服务器，`/study/node/submit/` 判分达到 80% 后写入掌握记录。未通过的题加入错题本，重新测验创建新的记录。每次小测有效期为两小时。

原来的手动标记入口已改为学习入口，旧接口提示参加小测；原有掌握记录保留，不能据此推断历史记录也经过小测。新版需运行 `python manage.py migrate`，应用 `0026_knowledge_quiz_attempt`。学生需加入关联课程的班级；小测生成需可用的模型和 Neo4j，题目质量需要教师审阅。

教师仍通过班级页面创建、发布任务，查看未提交学生，并批改问答作业。完整流程见仓库 `docs/TEACHING_WORKFLOW.md`。

## 验证

```bash
python manage.py check
python manage.py test knowledge --noinput
```

本次运行结果见仓库的 `docs/VALIDATION.md`。浏览器图谱展示位于 `../../site/university.html`，使用独立示例数据，不自动导入真实课程数据库。

## 部署边界

此代码仍是教学项目，适合本地展示和继续开发。对外开放完整后端前需要配置 HTTPS、静态和上传文件服务、账号与权限策略、模型调用额度，以及数据库备份。`DJANGO_DEBUG=false` 时必须提供自己的 `DJANGO_SECRET_KEY` 和允许的主机名；生产环境不应使用 Django 开发服务器。
