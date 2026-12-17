"""网络拦住了 git push 时，改用 GitHub REST API 把本地提交推上去。

    python tools/gh_api_push.py --repo 用户名/仓库名 [--branch main] [--force]

把 HEAD 这个提交里的所有文件按原样（内容、目录结构、作者、时间）通过 Git Data API 写到远端，
远端会得到一个与本地 SHA 相同的提交。令牌取自 `gh auth token`，不会打印或落盘。
只做快进更新：远端分支若不是本地提交的祖先，会拒绝覆盖。
"""
from __future__ import annotations

import argparse
import base64
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://api.github.com"


def git(*args: str, binary: bool = False) -> str | bytes:
    r = subprocess.run(["git", *args], capture_output=True, check=True)
    return r.stdout if binary else r.stdout.decode("utf-8")


def token() -> str:
    gh = Path.home() / "AppData" / "Local" / "Programs" / "GitHub CLI" / "bin" / "gh.exe"
    cmd = [str(gh) if gh.exists() else "gh", "auth", "token"]
    return subprocess.run(cmd, capture_output=True, check=True, text=True).stdout.strip()


class GitHub:
    def __init__(self, tok: str):
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28"})

    def call(self, method: str, path: str, none_on_empty: bool = False, **kw):
        for attempt in range(6):
            r = self.s.request(method, API + path, timeout=40, **kw)
            if r.status_code == 404:
                return None
            if none_on_empty and r.status_code == 409 and "empty" in r.text:  # 空仓库还没有这个分支
                return None
            if r.status_code == 403 and r.headers.get("X-RateLimit-Remaining") == "0":
                time.sleep(5)
                continue
            if r.status_code >= 500:
                time.sleep(2 * attempt + 1)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:200]}")
            return r.json()
        raise RuntimeError(f"{method} {path} 多次失败")


def iso(line: str) -> dict:
    """'Yuu <a@b> 1797523456 +0800' -> GitHub API 的 author/committer 对象。"""
    head, ts, off = line.rsplit(" ", 2)
    name, email = head.rsplit(" <", 1)
    sign = 1 if off[0] == "+" else -1
    tz = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5])))
    return {"name": name, "email": email.rstrip(">"), "date": datetime.fromtimestamp(int(ts), tz).isoformat()}


SEEDED = "chore: initialize repository (placeholder commit)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="用户名/仓库名")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--force", action="store_true",
                    help="远端有本地不包含的提交时仍然用本地提交替换它（会丢弃远端那些提交，慎用）")
    a = ap.parse_args()
    repo = f"/repos/{a.repo}"
    gh = GitHub(token())
    ref = f"{repo}/git/refs/heads/{a.branch}"

    # 空仓库不能用 Git Data API：先用"文件内容接口"放一个占位文件，让仓库有一个提交
    remote = gh.call("GET", ref, none_on_empty=True)
    replaceable = False
    if remote is None:
        gh.call("PUT", f"{repo}/contents/.seed",
                json={"message": SEEDED, "content": base64.b64encode(b"init").decode("ascii")})
        remote, replaceable = gh.call("GET", ref), True
        print("远端是空仓库，已放入占位提交")

    head = git("rev-parse", "HEAD").strip()
    remote_sha = remote["object"]["sha"]
    if remote_sha != head:
        is_ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", remote_sha, head]).returncode == 0
        if not is_ancestor:
            if a.force:
                replaceable = True  # 明确要求：丢弃远端独有的提交
                print(f"注意：远端 {a.branch} 上的提交 {remote_sha[:7]} 不在本地历史里，将被替换")
            elif replaceable and gh.call("GET", f"{repo}/git/commits/{remote_sha}")["message"].strip() == SEEDED:
                pass  # 远端只有占位提交，可以直接替换
            else:
                print(f"远端 {a.branch}（{remote_sha[:7]}）不是本地提交的祖先，拒绝覆盖。")
                return 2

    raw = git("cat-file", "commit", "HEAD", binary=True)
    headers, _, message = raw.partition(b"\n\n")
    lines = headers.decode("utf-8").split("\n")
    author = iso(next(x[7:] for x in lines if x.startswith("author ")))
    committer = iso(next(x[10:] for x in lines if x.startswith("committer ")))
    parents = [x[7:] for x in lines if x.startswith("parent ")]

    tree = []
    for entry in git("ls-tree", "-r", "HEAD").splitlines():
        meta, path = entry.split("\t", 1)
        mode, _typ, sha = meta.split()
        blob = git("cat-file", "blob", sha, binary=True)
        res = gh.call("POST", f"{repo}/git/blobs", json={
            "content": base64.b64encode(blob).decode("ascii"), "encoding": "base64"})
        tree.append({"path": path, "mode": mode.zfill(6), "type": "blob", "sha": res["sha"]})
    print(f"已上传 {len(tree)} 个文件")
    new_tree = gh.call("POST", f"{repo}/git/trees", json={"tree": tree})["sha"]
    commit = gh.call("POST", f"{repo}/git/commits", json={
        "message": message.decode("utf-8"), "tree": new_tree, "parents": parents,
        "author": author, "committer": committer})["sha"]
    print(f"本地提交 {head}\n远端提交 {commit}" + ("" if commit == head else "  （SHA 不同：内容一致，但元数据有差别）"))

    if remote_sha == commit:
        print("远端已是这个提交，无需更新")
    elif replaceable:
        gh.call("PATCH", ref, json={"sha": commit, "force": True})
        print(f"已用正式提交替换占位提交，分支 {a.branch} -> {commit[:7]}")
    else:
        gh.call("PATCH", ref, json={"sha": commit, "force": False})
        print(f"已快进更新分支 {a.branch}: {remote_sha[:7]} -> {commit[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
