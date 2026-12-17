# 数学保研营 · 通知聚合

每天自动抓取国内高校数学学院官网的通知，判断是否与研究生招生有关（夏令营 / 学术营 / 推免 / 直博 / 硕博招生），
相关的收进一个手机端网站，并推送到你的手机。

- **抓哪些**：28 所高校数学学院官网 + 3 个全国性聚合源（见 `config/sources.json`；另有四川大学因反爬暂未启用）
- **怎么判断**：规则打分（`app/classifier.py`），可选接入大模型复核灰色地带
- **怎么推送**：Server酱（微信）/ Bark（iOS）/ ntfy / 企业微信·钉钉·飞书机器人 / 邮件，配哪个用哪个
- **怎么用**：手机浏览器打开即可，可"添加到主屏幕"当 App 用；也可部署到 GitHub Pages 长期在线

## 在线版（已部署，推荐直接用这个）

- **网址：<https://guitaryuu.github.io/math-camp-hub/>** —— 任何手机的浏览器都能打开，可"添加到主屏幕"
- 源码仓库：<https://github.com/GuitarYuu/math-camp-hub>（公开）
- 每天北京时间 **09:00、18:00** 由 GitHub 的服务器自动抓取并更新，**不需要电脑开机**
- 每次运行是否正常：仓库的 [Actions 页面](https://github.com/GuitarYuu/math-camp-hub/actions)
- 已收录哪些通知（数据库）由机器人保存在仓库的 `data` 分支上；`main` 分支只放代码

在线版目前**还没配推送**（网站照常更新，只是不会主动发消息到手机）。配置方法见下面
"给在线版配置推送"。下面的"快速开始"是在自己电脑上运行的方法，不感兴趣可以跳过。

## 快速开始（在自己的电脑上运行）

```bash
pip install -r requirements.txt

python crawl.py          # 先抓一轮。第一次运行是"导入历史通知"，只收录不推送
python run.py            # 启动网站，默认 http://127.0.0.1:8000
```

启动后会打印局域网地址（形如 `http://192.168.x.x:8000/`），手机连同一个 Wi-Fi 打开即可。
手机浏览器菜单里选"添加到主屏幕"，就有一个像 App 一样的图标。

日常不用管它：网站进程会在每天 `08:30` 和 `18:00` 自动抓取（可在 `config/settings.json` 改），
发现新的招生通知就推送到你配置的渠道。页面上点右上角的刷新按钮可以立即抓一次。

## 配置推送

```bash
copy config\settings.example.json config\settings.json
```

然后把 `push` 里想用的渠道改成 `"enabled": true` 并填上密钥：

| 渠道 | 怎么拿 | 适合 |
|---|---|---|
| `serverchan` | [sct.ftqq.com](https://sct.ftqq.com) 微信登录领 SendKey | 想在微信里收（最省事） |
| `bark` | App Store 装 Bark，复制 App 里显示的地址 | iPhone |
| `ntfy` | 自己起一个别人猜不到的 topic 名，手机装 ntfy 订阅它 | 安卓 / iOS，免注册 |
| `webhook` | 群机器人的 Webhook 地址，`type` 填 `wecom` / `dingtalk` / `feishu` / `slack` | 想发到群里 |
| `email` | 邮箱 SMTP 和授权码（不是登录密码） | 想发邮件 |

也可以不改文件、直接设环境变量：`SERVERCHAN_SENDKEY`、`BARK_URL`、`NTFY_TOPIC`、`WEBHOOK_URL`。

配置后在网站里点底部"抓取状态与数据来源" → "发送测试推送"验证能否收到。

推送规则：**只推"新出现"的招生通知**。第一次运行、以及新加一个源时的历史数据只收录不推送，不会一下子刷屏。

## 三种"每天自动抓"的方式

| 方式 | 适合 | 做法 |
|---|---|---|
| **A. 网站进程内定时**（默认） | 电脑白天开着 | `python run.py` 或双击 `start.bat`，不用额外设置 |
| **B. Windows 计划任务** | 网站不一定一直开着 | 双击 `register_task.bat`（每天 08:30 / 18:00 运行 `crawl.py`，日志在 `data/crawl.log`）。此时网站用 `python run.py --no-schedule` 启动，避免重复抓 |
| **C. GitHub Actions + Pages** | 想不靠自己的电脑、随时随地能打开 | 见下 |

### 在线版的日常维护

**给在线版配置推送**（二选一）：

- 命令行（密钥只会输入到 GitHub，不写进任何文件）：

  ```bash
  "%LOCALAPPDATA%\Programs\GitHub CLI\bin\gh.exe" secret set SERVERCHAN_SENDKEY --repo GuitarYuu/math-camp-hub
  ```

  按提示粘贴密钥值回车即可。其他渠道同理，变量名见工作流里的注释
  （`BARK_URL`、`NTFY_TOPIC`、`WEBHOOK_URL`、`WEBHOOK_TYPE`、`MATHHUB_LLM_API_KEY`）。
- 或网页：仓库 Settings → Secrets and variables → Actions → New repository secret。

**改了代码想让在线版生效**：这台电脑的网络会重置到 github.com 的 git 传输（`git push` 失败），
所以用项目里的小工具走 GitHub API 推送：

```bash
git add -A
git commit -m "说明改了什么"
python tools/gh_api_push.py --repo GuitarYuu/math-camp-hub
```

然后在 Actions 页面点一次 **Run workflow**（或等下一次定时）重新发布。

**想部署到另一个 GitHub 账号**：登录后运行 `deploy_github.bat`，按提示输入仓库名即可。

GitHub Actions + Pages 的工作方式：仓库 Settings → Pages 的来源设为 **GitHub Actions**；
工作流 `.github/workflows/daily-crawl.yml` 每天抓取、构建静态网站并发布，密钥放在仓库的 Actions Secrets 里
（`config/settings.json` 不上传，`.gitignore` 已排除）。

## 抓哪些站、怎么加学校

全部在 `config/sources.json`。每所学校对应一个源，`lists` 里列出要抓的栏目页（通知公告、研究生招生等）。

想加一所新学校：

```bash
python tools/map_sites.py A            # 换成 A/B/C/D 看已有批次的测绘结果
python tools/nav_dump.py https://math.xxx.edu.cn/          # 看某站首页有哪些栏目链接
python tools/probe_list.py <栏目页URL>                     # 试一下能否提取到条目
```

确认 `probe_list` 能输出带日期的标题后，照着现有格式往 `sources.json` 里加一项即可，不用写代码。
大多数高校的列表页用通用解析器就能直接识别；个别站需要在栏目项里加 `selector`（CSS 选择器）、
`type: markdown` / `embedded_json` 或 `encoding`。

## 判定规则

`app/classifier.py` 里的词表决定一条通知收不收：

- 标题命中强信号（夏令营、学术营、推免、推荐免试、直博、优秀大学生…）且没有排除词 → 收录
- 标题结尾是招募 / 讲座 / 答辩 / 竞赛等 → 不收录（如"夏令营志愿者招募通知"）
- 拿不准的会抓正文再判一次；正文也没有时倾向收录

改完词表后运行回归测试，再让已过滤的条目重新判定：

```bash
python tools/test_classifier.py     # 分类器回归测试
python crawl.py --recheck           # 清空"不相关"记录并重新判定
```

**可选：大模型复核**。设置环境变量 `MATHHUB_LLM_API_KEY`（默认调用智谱 `glm-4-flash`，
可用 `MATHHUB_LLM_MODEL` / `MATHHUB_LLM_BASE_URL` 换成任意 OpenAI 兼容接口）后，
规则拿不准的通知会交给大模型判断。不设置也能正常工作。

## 目录结构

```
app/
  fetch.py        HTTP 抓取（UA、重试、编码识别）
  extract.py      页面解析：通用列表识别、正文/发布日期/报名截止日期、Markdown 表格、内嵌 JSON
  classifier.py   相关性判定
  crawler.py      抓取流水线：列表 → 去重 → 判定 → 入库 → 推送
  store.py        SQLite 存储（data/notices.db）
  notify.py       推送渠道
  server.py       FastAPI 页面与 API
  scheduler.py    每日定时
  static/         手机端页面（原生 HTML/CSS/JS，无构建步骤）
config/
  sources.json    抓哪些站
  settings.example.json   推送/定时的配置模板
tools/            测绘与测试脚本
crawl.py          命令行抓一轮
run.py            启动网站
build_static.py   导出静态网站到 dist/
```

常用命令：

```bash
python crawl.py --no-push            # 抓一轮但不推送
python crawl.py --only pku,thu -v    # 只抓某几个源并打印日志
python run.py --port 8000            # 指定端口
python build_static.py               # 导出静态网站
```

## 已知限制

- **四川大学**：站点有商业反爬（返回混淆 JS 挑战），不用真实浏览器抓不到，默认停用。
- **东南大学、中国人民大学的"通知公告"主页、浙江大学部分栏目**：列表由 JS 渲染，暂未接入；
  人大已接其硕士/博士研究生栏目，浙大已接研究生信息公告等三个栏目。
- **清华求真书院**：未找到可用的独立通知栏目。
- **聚合源的链接**：保研站的条目跳到它自己的详情页（原通知需登录）；申研派汇总表的链接直达各校原通知，
  但该仓库每年换名，明年春天需要在 `sources.json` 里更新地址。
- 抓取频率很低（每天 2 次，每次每个列表页 1 个请求），只访问公开页面。部分高校证书链有问题，抓取时不校验证书。
- 关于**微信小程序**：需要一个已注册的小程序 AppID 和开发者工具上传，订阅消息还要逐条申请模板，
  无法在这里替你完成。本项目提供的是移动端网站；同一套 `/api/notices` 接口可以直接给小程序当后端。
