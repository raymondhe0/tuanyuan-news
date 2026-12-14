# 团圆日报

每个交易日收盘后生成一页中文市场简报，发布到 news.tuanyuanmoney.com。

读者不是金融专业，主要持有大盘和科技股。每期回答三件事：发生了什么、对持仓意味着什么、能学到什么。

## 怎么运作

```
pipeline/fetch.py  →  Claude 分析并写内容  →  pipeline/build.py  →  docs/
   抓数据               content/<日期>.json        检查 + 排版         网站
```

1. `fetch.py` 抓行情、新闻头条、日历，写出一份材料。
2. Claude 在一个会话里读材料、挑事、联网查出处，写出当天的内容文件。不调用 Claude API。
3. `build.py` 检查内容文件，把它和行情数字排成网页。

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
| `pipeline/fetch.py` | 抓行情、头条、日历 |
| `pipeline/build.py` | 检查内容文件，生成整个网站 |
| `pipeline/static/` | 网站的样式表和交互脚本 |
| `WRITING.md` | 给 Claude 的写作规则 |
| `.claude/commands/daily-brief.md` | `/daily-brief` 命令的步骤 |
| `content/<日期>.json` | 每期的内容，Claude 写，进仓库 |
| `data/<日期>/market.json` | 每期的行情数字，进仓库，重新生成往期时要用 |
| `data/<日期>/materials.md`、`headlines.json` | 当天给 Claude 读的材料，不进仓库 |
| `docs/` | 生成的网站，GitHub Pages 从这里发布。不要手改，每次生成都会整个重建 |
| `tests/` | 测试 |

## fetch.py

```bash
python3 -m pipeline.fetch --date 2026-12-11
```

- 不带 `--date` 时取最近一个已收盘的交易日。盘中运行（美东 16:10 之前）会用前一个交易日。
- 新闻只取上一个交易日 16:00（美东）之后发布的，所以周一的材料包含整个周末。
- 核心行情（体温表六项和 VIX）拿不到时退出码是 2，这时不要出简报。其他数据源失败只记进材料的“没拿到的数据”。
- 最后两行输出 `SESSION=<交易日>` 和 `STATUS=new` 或 `STATUS=already_written`。

数据源都不需要密钥：行情来自 Yahoo Finance（yfinance 库），国债利率来自美国财政部，头条来自各媒体的公开 RSS，日历来自 Nasdaq。列表在 `pipeline/config.py`。

## build.py

- 内容文件只要有一处不合格，整个网站都不生成，原来的 `docs/` 保持不变。
- 检查的内容：必填字段、每段字数上限、数字引用是否存在、名词标记和名词表是否对得上、来源链接、清单里不能有 GOOGL、回头看的判断编号必须来自更早的期。
- 生成的页面：首页（最新一期）、每期一页 `docs/<年>/<月>/<日>/`、往期、课程、判断记录。

## 测试

```bash
python3 -m pytest -q
```

测试不联网，`tests/conftest.py` 会拦下所有网络请求。`tests/fixtures/` 里是 2026-12-11 的真实行情和内容。

## 发布

还没启用。计划：把这个仓库推到 GitHub，Pages 从 `main` 分支的 `docs/` 发布，在域名商那里加一条 `news` 的 CNAME 记录指向 GitHub Pages。`docs/CNAME` 已由 `build.py` 写好。

## 说明

个人学习笔记，由 AI 整理，可能有错，不构成投资建议。
