# EduLab · AI 教育应用作品集

两个教育场景，一条从知识组织到学习反馈的实践路线。仓库包含可直接浏览的交互作品集，以及整理后的高校与 K12 平台源码。

![作品集首页预览](docs/assets/portfolio-preview.png)

> 发布范围：GitHub Pages 托管静态作品集与离线演示。Python 后端在本地或独立服务器运行，不能由 GitHub Pages 执行。

| 项目 | 面向的问题 | 展示重点 | 核心实现 |
|---|---|---|---|
| **知联 · 高校知识图谱平台** | 课程知识分散、关系和学习路径不直观 | 图谱探索、先修关系、掌握记录 | Django、Neo4j、课程业务与 RAG 链路 |
| **星伴 · K12 智能学习平台** | 同一套讲解难以适合不同年龄 | 四学段切换、练习、错题与推荐 | FastAPI、分学段知识库、四类教学角色 |

## 先看作品

直接打开 [`site/index.html`](site/index.html)，无需安装依赖。也可运行本地静态服务：

```bash
python scripts/serve.py
```

访问 `http://127.0.0.1:4173`。

- [作品集首页](site/index.html)：两套项目的场景、功能与技术路线。
- [高校图谱演示](site/university.html)：12 个新建示例知识点、14 条先修关系，可搜索、查看路径和记录掌握状态。
- [K12 学习演示](site/k12.html)：从项目源知识库导出的 10 个模块 × 4 个学段，含练习判分和本地学习记录。
- [项目简历](site/resume.html)：适合打印的单页项目介绍，需补充本人信息与实际贡献。

交互演示明确标注示例数据 / 离线知识库，不伪装成正在调用大模型。练习通过数不代表真实学习效果。

## 仓库结构

```text
site/                  公开作品集、两个演示工作台、项目简历
apps/university/       高校版 Django 主应用与可选 RAG 服务
apps/k12/              K12 FastAPI 平台与原有教学模块
scripts/               预览、内容导出、发布检查与站点构建
tests/                 浏览器交互回归
docs/                  项目梳理、贡献填写、部署与验证记录
.github/workflows/     后端 / 浏览器检查与 GitHub Pages 发布
```

后端分别按 [高校版说明](apps/university/README.md) 和 [K12 说明](apps/k12/README.md) 启动。完整平台与 Pages 演示的边界见 [部署说明](docs/DEPLOYMENT.md)。

## 改成你自己的求职作品集

编辑 [`site/assets/profile.js`](site/assets/profile.js)，填入姓名、教育经历、联系方式、GitHub 地址，以及两套项目中**本人实际承担的模块**。未提供的信息保留为空或待填写，不自动生成经历。

使用 [贡献与简历填写指南](docs/RESUME.md) 梳理团队分工、项目时间与有证据的成果。不要将代码中存在的所有功能都表述为个人独立完成，也不要把未实测指标写成项目效果。

## 检查与发布

```bash
python scripts/check_release.py
python scripts/build_site.py --repository YOUR_ACCOUNT/edulab-portfolio
```

`_site/` 只包含公开页面。GitHub Pages 工作流会自动注入真实仓库地址，使“查看源码”链接指向该仓库。

上传前先查看 [源版本与改动说明](docs/PROJECT_MAP.md) 和 [验证记录](docs/VALIDATION.md)。发布方式见 [部署说明](docs/DEPLOYMENT.md)。

## 原项目与使用范围

这份仓库由已有项目源码整理形成，保留原有核心实现。原目录中的数据库、用户学习档案、上传文件、教材 PDF、生成媒体、向量索引、虚拟环境与临时修补脚本未作为公开资产复制。

代码授权与团队署名由项目权利人确定；当前未擅自添加开源许可证。公开前应确认团队允许发布这部分代码。真实模型、Neo4j、教材解析全链路及容器部署尚需按自己的环境验证，不能用静态演示替代这些验证。
