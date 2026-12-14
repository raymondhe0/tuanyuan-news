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
