# 团圆日报

每个交易日收盘后生成一页中文市场简报，发布到 news.tuanyuanmoney.com。

读者不是金融专业，主要持有大盘和科技股。每期回答三件事：发生了什么、对持仓意味着什么、能学到什么。

## 一张图看懂

**写稿的和检查的是两个互相看不见的 Claude，发不发由脚本决定。**

读者看到的一期按这个顺序排：结论 → 今天的矛盾 → 对你 → 连续剧情 → 今日一课 → 数字和日历 → 带走什么。怎么写才算清楚，准则在 `WRITING.md` 的“把话说清楚的准则”。

```mermaid
flowchart TD
    A["工作日 UTC 22:05<br/>定时任务启动"] --> B["① 抓数据<br/>行情、头条、日历"]
    B --> C{"有新的交易日吗？"}
    C -- "没有：周末、休市、已写过" --> Z["今天不用发"]
    C -- "有" --> D["② 写稿员（Claude）<br/>找矛盾、查出处、写稿"]
    D --> E{"③ 格式检查<br/>过了吗？"}
    E -- "没过" --> X
    E -- "过了" --> F["④ 检查员（Claude）<br/>打开每个来源、逐句查"]
    F --> G{"有必须改的吗？"}
    G -- "有，还没改满两轮" --> H["⑤ 写稿员改稿"]
    H --> E
    G -- "改了两轮还有" --> X["不发<br/>稿子移走，留下报告"]
    G -- "没有" --> I["⑥ 排版成网页<br/>推送到 GitHub"]
    I --> J["news.tuanyuanmoney.com<br/>一两分钟后更新"]
    X --> K["当晚漏发检查<br/>开 issue，发邮件"]

    classDef ai fill:#b9c2ff,stroke:#2f3fb5,color:#14172b
    classDef script fill:#f4f4f6,stroke:#8a8d99,color:#14172b
    classDef bad fill:#fbe5e2,stroke:#c2352a,color:#14172b
    classDef good fill:#dff3e9,stroke:#0d7a54,color:#14172b
    class A,B,C,E,G,Z script
    class D,F,H ai
    class X,K bad
    class I,J good
```

蓝色是 Claude 做的，灰色是普通脚本。绿色是发出去了，红色是没发。检查员第一次只提了小建议时，也会退回去改一次。

## 每一步在做什么

| 步骤 | 谁做 | 读什么 | 交出什么 | 出错会怎样 |
|---|---|---|---|---|
| ① 抓数据 | `fetch.py` | Yahoo 行情、财政部利率、12 个新闻源、Nasdaq 日历 | `materials.md`、`market.json` | 核心行情拿不到：10 分钟后再试一次，还不行就不发。其他数据缺了，写进页面 |
| ② 写稿 | 写稿员 | 材料、`WRITING.md`、原始网页 | `content/<日期>.json` | 没写完：不发 |
| ③ 格式检查 | `build.py --check` | 稿子 | 过或不过 | 不过：不发 |
| ④ 检查事实 | 检查员 | 稿子、材料、`VERIFY.md`、每个来源的原文 | 一份报告 `inspection-N.json` | 漏查一个来源、来源打不开或不支持稿子，都算没过 |
| ⑤ 改稿 | 写稿员 | 检查员的报告 | 改好的稿子 | 一处都没改，或改了两轮还有错：不发 |
| ⑥ 发布 | `build.py`、`run_daily.py` | 稿子和行情 | `docs/` 里的网页 | 推送失败：不发 |

## 东西放在哪

```mermaid
flowchart TD
    subgraph WEB["外部网站"]
        S["行情、新闻、日历<br/>和原始公告"]
    end
    subgraph VM["一台小 VM（全天开着）"]
        P["run_daily.py<br/>总指挥"]
        W["写稿员<br/>只能写 content/"]
        V["检查员<br/>只能看，不能改"]
        P --> W
        P --> V
    end
    subgraph GH["GitHub"]
        R["仓库<br/>代码、稿子、网页"]
        T["漏发检查"]
        R --> T
    end
    S --> P
    S --> W
    S --> V
    P -- "只有它能推送" --> R
    R --> N["news.tuanyuanmoney.com"]

    classDef ai fill:#b9c2ff,stroke:#2f3fb5,color:#14172b
    classDef script fill:#f4f4f6,stroke:#8a8d99,color:#14172b
    class S,P,R,T,N script
    class W,V ai
    style WEB fill:#ffffff,stroke:#c9cbd3,color:#14172b
    style VM fill:#ffffff,stroke:#c9cbd3,color:#14172b
    style GH fill:#ffffff,stroke:#c9cbd3,color:#14172b
```

- **数字不归 Claude 管。** 稿子里写 `{{代码:字段}}`，价格和涨跌幅由脚本从行情里填。
- **内容和版式分开。** Claude 只写内容文件，页面长什么样由 `build.py` 和 `pipeline/static/` 决定。
- **不用 Claude API。** 写稿员和检查员都用 Claude Code 的订阅登录。

## 想改什么，改哪个文件

| 想改的 | 文件 |
|---|---|
| 选什么事、怎么写 | `WRITING.md` |
| 检查员查什么、多严 | `VERIFY.md` |
| 关注哪些股票、看哪些新闻源、最多改几轮 | `pipeline/config.py` |
| 课程讲什么 | `curriculum.json` |
| 页面长什么样 | `pipeline/build.py`、`pipeline/static/` |
| 流程的先后 | `pipeline/run_daily.py` |

## 还要改进的地方

按对读者的影响排：

1. **新版式刚上线。** 2026-12-28 起每期有“今天的矛盾”、连续剧情和带思考题的课。要看几期，再决定哪里该删、哪里该加深。
2. **漏掉的日子不会自动补。** 某天没发，要手动指定日期重跑。
3. **日历常常抓不到。** 2026-12-17 起 Nasdaq 日历一直超时，要靠写稿员去官方网站查。
4. **没有讲股票贵不贵。** 市盈率这类估值数据，还没找到可靠的免费来源。
5. **日历和“对你”没附来源链接。** 检查员会查，但读者看不到出处。
6. **行情晚到会被当成休市。** 脚本拿到的还是前一天，就会以为今天不用发。
7. **漏发提醒会迟到。** GitHub 的定时任务有时晚几个小时才跑。
8. **检查员也会漏。** 它能减少错误，不能保证没有错误。

## 手动写一期

平时不用手动写。要手动时，在这个目录里开一个 Claude Code 会话，运行 `/daily-brief`，写完再叫检查员：

```bash
python3 -m pipeline.inspector 2026-12-11
```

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
| `pipeline/run_daily.py` | 无人值守跑一期：fetch → 写稿员 → 检查员 ⇄ 写稿员改 → 两关都过才提交推送。VM 上 cron 调它 |
| `pipeline/rewrite.py` | 把旧的一期按新版式重写：判断、课和更正不许动，也要过检查员。只在需要时手动跑 |
| `pipeline/inspector.py` | 检查员：启动进程、收报告、判断能不能发、填核对记录 |
| `pipeline/watchdog.py` | 漏发检查：最近一个交易日的简报出了没有 |
| `.github/workflows/watchdog.yml` | 每个交易日晚上在 GitHub 上跑漏发检查，没出就开一个 issue |
| `curriculum.json` | 课程大纲：45 课，五个阶段 |
| `VERIFY.md` | 给检查员的规程 |
| `pipeline/static/` | 网站的样式表和交互脚本 |
| `WRITING.md` | 给 Claude 的写作规则 |
| `.claude/settings.json` | 无人值守时 Claude 能用哪些工具：只能跑 pipeline、读文件、写 `content/`、联网查；不能 git 提交推送 |
| `.claude/commands/daily-brief.md` | `/daily-brief` 命令的步骤 |
| `.claude/commands/rewrite-brief.md` | `/rewrite-brief`：写稿员重写旧的一期 |
| `.claude/commands/fix-brief.md` | `/fix-brief`：写稿员按检查员的报告改稿 |
| `content/<日期>.json` | 每期的内容，Claude 写，进仓库 |
| `data/<日期>/market.json` | 每期的行情数字，进仓库，重新生成往期时要用 |
| `data/<日期>/materials.md`、`headlines.json` | 当天给 Claude 读的材料，不进仓库 |
| `data/<日期>/inspection-*.json`、`blocked.json` | 检查员每次的报告、没通过的稿子，不进仓库 |
| `docs/` | 生成的网站，GitHub Pages 从这里发布。不要手改，每次生成都会整个重建 |
| `tests/` | 测试 |

## 每天自动发布（VM）

每个交易日由 GCP VM `personal-agent`（e2-micro，2GB 交换空间）跑，不依赖自己的电脑开着。

- 仓库在 VM 的 `~/tuanyuan-news`，Python 依赖装在 `~/tuanyuan-venv`，Claude Code 在 `~/.local/bin/claude`。
- cron 在 UTC 22:05（周一到周五，美东 17:05，夏令时 18:05）启动，日志在 `~/logs/daily.log`。周末和休市日 fetch 报 `already_written`，直接退出：

```
5 22 * * 1-5 . $HOME/.tuanyuan_env && cd $HOME/tuanyuan-news && python3 -m pipeline.run_daily >> $HOME/logs/daily.log 2>&1
```

- `~/.tuanyuan_env` 设两件事：PATH 把 `~/tuanyuan-venv/bin` 放在最前面，Claude 会话里的 `python3` 才是装了依赖的那个；`ENABLE_CLAUDEAI_MCP_SERVERS=false`，不加载邮箱、网盘等连接器。
- Claude Code 用这台 VM 上的订阅登录，不用 API key。登录失效后（漏发邮件会提醒），在 VM 上重新登录。
- VM 上的 Claude 要“信任”仓库文件夹，`.claude/settings.json` 的权限清单才生效：`~/.claude.json` 里 `projects["<仓库的完整路径>"].hasTrustDialogAccepted` 设为 true。不信任时清单被忽略，写稿员存不了稿。检查员不看这份清单，它的权限写在 `inspector.py` 里。
- 推送用只对这个仓库有写权限的 deploy key（VM 上 `~/.ssh/tuanyuan_deploy`，仓库的 `core.sshCommand` 指定用它）。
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

10 年期美债利率用财政部的数。财政部当天还没公布时才用 Yahoo 的，并写进“没拿到的数据”。

数据源都不需要密钥：行情来自 Yahoo Finance（yfinance 库），国债利率来自美国财政部，头条来自各媒体的公开 RSS，日历来自 Nasdaq。列表在 `pipeline/config.py`。

## build.py

- 内容文件只要有一处不合格，整个网站都不生成，原来的 `docs/` 保持不变。
- 检查的内容：必填字段、每段字数上限、数字引用是否存在、名词标记和名词表是否对得上、来源链接、清单里不能有 GOOGL、回头看的判断编号必须来自更早的期。
- 新版式还检查：必填的几节、空标题、空话和“前者后者”、每种解释都有反面理由、剧情线不能悄悄消失、只写已发生的事。
- 还检查：每件事至少一个原始文件或主流媒体的来源；课的编号在大纲里且没讲过；历史对照的编号存在、读法里没有数字；有核对记录；`quiet` 只能用在行情确实平静的日子；更正的日期不早于那一期。
- 生成的页面：首页（最新一期）、每期一页 `docs/<年>/<月>/<日>/`、往期、课程（整份大纲和进度）、判断记录。

## 漏发提醒

```bash
python3 -m pipeline.watchdog --now 2026-12-15T22:30 --since 2026-12-14
```

- 输出 `OK <日期>`、`MISSING=<日期>`、`NOT_ENABLED` 或 `HOLIDAYS_EXPIRED`；漏发时退出码是 3。
- `config.PUBLISH_SINCE` 空着时不检查。现在从 2026-12-14 起检查。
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

## 说明

个人学习笔记，由 AI 整理，可能有错，不构成投资建议。
