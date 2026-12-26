# GitHub 发布与运行说明

## 三个不同结果

| 结果 | GitHub 能否直接提供 | 本仓库位置 |
|---|---|---|
| 公开源码仓库 | 可以 | 整个仓库中的已跟踪文件 |
| 可点击的作品集与演示 | 可以，使用 GitHub Pages | `site/` → `_site/` |
| Django / FastAPI / Neo4j 在线服务 | Pages 不支持 | `apps/`，需独立运行环境 |

求职展示建议先发布前两项，浏览者无需注册、付费模型或启动数据库。

## 发布前

1. 填好 `site/assets/profile.js` 的真实个人信息与贡献。确认原项目允许公开的范围。
2. 运行 `python scripts/check_release.py`。
3. 核对 `git status --short`，确保没有本地 `.env`、数据库、用户档案与教材。

## 已安装 GitHub CLI 的情况

在自己的终端使用 `gh auth login --hostname github.com --web` 完成网页登录。不要把访问令牌发到聊天里。

然后在仓库根目录执行：

```powershell
.\scripts\publish.ps1 -RepositoryName edulab-portfolio
```

脚本使用当前 GitHub 登录账号创建一个新的**公开**仓库并推送主分支。它会先执行发布检查，要求本地已有干净提交，并在已有远端时停止，避免覆盖现有仓库。仓库名可自行更改。

脚本执行后，在 GitHub 仓库的 **Settings → Pages → Build and deployment → Source** 中选择 **GitHub Actions**。然后在 **Actions → Publish portfolio → Run workflow** 运行发布。

等到工作流成功，打开它的 `github-pages` 环境链接。标准项目页地址形如 `https://账号.github.io/仓库名/`。

## 未安装 GitHub CLI 的情况

在 GitHub 网页登录，创建一个空的公开仓库，不要勾选初始化 README。复制页面提供的 HTTPS 仓库地址，然后在本仓库根目录执行：

```powershell
git remote add origin https://github.com/你的账号/你的仓库名.git
git push -u origin main
```

完成 Git 自带的账号登录提示后，再按上一节配置 Pages 并运行工作流。如果推送时提示没有提交，先 `git add .`、检查暂存内容，再 `git commit -m "Prepare education project portfolio"`。

## 自动检查和发布

- `checks.yml`：发布文件检查、高校与 K12 回归测试、浏览器交互测试。
- `pages.yml`：先检查并生成 `_site/`，只上传静态站点。推送 `main` 时发布；也可手动触发。
- 构建自动填入实际 GitHub 仓库地址，页面源码链接不需要手工维护。

Pages 工作流成功才表示部署成功。本地构建通过或仓库推送成功均不等于页面已经上线。

## 两套后端本地运行

按 `apps/university/README.md` 和 `apps/k12/README.md` 启动，默认分别为 8000 与 8500 端口。凭据写入各自本地 `.env`。

可选容器示例 `compose.yaml` 将两个服务仅绑定到本机。高校数据库迁移在启动时执行，图谱和真实模型仍需要配置。本次未在当前机器验证 Docker 构建与运行。

完整后端对公网开放前，需要另行完成账号、权限、持久化、HTTPS、资源限额和外部服务的部署。特别是 K12 原型的 `user_id` 不等于用户身份认证。
