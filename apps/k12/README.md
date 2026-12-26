# 星伴 · K12 分龄智能学习平台

面向小学低年级、小学高年级、初中和高中，在 10 个 AI 通识模块中提供不同深度的讲解、练习和学习建议。

## 与高校版的区别

高校版主要组织**课程知识与师生业务**；本项目主要适配**年龄、教学意图与学习过程**。它延续教育 AI 的思路，采用独立的 FastAPI 应用，不应描述为两套互不相关的原创算法。

## 本地启动

建议 Python 3.12。在本目录执行：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

访问 `http://127.0.0.1:8500`。`/docs` 是 API 文档，`/healthz` 是服务存活检查。

默认 `AI_TUTOR_PROVIDER=mock`，使用离线模板，不探测 Ollama、不调用收费模型。真实模型需要显式更改 `.env`。例如 `AI_TUTOR_PROVIDER=deepseek`，并配置 `AI_TUTOR_API_KEY`、`AI_TUTOR_BASE_URL`、`AI_TUTOR_MODEL`。K12 的基础地址包含 `/v1`，与高校版的客户端约定不同。

## 功能与源码入口

| 模块 | 位置 |
|---|---|
| 四学段内容与难度适配 | `core/stage_engine.py` |
| 分学段知识内容 | `core/knowledge/k12_ai_knowledge.py` |
| 导学、伴学、诊断、实践角色 | `core/agent_manager.py` |
| 模型通道与离线回退 | `core/llm_backend.py` |
| 学习记录、错题、难度轨迹 | `core/personalization.py` |
| 问答、材料、动画、绘本、练习与识图 | `core/multimodal/` |
| HTTP API 与原平台前端 | `web/app.py`、`static/index.html` |

教学角色由应用代码进行意图路由，不表示四个独立训练的模型。图像理解需要视觉模型；真实模型未连接时只能展示相应的离线教学流程。

## 发布整理中的改进

- 去除源码中的模型密钥，支持本地 `.env`，默认离线运行。
- 修正通用模型配置接入，限制模型请求超时和自动重试，避免长时间等待。
- 增加学段和请求字段校验、服务存活接口。
- 展示版关闭服务端 Python 程序执行入口，练习代码请在自己的本地环境运行。
- 为离线问答、四学段练习、前后测与学习状态增加回归检查。
- GitHub Pages 演示复用本项目的知识库，提供无需安装的体验入口。

## 验证

```bash
python -m unittest discover -s tests -v
```

测试使用临时学习数据目录。`python run.py --demo` 是原项目的综合产物演示，会写入本地 `outputs/` 与 `data/`，部分多模态产物可能还需要网络、字体或媒体工具；不应把它当作完全无外部依赖的测试。

## 运行数据与部署

学习档案默认写入 `data/user_profiles/`，生成内容写入 `outputs/`。两者均已忽略，可通过 `AI_TUTOR_DATA_DIR` 和 `AI_TUTOR_OUTPUT_DIR` 修改位置。

当前档案标识用于本地原型，不是完整的账号认证系统。本仓库公开部署的是静态演示；如要开放完整 API，应先完成登录鉴权、配额、数据隔离与持久化设计。不能仅因有 Dockerfile 就认定后端可安全承载真实学生数据。
