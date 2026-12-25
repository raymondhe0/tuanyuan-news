"""站点和数据源的全部配置。改关注的品种、新闻源、日历关键词都只改这里。"""

SITE_NAME = "团圆日报"
SITE_TAGLINE = "每天几分钟，看懂市场"
SITE_DOMAIN = "news.tuanyuanmoney.com"

# 体温表的六格：代码、名称、副标题、数值格式、涨跌显示方式（pct 百分比 / bp 基点）
TILES = [
    ("^GSPC", "标普 500", "美国 500 家大公司", "{:,.2f}", "pct"),
    ("^NDX", "纳指 100", "科技股为主，QQQ 跟的就是它", "{:,.2f}", "pct"),
    ("^TNX", "10 年期美债利率", "所有资产定价的锚", "{:.2f}%", "bp"),
    ("DX-Y.NYB", "美元指数", "美元对一篮子货币", "{:.2f}", "pct"),
    ("CL=F", "原油（WTI）", "美元 / 桶", "${:.2f}", "pct"),
    ("GC=F", "黄金", "美元 / 盎司", "${:,.1f}", "pct"),
]
MOOD_SYMBOL = "^VIX"
# VIX 刻度：下限、三个分界、上限，对应 平静 / 正常 / 紧张 / 恐慌
MOOD_SCALE = (10, 15, 20, 30, 40)
MOOD_LABELS = ("平静", "正常", "紧张", "恐慌")

SECTORS = [
    ("XLK", "科技"), ("XLC", "通信服务"), ("XLY", "可选消费"), ("XLI", "工业"), ("XLRE", "房地产"),
    ("XLB", "材料"), ("XLV", "医疗"), ("XLF", "金融"), ("XLP", "必需消费"), ("XLU", "公用事业"), ("XLE", "能源"),
]
# 大科技股一览。不含 GOOGL / GOOG。
STOCKS = [
    ("NVDA", "英伟达"), ("MSFT", "微软"), ("AAPL", "苹果"), ("AMZN", "亚马逊"), ("META", "Meta"), ("TSLA", "特斯拉"),
    ("AVGO", "博通"), ("TSM", "台积电"), ("AMD", "AMD"), ("ORCL", "甲骨文"), ("NFLX", "奈飞"), ("PLTR", "Palantir"),
]
# 只进材料、不单独上页面的品种
EXTRA = [("^DJI", "道琼斯"), ("^RUT", "罗素 2000 小盘股"), ("QQQ", "QQQ"), ("SPY", "SPY"), ("SMH", "半导体 ETF"),
         ("MU", "美光"), ("BTC-USD", "比特币")]
# 这些拿不到就不出简报
CORE_SYMBOLS = [t[0] for t in TILES] + [MOOD_SYMBOL]
# 不进清单、不进股票表的代码
EXCLUDED_TICKERS = ("GOOGL", "GOOG")

VALUE_FORMATS = {t[0]: t[3] for t in TILES}

FEEDS = [
    ("CNBC 头条", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114"),
    ("CNBC 经济", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("华尔街日报 市场", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("金融时报 市场", "https://www.ft.com/markets?format=rss"),
    ("纽约时报 商业", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("BBC 商业", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("路透（经 Google 新闻）", "https://news.google.com/rss/search?q=site:reuters.com+markets+OR+economy+OR+fed+when:3d&hl=en-US&gl=US&ceid=US:en"),
    ("美联社（经 Google 新闻）", "https://news.google.com/rss/search?q=site:apnews.com+stocks+OR+economy+OR+fed+when:3d&hl=en-US&gl=US&ceid=US:en"),
    ("Google 新闻 股市", "https://news.google.com/rss/search?q=stock+market+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Techmeme", "https://www.techmeme.com/feed.xml"),
    ("美联储新闻稿", "https://www.federalreserve.gov/feeds/press_all.xml"),
]
MAX_ITEMS_PER_FEED = 25

NASDAQ_EARNINGS = "https://api.nasdaq.com/api/calendar/earnings?date={date}"
NASDAQ_ECON = "https://api.nasdaq.com/api/calendar/economicevents?date={date}"
TREASURY_CURVE = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                  "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
CALENDAR_DAYS_AHEAD = 5
# Nasdaq 的经济日历接口：问某一天，返回的是前一天的事件（2026-12-13 实测）。所以要某天的事件，得问后一天。
# 财报日历没有这个问题。
NASDAQ_ECON_QUERY_SHIFT_DAYS = 1
# 自检用：这个数据固定在周四公布（weekday 3）。它要是落在别的日子，说明上面的偏移变了。
ECON_WEEKDAY_ANCHOR = ("Initial Jobless Claims", 3)
EARNINGS_MIN_MARKET_CAP = 50e9
EARNINGS_MAX_PER_DAY = 6
# 美国经济日历只留这些（按事件名里的关键词）
ECON_KEYWORDS = (
    "CPI", "PPI", "PCE", "Nonfarm", "Unemployment Rate", "Retail Sales", "GDP", "FOMC", "Fed Interest Rate",
    "ISM Manufacturing PMI", "ISM Non-Manufacturing PMI", "ISM Services PMI", "Initial Jobless Claims", "JOLT",
    "Consumer Confidence", "Michigan Consumer Sentiment", "S&P Global Manufacturing PMI", "S&P Global Services PMI",
    "Housing Starts", "Durable Goods", "Fed Chair",
)
# 名字里带这些的不要（官员讲话、模型估算）
ECON_EXCLUDE = ("Speaks", "GDPNow")
# 其他国家只留央行议息
FOREIGN_KEYWORDS = ("Interest Rate Decision",)
FOREIGN_COUNTRIES = ("Japan", "Euro Zone", "United Kingdom", "China")

# ── 来源等级 ──────────────────────────────────────────────────────────
# 原始文件：政府、央行、监管机构自己发布的东西。所有 .gov 域名也算。
PRIMARY_DOMAINS = (
    "federalreserve.gov", "bls.gov", "bea.gov", "treasury.gov", "sec.gov", "census.gov", "eia.gov",
    "ecb.europa.eu", "bankofengland.co.uk", "boj.or.jp", "imf.org", "bis.org",
)
# 主流媒体：有自己的记者和更正制度。
MAJOR_DOMAINS = (
    "reuters.com", "apnews.com", "bloomberg.com", "wsj.com", "ft.com", "cnbc.com", "nytimes.com", "bbc.com",
    "bbc.co.uk", "marketwatch.com", "barrons.com", "economist.com", "washingtonpost.com", "axios.com",
    "theguardian.com", "nikkei.com", "finance.yahoo.com", "cnn.com", "npr.org", "politico.com", "theinformation.com",
    "abcnews.go.com", "nbcnews.com", "cbsnews.com",
)
# 通讯社和电视网的稿子常被别的网站转载。来源写了 "agency" 且在这个名单里，就按主流媒体算；
# 核对时要打开页面确认署名确实是它。
WIRE_AGENCIES = ("美联社", "路透", "彭博", "ABC News")

# ── 历史对照 ──────────────────────────────────────────────────────────
# 代码、名称、从哪年算起、单日涨跌至少多少才算（%）、五个交易日涨跌至少多少才算（%）
HISTORY_INDEXES = [
    ("^GSPC", "标普 500", 1950, 1.5, 2.5),
    ("^NDX", "纳指 100", 1986, 2.5, 4.0),
]
HISTORY_PREFIX = {"^GSPC": "spx", "^NDX": "ndx"}
# 离历史最高点的跌幅分档（%）
HISTORY_DRAWDOWN_LEVELS = (5, 10, 15, 20, 30, 40)
# 之后多久：字段名、交易日数、叫法
HISTORY_HORIZONS = (("m1", 21, "一个月后"), ("y1", 252, "一年后"))
# 出现次数少于这个数，页面上提醒“次数太少”
HISTORY_FEW = 10

# ── 平静的一天 ────────────────────────────────────────────────────────
# 内容文件写 "quiet": true 时，这些品种当天的涨跌（%）不能超过这里的数
QUIET_MAX_MOVE = {"^GSPC": 0.75, "^NDX": 1.0}

# ── 无人值守运行 ──────────────────────────────────────────────────────
# VM 上 claude -p 用的模型。不指定时命令行用默认模型（2026-12-15 VM 上是 Sonnet）。
CLAUDE_MODEL = "claude-opus-5-5"
# 检查员用的模型。它是另一个进程，看不到写稿的过程。
INSPECTOR_MODEL = CLAUDE_MODEL
# 检查没通过时，写稿员最多改几轮。每改一轮，检查员都重查一次。
MAX_FIX_ROUNDS = 3

# ── 新版式 ────────────────────────────────────────────────────────────
# 从这个交易日起，不平静的一天必须有“今天的矛盾”、连续剧情、带思考题的课和“带走什么”。更早的各期保持原样。
LAYOUT_SINCE = "2026-12-28"
# 小标题要写成一句说出结论的话，这些空标题不许用
EMPTY_TITLES = ("对你意味着什么", "接下来看什么", "今天的矛盾", "连续剧情", "今日一课", "市场动态", "总结", "值得关注")
# 空话和要读者往回找的指代，新版式里不许出现
BANNED_PHRASES = ("值得关注", "拭目以待", "不容忽视", "综上所述", "如上所述", "前者", "后者", "众所周知")

# ── 漏发提醒 ──────────────────────────────────────────────────────────
# 从哪个交易日起要求每天都有一期（YYYY-MM-DD）。空着表示每日发布还没启用，不提醒。
PUBLISH_SINCE = "2026-12-14"
# 美股休市日。只列到 HOLIDAYS_THROUGH 这一年，过了要补。
MARKET_HOLIDAYS = (
    "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
    "2027-09-06", "2027-11-25", "2027-12-24",
)
HOLIDAYS_THROUGH = 2027
