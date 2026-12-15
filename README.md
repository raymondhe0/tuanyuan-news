# 团圆日报

每个交易日收盘后生成一页中文市场简报，发布到 news.tuanyuanmoney.com。

读者不是金融专业，主要持有大盘和科技股。每期回答三件事：发生了什么、对持仓意味着什么、能学到什么。

## 怎么运作

```
pipeline/fetch.py  →  Claude 分析并写内容  →  独立核对  →  pipeline/build.py  →  docs/
   抓数据               content/<日期>.json      VERIFY.md      检查 + 排版         网站
```

1. `fetch.py` 抓行情、新闻头条、日历，写出一份材料。
2. Claude 在一个会话里读材料、挑事、联网查出处，写出当天的内容文件。不调用 Claude API。
3. 另一个不知道写作过程的会话按 `VERIFY.md` 逐条核对事实和出处，写的会话照着改。
4. `build.py` 检查内容文件，把它和行情数字排成网页。

内容和版式是分开的：Claude 只写内容文件，页面长什么样由 `build.py` 和 `pipeline/static/` 决定。价格和涨跌幅由脚本从行情里取，内容文件里用 `{{代码:字段}}` 引用。

## 每天的用法

在这个目录里开一个 Claude Code 会话，运行 `/daily-brief`。它按 `.claude/commands/daily-brief.md` 的步骤做，写作规则在 `WRITING.md`。

手动跑各步：

```bash
python3 -m pipeline.fetch
```

```bash
python3 -m pipeline.build --check 2026-12-11
```

```bash
python3 -m pipeline.build
```

本机预览：

```bash
python3 -m http.server 8787 --directory docs
```

然后打开 http://localhost:8787 。也可以直接用浏览器打开 `docs/index.html`，页面里的链接都是相对路径。

## 目录

| 路径 | 内容 |
|---|---|
| `pipeline/config.py` | 全部配置：站名、关注的品种、新闻源、日历筛选词 |
| `pipeline/fetch.py` | 抓行情、头条、日历、几十年的指数日线 |
| `pipeline/history.py` | 历史对照：今天这种情况过去出现过多少次、之后怎样 |
| `pipeline/build.py` | 检查内容文件，生成整个网站 |
| `pipeline/run_daily.py` | 无人值守跑一期：fetch → `claude -p "/daily-brief"` → 两关都过才提交推送。VM 上 cron 调它 |
| `pipeline/watchdog.py` | 漏发检查：最近一个交易日的简报出了没有 |
| `.github/workflows/watchdog.yml` | 每个交易日晚上在 GitHub 上跑漏发检查，没出就开一个 issue |
| `curriculum.json` | 课程大纲：45 课，五个阶段 |
| `VERIFY.md` | 给核对员的规程 |
| `pipeline/static/` | 网站的样式表和交互脚本 |
| `WRITING.md` | 给 Claude 的写作规则 |
| `.claude/settings.json` | 无人值守时 Claude 能用哪些工具：只能跑 pipeline、读文件、写 `content/`、联网查；不能 git 提交推送 |
| `.claude/commands/daily-brief.md` | `/daily-brief` 命令的步骤 |
| `content/<日期>.json` | 每期的内容，Claude 写，进仓库 |
| `data/<日期>/market.json` | 每期的行情数字，进仓库，重新生成往期时要用 |
| `data/<日期>/materials.md`、`headlines.json` | 当天给 Claude 读的材料，不进仓库 |
| `docs/` | 生成的网站，GitHub Pages 从这里发布。不要手改，每次生成都会整个重建 |
| `tests/` | 测试 |

## 每天自动发布（VM）

每个交易日由一台单独的小 GCP VM 跑，不依赖本机开着。VM：`tuanyuan-news`，e2-micro，us-central1-a，项目 macro-ai-lab，Debian 12，2GB 交换空间。

```bash
gcloud compute ssh tuanyuan-news --zone=us-central1-a
```

- 仓库在 VM 的 `~/tuanyuan-news`，Python 依赖装在 `~/venv`，Claude Code 在 `~/.local/bin/claude`。
- cron 在 UTC 22:05（周一到周五，美东 17:05，夏令时 18:05）跑 `python3 -m pipeline.run_daily`，日志在 `~/logs/daily.log`。周末和休市日 fetch 报 `already_written`，直接退出。PATH 要把 `~/venv/bin` 放在最前面，Claude 会话里的 `python3` 才是装了依赖的那个：

```
5 22 * * 1-5 . $HOME/.tuanyuan_env && export PATH=$HOME/venv/bin:$HOME/.local/bin:$PATH && cd $HOME/tuanyuan-news && python3 -m pipeline.run_daily >> $HOME/logs/daily.log 2>&1
```

- Claude Code 用订阅登录，不用 API key。在 VM 上运行 `~/.local/bin/claude setup-token`，按提示在浏览器登录，拿到凭证后存进 `~/.tuanyuan_env`（`export CLAUDE_CODE_OAUTH_TOKEN=...`，权限 600）。凭证过期后（漏发邮件会提醒），重做这一步。
- VM 上的 Claude 要“信任”仓库文件夹，`.claude/settings.json` 的权限清单才生效：`~/.claude.json` 里 `projects["/home/ray/tuanyuan-news"].hasTrustDialogAccepted` 设为 true。不信任时清单被忽略，所有工具都会被拒。
- 推送用只对这个仓库有写权限的 deploy key（VM 上 `~/.ssh/tuanyuan_deploy`，`~/.ssh/config` 让 github.com 用它）。
- 没发出来时，当晚 `watchdog.yml` 开 issue，GitHub 发邮件。

手动试跑（不提交不推送）：

```bash
python3 -m pipeline.run_daily --no-push
```

## fetch.py

```bash
python3 -m pipeline.fetch --date 2026-12-11
```

- 不带 `--date` 时取最近一个已收盘的交易日。盘中运行（美东 16:10 之前）会用前一个交易日。
- 新闻只取上一个交易日 16:00（美东）之后发布的，所以周一的材料包含整个周末。
- 核心行情（体温表六项和 VIX）拿不到时退出码是 2，这时不要出简报。其他数据源失败只记进材料的“没拿到的数据”。
- 最后两行输出 `SESSION=<交易日>` 和 `STATUS=new` 或 `STATUS=already_written`。
- Nasdaq 的经济日历接口有一天的偏移：问某一天，返回的是前一天的事件。`fetch.py` 按 `config.NASDAQ_ECON_QUERY_SHIFT_DAYS` 修正，并用“初请失业金固定在周四”做自检；自检不过会写进“没拿到的数据”。
- 历史对照用标普 500（1950 年起）和纳指 100（1986 年起）的全部日线算，只看价格，不含分红。当天的涨跌够大才会有对照，门槛在 `config.HISTORY_INDEXES`。

数据源都不需要密钥：行情来自 Yahoo Finance（yfinance 库），国债利率来自美国财政部，头条来自各媒体的公开 RSS，日历来自 Nasdaq。列表在 `pipeline/config.py`。

## build.py

- 内容文件只要有一处不合格，整个网站都不生成，原来的 `docs/` 保持不变。
- 检查的内容：必填字段、每段字数上限、数字引用是否存在、名词标记和名词表是否对得上、来源链接、清单里不能有 GOOGL、回头看的判断编号必须来自更早的期。
- 还检查：每件事至少一个原始文件或主流媒体的来源；课的编号在大纲里且没讲过；历史对照的编号存在、读法里没有数字；有核对记录；`quiet` 只能用在行情确实平静的日子；更正的日期不早于那一期。
- 生成的页面：首页（最新一期）、每期一页 `docs/<年>/<月>/<日>/`、往期、课程（整份大纲和进度）、判断记录。

## 漏发提醒

```bash
python3 -m pipeline.watchdog --now 2026-12-15T22:30 --since 2026-12-14
```

- 输出 `OK <日期>`、`MISSING=<日期>`、`NOT_ENABLED` 或 `HOLIDAYS_EXPIRED`；漏发时退出码是 3。
- `config.PUBLISH_SINCE` 空着时不检查（现在就是空的，因为每日发布还没启用）。
- GitHub 上的定时任务每个交易日美东晚上 10:30 跑一次，漏发就在仓库里开一个 issue，GitHub 会给仓库主人发邮件。它在 GitHub 的服务器上跑，电脑关着也能提醒。
- 首页也会提示读者：最新一期之后已经过了完整的交易日时，顶部出现一条“之后的简报还没出”。
- 休市日表 `config.MARKET_HOLIDAYS` 只列到 `HOLIDAYS_THROUGH` 这一年，过期后漏发检查会报 `HOLIDAYS_EXPIRED`，要手动补。

## 测试

```bash
python3 -m pytest -q
```

测试不联网，`tests/conftest.py` 会拦下所有网络请求。`tests/fixtures/` 里是 2026-12-11 的真实行情和内容。

## 发布

网站由 GitHub Pages 托管：仓库 `main` 分支的 `docs/` 目录，自定义域名 news.tuanyuanmoney.com（域名商那里有一条 `news` 的 CNAME 记录指向 GitHub Pages），强制 HTTPS。推送到 `main` 后一两分钟网站自动更新。`docs/CNAME` 由 `build.py` 写。

每日自动发布还没启用：现在每期都是手动提交推送。

## 说明

个人学习笔记，由 AI 整理，可能有错，不构成投资建议。
