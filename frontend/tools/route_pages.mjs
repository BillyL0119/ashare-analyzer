// After `vite build`: write dist/<route>.html for each top-level page with its own title,
// description, Open Graph tags and canonical URL, so crawlers and link previews stop seeing every
// page as a copy of the home page. The app itself is unchanged: same scripts, same SPA routing.
// nginx picks these up with `try_files $uri $uri.html /index.html;` in `location /`. (Not
// dist/<route>/index.html: a directory makes nginx redirect /heatmap to /heatmap/.)
// dist/cases/<id>.html, one page per economics case, is written by the backend instead
// (backend/services/case_pages.py), which rewrites them whenever this build replaces index.html.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { ROUTE_ROOTS } from '../src/routes.js'

// The build's folder: dist.next during `npm run build` (tools/swap_dist.mjs then puts it in place of dist)
const dist = join(dirname(fileURLToPath(import.meta.url)), '..', process.env.BFS_OUT || 'dist')
const base = readFileSync(join(dist, 'index.html'), 'utf8')

const PAGES = {
  screener: ['美股选股器 - 按行业、市值、估值筛选 5000+ 美国上市公司 | BestFriendStock',
    '免费美股选股器：按行业、市值、市盈率、涨跌幅、成交量和 52 周高点筛选 5000 多家美国上市公司，实时报价，一键查看个股分析。专为学生设计，仅供学习。'],
  heatmap: ['市场热力图 - 美股与A股板块涨跌全景 | BestFriendStock',
    '一张图看懂今天的市场：美股市值前 500 家公司和 A 股重点公司按板块分组，面积代表市值，颜色代表涨跌。点击任意方块查看个股。'],
  macro: ['财经日历 - 经济数据、财报、新股上市、拆股与分红日历 | BestFriendStock',
    '按周查看美股财经日历：CPI、非农、美联储议息等经济数据（预期值、前值、实际值及通俗解释），以及每天的公司财报、新股上市、拆股和除息分红。'],
  factors: ['因子实验室 - 用十年真实价格检验动量、低波动选股规则 | BestFriendStock',
    '免费的量化因子学习工具：用每个月当时的标普 500 成分股和含分红的十年真实价格回测动量和低波动规则，看扣除成本后的收益、回撤、是否只是运气，以及幸存者偏差会把结果美化多少，并查看今天按因子排名靠前的股票。仅供学习，不构成投资建议。'],
  news: ['每日大事件 - 市场重大新闻 | BestFriendStock', '每天汇总影响美股和 A 股的重要新闻，按市场、经济、公司分类，中英文来源。'],
  bank_views: ['大行观点 - 顶级投行研究观点汇总 | BestFriendStock', '高盛、摩根士丹利、摩根大通等投行对市场、行业和个股的公开观点汇总，附 AI 速读。'],
  class: ['班级 - 老师布置作业、查看全班模拟交易与学习进度 | BestFriendStock',
    '经济学老师的免费班级工具：学生用班级码加入，老师布置会自动完成的学习任务和历史穿越作业，查看全班的模拟交易收益与进度，导出 CSV。'],
  cases: ['经济学案例库 - IB、A-Level、AP 论文可用的真实新闻案例 | BestFriendStock',
    '每天从真实新闻里挑出经济学论文可用的案例：对应 IB、A-Level、AP、IGCSE 考纲知识点，附可引用的数据、评估角度和练习题。'],
  diagrams: ['经济学图表实验室 - 可拖动的供求、AD-AS、外部性、汇率、关税图 | BestFriendStock',
    '免费的经济学互动图表：拖动曲线或选择真实冲击（OPEC 减产、央行加息），图表按 IB、A-Level、AP 的标注习惯自动重画，附通俗解释、对应考纲章节和用到这张图的新闻案例。'],
  governor: ['当一次美联储主席 - 回到2021通胀、1979沃尔克、2007金融危机亲手决定利率 | BestFriendStock',
    '免费的央行模拟游戏：回到真实的历史关头，每个季度决定美国的利率，看通胀、失业和通胀预期怎么变化，最后和真实的美联储比成绩。数据来自美联储官方数据库。'],
  'time-machine': ['历史穿越交易 - 回到2008金融危机、2020疫情暴跌、2015股灾做投资决定 | BestFriendStock',
    '回到真实的历史时刻：只能看到当天以前的真实行情和新闻，用虚拟资金一天天做决定，结束后和一直持有指数基金比较，并学习 A-Level、IB、AP 对应考点。'],
  'kline-training': ['K线训练 - 遮住后面的走势先判断，再和抛硬币比成绩 | BestFriendStock',
    '免费的 K 线训练：随机抽一只真实股票的一段真实历史，隐去名字和日期，先判断之后收盘价更高还是更低，再揭晓答案。成绩会和抛硬币、每次都答“更高”放在一起，并告诉你这样的成绩单靠运气有多容易得到。'],
  paper: ['模拟炒股 - 用虚拟资金练习美股与A股交易 | BestFriendStock', '免费模拟炒股：美股 10 万美元、A 股 100 万元虚拟资金，实时价格成交，收益曲线与标普 500 / 沪深 300 对比，全球排行榜。'],
  study: ['经济学学习中心 - A-Level、IB、AP、IGCSE 与美股入门 | BestFriendStock', '结合真实市场案例学习经济学：A-Level、IB、AP 宏微观、IGCSE 课程知识点，以及美股和 K 线入门。'],
  universities: ['全球商学院指南 - 100+ 顶尖商学院与 AI 模拟面试 | BestFriendStock', '全球 100 多所顶尖商学院的排名、学费、录取要求和就业数据，支持学校对比，以及 AI 招生模拟面试与录取评估。'],
  career: ['金融求职指南 - 投行、研究、交易岗位与 AI 模拟面试 | BestFriendStock', '了解投行、股票研究、交易、资管等金融岗位的工作内容、薪资和招聘时间线，并用 AI 进行技术面和行为面模拟面试。'],
  'ai-teacher': ['AI 经济学老师 - 免费的股票与经济学问答 | BestFriendStock', '随时向 AI 老师提问投资和经济学问题，按你的水平讲解，支持中文、英文、日语、韩语和法语。'],
  about: ['关于我们 - 给学生做的免费股票与经济学学习网站 | BestFriendStock', 'Best Friend Stock 是谁做的、为什么做、靠什么运行：一个面向中学生和大学生的免费学习网站，没有广告，不卖数据，不提供投资建议。'],
  methodology: ['计算方法与数据来源 - 行情、指标、蒙特卡洛和回测是怎么算的 | BestFriendStock', '网站上每个数字的来历：行情和财报数据的来源与延迟，技术指标、估值、蒙特卡洛范围、回测和 AI 内容的计算方法与局限。'],
  terms: ['用户协议与免责声明 | BestFriendStock', '使用 Best Friend Stock 的条件：仅供学习，不构成投资建议；数据可能延迟或有误；模拟交易使用虚拟资金；账号、内容和责任范围。'],
  contact: ['联系我们 - 报告数据错误、提建议、老师合作 | BestFriendStock', '发现数据错误或页面问题、有功能建议，或者想在课堂上使用本网站，都可以在这里给我们留言。'],
  privacy: ['隐私政策 | BestFriendStock', 'Best Friend Stock 网站和 iOS App 收集哪些信息、为什么收集、怎么保护、怎么删除。我们不出售个人信息，也不用于广告。'],
}

// English versions, served at /<route>?lang=en (nginx: try_files $uri$lang_sfx.html). Google is told about both with
// hreflang links, so English searchers get these and Chinese searchers keep the Chinese pages (the default URLs stay
// Chinese so existing rankings, Baidu included, are not disturbed).
const EN = {
  '': ['Best Friend Stock | Free stock analysis, paper trading and economics for students',
    'Free for students: US and China stock charts and analysis, paper trading with $100,000 of virtual cash, an economics study center for A-Level, IB, AP and IGCSE, real-news essay cases and a business school guide.'],
  screener: ['US Stock Screener: filter 5,000+ US-listed companies | Best Friend Stock',
    'Free US stock screener: filter more than 5,000 US-listed companies by sector, market cap, P/E, price change, volume and 52-week high, with live quotes and one-click stock pages. Built for students.'],
  heatmap: ['Market Heatmap: US and China sectors at a glance | Best Friend Stock',
    "Today's market in one picture: the 500 largest US companies and key China A-shares grouped by sector, sized by market cap and coloured by today's move. Click any tile for the stock."],
  macro: ['Economic Calendar: data releases, earnings, IPOs, splits and dividends | Best Friend Stock',
    'The US market calendar by week: CPI, jobs reports and Fed meetings with forecast, previous and actual values explained in plain words, plus each day’s earnings, IPOs, splits and ex-dividend dates.'],
  factors: ['Factor Lab: test momentum and low-volatility rules on ten years of prices | Best Friend Stock',
    'A free quant learning tool: back-test momentum and low-volatility stock rules on the S&P 500 as it was each month, with dividends and costs, see whether a result is luck, how much survivorship bias flatters it, and today’s ranking.'],
  news: ['Daily Market News | Best Friend Stock', 'The news that moved US and China stocks today, grouped by market, economy and company, from English and Chinese sources.'],
  bank_views: ['Bank Research Views: Goldman Sachs, Morgan Stanley, JPMorgan | Best Friend Stock',
    'Public market, sector and stock views from Goldman Sachs, Morgan Stanley, JPMorgan and other banks in one place, with a short AI summary.'],
  class: ['Classes: assignments and progress for economics teachers | Best Friend Stock',
    'A free class tool for economics teachers: students join with a class code, teachers set self-checking study tasks and history-trading assignments, and see the whole class’s paper-trading returns and progress.'],
  cases: ['Economics Case Library: real-news examples for IB, A-Level and AP essays | Best Friend Stock',
    'Real news turned into economics essay examples every day, matched to IB, A-Level, AP and IGCSE syllabus points, with figures you can cite, evaluation points and practice questions.'],
  diagrams: ['Economics Diagram Lab: interactive supply and demand, AD-AS, externalities | Best Friend Stock',
    'Free interactive economics diagrams: drag a curve or pick a real shock (an OPEC cut, a rate rise) and the diagram redraws with IB, A-Level and AP labels, a plain explanation and the news cases that use it.'],
  governor: ['Be the Fed Chair: set interest rates through 2021, 1979 and 2007 | Best Friend Stock',
    'A free central-bank game: go back to real turning points, set US interest rates each quarter, watch inflation, unemployment and expectations respond, then compare your record with the real Fed. Federal Reserve data.'],
  'time-machine': ['History Time Machine: trade through 2008, 2020 and 2022 | Best Friend Stock',
    'Go back to real market moments: see only the prices and news known on each day, decide day by day with virtual money, then compare with simply holding an index fund, with the matching A-Level, IB and AP topics.'],
  'kline-training': ['K-line training: judge a hidden chart, then compare your score with a coin | Best Friend Stock',
    'Free candlestick practice on real history: a random stock with its name and dates hidden. Say whether the price ends higher or lower, see what happened, and compare your score with a coin and with always saying “higher”.'],
  paper: ['Paper Trading: practise US and China stocks with virtual cash | Best Friend Stock',
    'Free paper trading: $100,000 of virtual cash for US stocks and ¥1,000,000 for China A-shares, filled at live prices, with your return compared with the S&P 500 and a global leaderboard.'],
  study: ['Economics Study Center: A-Level, IB, AP, IGCSE and stock basics | Best Friend Stock',
    'Learn economics with real market examples: A-Level, IB, AP micro and macro and IGCSE topics, plus beginner lessons on US stocks and candlestick charts.'],
  universities: ['Business School Guide: 100+ top schools and AI mock interviews | Best Friend Stock',
    'Rankings, fees, entry requirements and graduate outcomes for more than 100 top business schools, side-by-side comparison, and AI admissions mock interviews.'],
  career: ['Finance Career Guide: banking, research and trading roles with AI mock interviews | Best Friend Stock',
    'What investment banking, equity research, trading and asset management jobs involve, what they pay and when they hire, with AI technical and behavioural mock interviews.'],
  'ai-teacher': ['AI Economics Teacher: free questions on stocks and economics | Best Friend Stock',
    'Ask the AI teacher anything about investing and economics at your level, in English, Chinese, Japanese, Korean or French.'],
  about: ['About Best Friend Stock: a free stock and economics site for students', 'Who makes Best Friend Stock, why, and how it runs: a free learning site for secondary-school and university students, with no ads, no data sales and no investment advice.'],
  methodology: ['Methods and data sources: how quotes, indicators, Monte Carlo and back-tests are computed | Best Friend Stock', 'Where every number on the site comes from: quote and filing sources and their delays, and how indicators, valuation figures, Monte Carlo ranges, back-tests and AI text are produced, with their limits.'],
  terms: ['Terms of use and disclaimer | Best Friend Stock', 'The conditions for using Best Friend Stock: for learning only, not investment advice; data may be late or wrong; paper trading uses virtual money; accounts, content and liability.'],
  contact: ['Contact us: report a data error, suggest a feature, use the site in class | Best Friend Stock', 'Found a data error or a broken page, have an idea, or want to use the site with your class? Leave us a message here.'],
  privacy: ['Privacy policy | Best Friend Stock', 'What the Best Friend Stock website and iOS app collect, why, how it is protected and how to have it deleted. We never sell personal information or use it for advertising.'],
}

const esc = (s) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;')
const swap = (html, re, value) => (re.test(html) ? html.replace(re, value) : html)

const HOME_ZH = [base.match(/<title>([\s\S]*?)<\/title>/)[1], base.match(/<meta name="description" content="([^"]*)"/)[1]]

// The text for readers and crawlers without scripts: index.html's <noscript> block (Chinese: the site and its pages)
// under the page's own heading and description. An English page gets the same in English, with links to the English
// versions. (Each page used to show the same Chinese block with the heading "Best Friend Stock", English pages too.)
const NOSCRIPT = /<noscript>[\s\S]*?<\/noscript>/
if (!NOSCRIPT.test(base) || !/<h1>Best Friend Stock<\/h1>/.test(base.match(NOSCRIPT)[0])) throw new Error('index.html: the <noscript> block is not as expected')
const NOSCRIPT_EN_LINKS = [
  ['/', 'Stock analysis', ': charts and indicators for US, China A-share, Hong Kong and Japan stocks'],
  ['/screener', 'Stock screener'], ['/heatmap', 'Market heatmap'], ['/news', 'News'], ['/macro', 'Economic calendar'],
  ['/paper', 'Paper trading'], ['/time-machine', 'History time machine'], ['/kline-training', 'K-line training'],
  ['/governor', 'Be the Fed Chair'], ['/study', 'Economics study center'], ['/cases', 'Economics case library'],
  ['/diagrams', 'Economics diagram lab'], ['/class', 'Classes for teachers'], ['/universities', 'Business school guide'],
  ['/career', 'Finance career guide'], ['/ai-teacher', 'AI economics teacher'], ['/privacy', 'Privacy policy'],
]
const heading = (title) => title.replace(/\s*\|\s*Best ?Friend ?Stock\s*$/i, '')
function noscript(html, lang, title, desc) {
  const own = title ? `<h1>${esc(heading(title))}</h1>\n        <p>${esc(desc)}</p>` : ''
  if (lang !== 'en') {
    return own ? html.replace(NOSCRIPT, (block) => block.replace('<h1>Best Friend Stock</h1>', () => own)) : html
  }
  const items = NOSCRIPT_EN_LINKS.map(([href, name, more = '']) => `<li><a href="${href}?lang=en">${name}</a>${more}</li>`)
  const block = `<noscript>
      <div style="font-family:sans-serif;max-width:860px;margin:0 auto;padding:24px;">
        ${own || '<h1>Best Friend Stock</h1>'}
        <p>Best Friend Stock is a free stock and economics learning site for students. This page needs JavaScript to work; these are the site's pages.</p>
        <ul>
          ${items.join('\n          ')}
        </ul>
        <p>For learning only, not investment advice.</p>
      </div>
    </noscript>`
  return html.replace(NOSCRIPT, () => block)
}

// One page in one language: its own title, description, Open Graph, canonical, html lang and hreflang links.
// data-static tells the inline head script in index.html to leave these tags alone.
function page(route, lang, title, desc) {
  const path = route ? `/${route}` : '/'
  const zhUrl = `https://bestfriendstock.com${path}`
  const enUrl = `${zhUrl}?lang=en`
  const url = lang === 'en' ? enUrl : zhUrl
  let html = base
  html = swap(html, /<html lang="[^"]*"/, `<html lang="${lang === 'en' ? 'en' : 'zh-CN'}" data-static="1"`)
  html = swap(html, /<title>[\s\S]*?<\/title>/, `<title>${esc(title)}</title>`)
  html = swap(html, /<meta name="description" content="[^"]*"/, `<meta name="description" content="${esc(desc)}"`)
  html = swap(html, /<meta property="og:title" content="[^"]*"/, `<meta property="og:title" content="${esc(title)}"`)
  html = swap(html, /<meta property="og:description" content="[^"]*"/, `<meta property="og:description" content="${esc(desc)}"`)
  html = swap(html, /<meta property="og:url" content="[^"]*"/, `<meta property="og:url" content="${url}"`)
  html = swap(html, /<meta property="og:locale" content="[^"]*"/, `<meta property="og:locale" content="${lang === 'en' ? 'en_US' : 'zh_CN'}"`)
  html = swap(html, /<meta name="twitter:title" content="[^"]*"/, `<meta name="twitter:title" content="${esc(title)}"`)
  html = swap(html, /<meta name="twitter:description" content="[^"]*"/, `<meta name="twitter:description" content="${esc(desc)}"`)
  html = swap(html, /<link rel="canonical" href="[^"]*"\s*\/?>/, `<link rel="canonical" href="${url}" />
    <link rel="alternate" hreflang="zh" href="${zhUrl}" />
    <link rel="alternate" hreflang="en" href="${enUrl}" />
    <link rel="alternate" hreflang="x-default" href="${enUrl}" />`)
  return noscript(html, lang, route ? title : '', desc)
}

let written = 0
for (const [route, [title, desc]] of Object.entries(PAGES)) {
  writeFileSync(join(dist, `${route}.html`), page(route, 'zh', title, desc))
  const [t, d] = EN[route]
  writeFileSync(join(dist, `${route}.en.html`), page(route, 'en', t, d))
  written += 2
}
// the home page: index.html stays the plain app shell (it answers every other path too)
writeFileSync(join(dist, '_home.html'), page('', 'zh', ...HOME_ZH))
writeFileSync(join(dist, '_home.en.html'), page('', 'en', ...EN['']))
written += 2
console.log(`route pages: ${written} written (Chinese and English)`)

// Which addresses exist. nginx answers the app shell for /<segment>/... only when dist/_routes/<segment>/index.html is
// there (deploy/nginx/ashare, `location /`), and a real 404 with dist/_404.html for everything else. The list comes
// from src/routes.js, so a new page needs no change on the web server. _ok is written last: until it exists nginx
// keeps answering every address with the app (a build that stopped half-way must not turn the whole site into 404s).
//
// Each copy has the head of the addresses it answers, never the home page's (a canonical pointing at the home page told
// search engines that every China, Hong Kong and Japan stock page was a copy of it):
//   - a segment that is one page (/heatmap, /about, ...) answers only /heatmap/ and mistyped deeper addresses: it gets
//     that page's Chinese head, canonical /heatmap (no trailing slash) included;
//   - a segment of many pages (a stock, a course, a class invite, a case) gets a head of its own without a canonical
//     and og:url: the app writes the address's own (src/utils/pageHead.js, with ?lang=en and the hreflang links). Its
//     description is Chinese, with the English one in data-en for an address opened with ?lang=en;
//   - pages search engines must leave out (alerts, the admin pages, class invites) are marked noindex here already,
//     because a crawler that runs no script reads only this.
const MANY = {
  stock: [['A股、港股、日股个股行情 · K线 · AI分析 | BestFriendStock',
    '查看 A 股、港股和日股个股的最新行情、K 线图、技术指标和 AI 分析。专为学生设计，仅供学习，不构成投资建议。'],
  ['Stock quotes, charts and AI analysis: China, Hong Kong and Japan | Best Friend Stock',
    'Latest quotes, candlestick charts, technical indicators and AI analysis for China A-share, Hong Kong and Japan stocks. Built for students. For learning only, not investment advice.']],
  study: [PAGES.study, EN.study],
  class: [PAGES.class, EN.class],
  cases: [PAGES.cases, EN.cases],
  alerts: [['价格和财报提醒 | BestFriendStock', '给关注的股票设置价格、涨跌幅、均线和财报提醒。'],
    ['Price and earnings alerts | Best Friend Stock', 'Set price, daily move, moving-average and earnings alerts for the stocks you follow.']],
  admin: [['Admin | BestFriendStock', ''], ['Admin | Best Friend Stock', '']],
}
const NOINDEX = new Set(['alerts', 'admin', 'class'])

// Title and description tags (the page's own, Open Graph, Twitter) without the address ones: for the shells and the
// 404 page, which have no address of their own. `descEn`: the English description, for an address with ?lang=en.
function ownTexts(html, title, desc, descEn) {
  html = swap(html, /<title>[\s\S]*?<\/title>/, () => `<title>${esc(title)}</title>`)
  for (const [re, tagStart] of [[/<meta property="og:title" content="[^"]*"/, '<meta property="og:title"'], [/<meta name="twitter:title" content="[^"]*"/, '<meta name="twitter:title"']]) {
    html = swap(html, re, () => `${tagStart} content="${esc(title)}"`)
  }
  if (desc) {
    const en = descEn ? ` data-en="${esc(descEn)}"` : ''
    html = swap(html, /<meta name="description" content="[^"]*"/, () => `<meta name="description" content="${esc(desc)}"${en}`)
    html = swap(html, /<meta property="og:description" content="[^"]*"/, () => `<meta property="og:description" content="${esc(desc)}"`)
    html = swap(html, /<meta name="twitter:description" content="[^"]*"/, () => `<meta name="twitter:description" content="${esc(desc)}"`)
  } else {
    html = html.replace(/[ \t]*<meta (?:name="description"|property="og:description"|name="twitter:description") content="[^"]*"\s*\/?>\n?/g, '')
  }
  return html.replace(/[ \t]*<link rel="canonical" href="[^"]*"\s*\/?>\n?/, '').replace(/[ \t]*<meta property="og:url" content="[^"]*"\s*\/?>\n?/, '')
}
const checkNoHomeTags = (html, what) => {
  if (/<link rel="canonical"|<meta property="og:url"/.test(html) || html.includes(HOME_ZH[1])) throw new Error(`${what} still has the home page's tags`)
}

function shell(seg) {
  if (!MANY[seg]) {
    if (!PAGES[seg]) throw new Error(`route segment without a head: ${seg} (add it to PAGES or MANY in tools/route_pages.mjs)`)
    // /heatmap/?lang=en gets this Chinese page too: the app shows the English description (data-en) then
    return page(seg, 'zh', ...PAGES[seg]).replace(/<meta name="description" content="[^"]*"/, (tag) => `${tag} data-en="${esc(EN[seg][1])}"`)
  }
  const [[title, desc], [, descEn]] = MANY[seg]
  let html = swap(base, /<html lang="[^"]*"/, '<html lang="zh-CN"')
  html = ownTexts(html, title, desc, descEn)
  if (NOINDEX.has(seg)) html = html.replace(/<meta name="robots" content="[^"]*"/, '<meta name="robots" content="noindex, nofollow"')
  checkNoHomeTags(html, `the ${seg} shell`)
  return desc ? noscript(html, 'zh', title, desc) : html
}

const routes = join(dist, '_routes')
rmSync(routes, { recursive: true, force: true })
for (const seg of ROUTE_ROOTS) {
  if (!/^[A-Za-z0-9_-]+$/.test(seg)) throw new Error(`route segment nginx cannot match: ${seg}`)
  mkdirSync(join(routes, seg), { recursive: true })
  writeFileSync(join(routes, seg, 'index.html'), shell(seg))
}
// The 404 page: the same app files, marked so that Root.jsx shows "page not found" and search engines drop the address.
// It has its own title and description, not the home page's (a shared broken link looked like a link to the home page),
// and no canonical or og:url.
const NOT_FOUND = ['Page not found | Best Friend Stock', 'This address does not exist. The link may be mistyped, or the page may have moved.']
let missing = noscript(base, 'en', ...NOT_FOUND)
missing = swap(missing, /<html lang="[^"]*"/, '<html lang="en" data-static="1"')
missing = ownTexts(missing, ...NOT_FOUND)
missing = swap(missing, /<meta property="og:locale" content="[^"]*"/, '<meta property="og:locale" content="en_US"')
checkNoHomeTags(missing, 'the 404 page')
missing = missing.replace(/\s*<meta name="robots" content="[^"]*"\s*\/?>/g, '')
missing = missing.replace('<head>', '<head>\n    <meta name="robots" content="noindex" />\n    <meta name="bfs-status" content="404" />')
if (!missing.includes('name="bfs-status"')) throw new Error('could not mark the 404 page')
writeFileSync(join(dist, '_404.html'), missing)
writeFileSync(join(routes, '_ok'), `${ROUTE_ROOTS.join('\n')}\n`)
console.log(`route list: ${ROUTE_ROOTS.length} first segments, and the 404 page`)
