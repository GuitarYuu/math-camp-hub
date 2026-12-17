# RESUME — 数学保研营通知聚合

> 断点续作检查点。被打断后先读本文件和 TodoRead，从"当前断点"继续，不要重做已完成项。
> 最后更新：2026-12-17 20:35　**状态：在线版已部署并通过验收；仅剩"配置推送密钥"需用户本人操作。**

## 项目目标

任何手机都能打开的网站：每天自动抓取国内高校数学学院官网的通知，判断是否与研究生招生有关
（夏令营/学术营/推免/直博/硕博招生），相关的收进网站并推送到手机。更新不依赖用户电脑开机。

## 在线版（已上线）

- 网址：**https://guitaryuu.github.io/math-camp-hub/**　仓库：https://github.com/GuitarYuu/math-camp-hub （公开）
- 每天 09:00、18:00（北京时间）由 GitHub Actions 抓取并重新发布 Pages；运行记录在仓库 Actions 页面
- `main` 分支只放代码（当前 `a0d9825`，与本地一致）；数据库由机器人保存在 `data` 分支（当前 `6f23dc3`）
- 已实测：手动触发 3 次运行。云端抓取 31/31 源成功、15–20 秒；发布后线上 345 条通知、数据时间戳为北京时间
- GitHub CLI：`%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe`（v2.108.0，已登录 GuitarYuu）

## 已完成并实测通过（本地 + 云端）

- 抓取 31/31 源（28 所院校 + 3 个聚合源），`config/sources.json`；判定规则回归 `python tools/test_classifier.py` 44/44
- 网站手机视口：分类/学校/时间筛选、搜索、截止状态、状态面板；静态托管模式；线上地址验收通过
- 工作流 `.github/workflows/daily-crawl.yml`：恢复 data 分支数据库 → 抓取 → 构建 → 存回 data 分支 → 发布
- 推送链路：消息格式与 4 种 webhook 载荷已用本地假端点验证（真实送达需用户密钥）

## 剩余（需用户本人操作）

- [ ] **给在线版配置推送**（现在网站会更新，但不会主动发消息到手机）：
      `"%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe" secret set SERVERCHAN_SENDKEY --repo GuitarYuu/math-camp-hub`
      （按提示粘贴密钥；其他渠道变量名见工作流注释）。配好后到 Actions 页面点 Run workflow，看日志里的"推送"结果。
- [ ] 第一次定时触发（明早 09:00）后，到 Actions 页面看一眼是否按时运行（手动触发已验证，定时触发未亲眼观察）。
- [ ] 明年春天：`awesome-summer-camp` 仓库会换成 2027 版，到时在 `sources.json` 里确认地址。

## 从这台电脑维护在线版

本机到 github.com 的 git 传输会被重置（`git push` / `git pull` / `fetch` 都不通），但 `api.github.com` 通：

```bash
git add -A && git commit -m "说明"
python tools/gh_api_push.py --repo GuitarYuu/math-camp-hub     # 走 REST API 推送；远端有本地没有的提交时会拒绝（--force 才替换）
"%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe" workflow run daily-crawl.yml --repo GuitarYuu/math-camp-hub
"%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe" run list --repo GuitarYuu/math-camp-hub --limit 3
```

本地 `data/notices.db` 只是初始种子，云端以 `data` 分支为准，不要再把本地数据库推上去。

## 未接入 / 已知限制

- 川大（瑞数反爬）；东南大学、人大"通知公告"主页、浙大部分栏目（JS 渲染列表）；清华求真书院（无可用域名）
- 微信小程序需 AppID 与开发者工具上传，未做；网站同一套 `/api/notices` 可给小程序当后端
- GitHub Pages 在国内部分手机网络可能偏慢（当前网络实测 1–2 秒）；不满意可迁到国内云服务器，程序原样运行（`run.py`）

## 本机其他命令

```bash
python crawl.py --no-push          # 本地抓一轮（--recheck 重判；--only pku,thu 只抓部分源）
python run.py                      # 本地启动网站 http://127.0.0.1:8000
python build_static.py             # 导出静态站点到 dist/
python tools/map_sites.py A        # 某批次各校栏目测绘结果（A/B/C/D）；nav_dump.py / probe_list.py 探测新栏目
```

## 本机环境注意事项（排查过的坑）

- Git Bash 里 Python 输出经管道时设 `PYTHONIOENCODING=utf-8`；不要用 `cut -c` 截断中文，用 `awk '{print substr($0,1,N)}'`。
- GitHub 发布文件直连只有约 4 KB/s；镜像 `https://gh-proxy.com/<原地址>` 约 250 KB/s（下载后务必用官方 SHA-256 校验）。
- winget 装 GitHub CLI 会卡住（无输出、无安装进程），改用官方 zip：`%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe`。
- 改了 `app/server.py` 或前端后要重启 `run.py` 才生效；重建数据库前先停掉正在运行的 `run.py`（db 文件被占用）。
- 静态测试服务器用 `python -m http.server --directory dist`，不要 `cd dist` 后再启动（会锁住目录）。
- 并行子代理非常消耗额度：4 个 general-purpose 代理并行约 55 分钟就把 5 小时额度用完。批量网页探测用本地脚本。
- 高校域名别猜：浙大是 `www.math.zju.edu.cn`（仅 http）、人大仅 http、武大和华科是 `maths.` 子域。
