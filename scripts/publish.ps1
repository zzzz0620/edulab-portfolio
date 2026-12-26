param([Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9._-]*$')][string]$RepositoryName)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw '可用 Git Credential Manager 登录，再执行 python scripts/publish_github.py --owner zzzz0620 --name edulab-portfolio；详见 docs/DEPLOYMENT.md。' }
    gh auth status --hostname github.com
    if ($LASTEXITCODE -ne 0) { throw '请先使用 gh auth login 完成 GitHub 网页登录。' }
    python scripts/check_release.py
    if ($LASTEXITCODE -ne 0) { throw '发布检查失败，请先修正。' }
    $branch = git branch --show-current
    if ($LASTEXITCODE -ne 0 -or $branch -ne 'main') { throw '请在 main 分支提交并检查发布内容。' }
    git rev-parse --verify HEAD | Out-Null
    if ($LASTEXITCODE -ne 0) { throw '本地还没有提交，请先提交发布内容。' }
    $changes = git status --porcelain
    if ($changes) { throw '还有未提交改动，请先检查并提交。' }
    $remotes = git remote
    if ($remotes) { throw '本仓库已有远端，请按部署说明检查现有地址后手动推送。' }
    gh repo create $RepositoryName --public --source . --remote origin --push --description 'AI education portfolio: university knowledge graph and K12 learning companion'
    if ($LASTEXITCODE -ne 0) { throw '创建仓库或推送未成功，请查看上方错误。' }
    Write-Output '源码已推送。请在 GitHub Settings → Pages 选择 GitHub Actions，再运行 Publish portfolio 工作流；工作流成功后获取页面链接。'
} finally { Pop-Location }
