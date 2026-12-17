# RESUME — 数学保研营通知聚合

> 断点续作检查点。被打断后先读本文件和 TodoRead，从"当前断点"继续，不要重做已完成项。
> 最后更新：2026-12-17 19:50　**状态：开发与验收已完成，剩余事项都需要用户本人操作（见下）。**

## 项目目标

手机端可用的网站：每天自动抓取国内高校数学学院官网的通知，判断是否与研究生招生有关
（夏令营/学术营/推免/直博/硕博招生），相关的收进网站并推送到手机。

## 已完成并实测通过

- 抓取：31/31 个源成功（28 所院校官网 + 3 个聚合源；川大因瑞数反爬停用）。配置在 `config/sources.json`。
  导入一轮约 90 秒；之后每轮约 25 秒、零重复。当前库内 345 条招生相关通知（夏令营 106 / 推免 79 / 直博·博士 79 / 考研 56 / 其他 25）。
- 解析：通用列表识别（含拆分日期、同行重复链接）、正文/发布日期/报名截止日期提取、Markdown 汇总表、页面内嵌 JSON、坏字节编码。
- 判定：`app/classifier.py` 规则打分，回归测试 `python tools/test_classifier.py` 44/44；人工抽查收录/过滤结果无明显误收漏判。
- 网站：`app/static/`，手机视口实测通过（分类/学校/时间筛选、搜索、截止状态、抓取状态面板、静态模式）。
- 定时：`app/scheduler.py`，下次运行时刻计算正确（默认每天 08:30、18:00）。
- 推送：5 类渠道；消息格式与 4 种 webhook 载荷已用本地假端点验证。
- 入口与文档：`crawl.py`（含 `--only` / `--no-push` / `--recheck`）、`run.py`、`start.bat`、
  `register_task.bat` / `unregister_task.bat`、`build_static.py`、`.github/workflows/daily-crawl.yml`、`README.md`。
- 当前 `data/notices.db` 已是导入完成的最终状态（全部标记为导入），网站服务正运行在 `http://127.0.0.1:8000/`。

## 剩余（需用户本人操作，代理无法代办）

- [ ] **配置推送**：复制 `config/settings.example.json` → `config/settings.json`，填入至少一个渠道的密钥
      （Server酱 / Bark / ntfy / 企业微信·钉钉·飞书 webhook / 邮箱授权码），在网站"抓取状态"里点"发送测试推送"。
      **真实送达尚未验证过**（没有可用密钥）。
- [ ] **选择常驻方式**（README"三种每天自动抓的方式"）：电脑开着 → `start.bat`；不常开 → `register_task.bat`；
      想随时随地访问 → 推到 GitHub 启用 Actions + Pages。**计划任务脚本和 GitHub Actions 工作流写好了但都没实际运行过。**
- [ ] 明年春天：`awesome-summer-camp` 仓库会换成 2027 版，到时在 `sources.json` 里确认地址（已预留 optional 条目）。

## 未接入 / 已知限制

- 川大（瑞数反爬，需真实浏览器）；东南大学、人大"通知公告"主页、浙大部分栏目（JS 渲染列表）；清华求真书院（没找到可用域名）。
- 定时的"到点自动触发"只验证了时刻计算，没有等到真实触发时刻观察。
- 微信小程序需 AppID 与开发者工具上传，未做；网站同一套 `/api/notices` 可给小程序当后端。

## 关键命令（项目根目录）

```bash
python crawl.py --no-push          # 抓一轮（--recheck 清空"不相关"记录后重判；--only pku,thu 只抓部分源）
python run.py                      # 启动网站 http://127.0.0.1:8000 （手机同一 Wi-Fi 用启动时打印的局域网地址）
python build_static.py             # 导出静态站点到 dist/
python tools/test_classifier.py    # 分类器回归测试
python tools/map_sites.py A        # 查看某批次各校栏目测绘结果（A/B/C/D）
python tools/nav_dump.py <首页URL>  # 看某站首页的栏目链接
python tools/probe_list.py <栏目页URL>   # 试提取某列表页
```

## 本机环境注意事项（排查过的坑）

- Git Bash 里 Python 输出经管道时设 `PYTHONIOENCODING=utf-8`；不要用 `cut -c` 截断中文（会整段乱码），用 `awk '{print substr($0,1,N)}'`。
- 改了 `app/server.py` 或前端后要重启 `run.py` 才生效；重建数据库前先停掉正在运行的 `run.py`（否则 db 文件被占用）。
- 用 `python -m http.server --directory dist` 托管静态站点，不要 `cd dist` 后再启动（会锁住目录，`build_static.py` 删不掉）。
- 并行子代理非常消耗额度：4 个 general-purpose 代理并行约 55 分钟就把 5 小时额度用完。批量网页探测用本地脚本（`tools/map_sites.py`）。
- 高校域名别猜：浙大是 `www.math.zju.edu.cn`（仅 http）、人大仅 http、武大和华科是 `maths.` 子域；先用 DoH 或 `nav_dump.py` 核实。
