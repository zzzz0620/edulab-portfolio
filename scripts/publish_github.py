"""Publish a new portfolio repository using Git's existing GitHub sign-in.

Credentials stay in memory and are never printed or written to project files.
Run Git Credential Manager's official sign-in separately if needed.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    result = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True,
                            env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never'})
    if result.returncode:
        raise RuntimeError('Git 操作未完成：' + ' '.join(args[:2]) + '。请在终端检查登录和仓库状态。')
    return result.stdout.strip()


def credential(owner):
    result = subprocess.run(['git', 'credential', 'fill'], cwd=ROOT,
                            input=f'protocol=https\nhost=github.com\nusername={owner}\n\n',
                            capture_output=True, text=True,
                            env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'never'})
    fields = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if result.returncode or not fields.get('password'):
        raise RuntimeError('尚未登录 GitHub。请运行 git credential-manager github login --username '+owner+' --device --no-ui')
    return fields['password']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--name', default='edulab-portfolio')
    parser.add_argument('--status', action='store_true', help='Read current Actions and Pages status without publishing.')
    args = parser.parse_args()
    if not all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', part) for part in (args.owner, args.name)):
        raise RuntimeError('请使用有效的 GitHub 用户名和仓库名。')
    if not args.status:
        subprocess.run([sys.executable, str(ROOT/'scripts/check_release.py')], cwd=ROOT, check=True)
        if git('status', '--porcelain') or git('branch', '--show-current') != 'main':
            raise RuntimeError('请先在 main 分支检查并提交全部发布内容。')
        git('rev-parse', '--verify', 'HEAD')
        if git('remote'):
            raise RuntimeError('已有远端。此脚本只创建新仓库；请核对远端后手动推送，或用 --status 查看部署。')
    token = credential(args.owner)

    def api(route, method='GET', payload=None, allow_missing=False):
        request = Request('https://api.github.com'+route,
                          data=json.dumps(payload).encode() if payload is not None else None,
                          headers={'Authorization':'Bearer '+token, 'Accept':'application/vnd.github+json',
                                   'User-Agent':'EduLab-portfolio-publisher', 'X-GitHub-Api-Version':'2022-11-28',
                                   'Content-Type':'application/json'}, method=method)
        try:
            with urlopen(request, timeout=45) as response:
                body = response.read()
                return json.loads(body) if body else {}
        except HTTPError as error:
            if allow_missing and error.code == 404:
                return None
            raise RuntimeError(f'GitHub API 返回 {error.code}：{method} {route}。请检查账户权限与仓库设置。') from None
        except URLError:
            raise RuntimeError('暂时无法连接 GitHub，请检查网络后重试。') from None

    account = api('/user')['login']
    if account.lower() != args.owner.lower():
        raise RuntimeError(f'当前登录账号为 {account}，与指定的 {args.owner} 不同，已停止发布。')
    repo = args.owner+'/'+args.name
    route = '/repos/'+repo
    if args.status:
        runs = api(route+'/actions/runs?per_page=5').get('workflow_runs', [])
        for run in runs:
            print(json.dumps({'workflow':run['name'],'status':run['status'],'conclusion':run['conclusion'],
                              'url':run['html_url'],'commit':run['head_sha']}, ensure_ascii=False))
        pages = api(route+'/pages', allow_missing=True)
        print(json.dumps({'pages':pages.get('html_url'),'status':pages.get('status')} if pages else {'pages':None}, ensure_ascii=False))
        return
    if api(route, allow_missing=True) is not None:
        raise RuntimeError('该仓库名已存在，未修改已有仓库。请选择新名字或人工核对后连接远端。')
    created = api('/user/repos', 'POST', {'name':args.name, 'private':False, 'auto_init':False,
                  'description':'AI education portfolio: document-to-knowledge learning, quiz mastery, classroom assignments and K12 tutor'})
    print('已创建公开仓库：'+created['html_url'], flush=True)
    git('remote', 'add', 'origin', 'https://github.com/'+repo+'.git')
    git('push', '-u', 'origin', 'main')
    print('源码已推送：'+created['html_url'], flush=True)
    api(route+'/pages', 'POST', {'build_type':'workflow'})
    api(route+'/actions/workflows/pages.yml/dispatches', 'POST', {'ref':'main'})
    print('Pages 发布已触发，需等待工作流成功。用 --status 查看结果。', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
