// "计算方法与数据来源" (/methodology): where the numbers come from and how the site's own figures are made.
// Each section matches the code it describes (backend/routers/score.py, radar.py, market.py sentiment,
// services/monte_carlo.py, routers/backtest.py, rule_lab.py, similar.py, services/move_reasons.py, services/daily_events.py,
// services/paper_engine.py, services/paper_rules.py). Update the text when the method changes.

export const METHOD = {
  zh: {
    title: '计算方法与数据来源',
    lead: '这一页说明网站上的数字从哪里来、我们自己算的指标是怎么算的。它们都是学习工具，不能预测股价，也不是投资建议。',
    sections: [
      { h: '数据来源与延迟', body: [
        '行情和财务数据都来自免费的公开来源，可能有延迟。每个价格旁边都会显示数据截至的时间，请以那个时间为准。',
        { list: [
          '美股：报价来自腾讯财经；历史价格、财务报表、分红、拆股和分析师预期来自纳斯达克（Nasdaq）。',
          'A 股：腾讯财经、新浪财经、AkShare；公司公告来自巨潮资讯。',
          '港股和日股：腾讯财经、港交所和日本交易所的股票列表，日股历史价格来自金融时报（FT）。',
          '新闻：BBC、CNBC、卫报（Guardian）、新浪财经等公开的新闻源。我们只显示标题和链接，正文请看原网站。',
          '经济日历：纳斯达克的经济数据日历。',
          '"当一次美联储主席"：美联储 FRB/US 数据库里的真实历史季度数据。',
          '公司 logo 和照片：Wikimedia Commons 和各公司官网的网站图标，来源和授权见[图片来源](/logos/credits.html)。',
        ] },
      ] },
      { h: '股票评分（0–100 分）', body: [
        '从四个方面打分后加总：技术面 30 分（均线趋势、RSI、MACD），基本面 40 分（市盈率、市净率、净资产收益率、营收增长），情绪 15 分（成交量变化、新闻），风险 15 分（年化波动率、最大回撤）。',
        '等级：90 分以上 A+，80–89 A，70–79 B+，60–69 B，50–59 C，50 分以下 D。评分每小时更新一次，只反映这些数字现在的样子，不代表未来会涨。',
      ] },
      { h: '雷达图', body: [
        '六个维度都换算成 0–100 分：估值（市盈率越低分越高）、市净率（越低分越高）、动量（过去一年的涨幅）、稳定性（波动越小分越高）、成交量（近 30 天和全年平均相比）、和大盘的相关性（美股对比 SPY，A 股对比沪深 300）。',
      ] },
      { h: '市场情绪指数（0–100）', body: [
        '美股情绪是几个分数的平均：大盘指数的 RSI；离 52 周最高点的距离（在最高点是 100 分，每低 1% 扣 5 分）；VIX 恐慌指数（VIX 为 20 时是 50 分，每高 1 点扣 5 分）。A 股情绪是指数的 RSI 和上涨家数占比的平均。',
        '30 分以下是"极度恐慌"，30–45 "恐慌"，45–55 "中性"，55–70 "贪婪"，70 分以上"极度贪婪"。它描述的是市场现在的状态，不能预测接下来的涨跌。',
      ] },
      { h: '蒙特卡洛价格区间', body: [
        '用过去 3 年的每日收益率，建立一个会随市场忽高忽低变化的波动率模型（GJR-GARCH），再从历史上真实出现过的涨跌幅里反复抽样，模拟几千到两万条可能的价格路径，最后给出价格落在不同区间的可能性。',
        '我们用 2006–2025 年 111 只股票、两万多次历史预测检验过：标成"80% 区间"的范围，事后真实价格落在里面的比例大约是 80%。2026 年 12 月又用 7,500 次预测重新检验（每个月随机抽 30 家当时的美国大公司，包括后来衰落的），并试了两种更复杂的模型，都没有比现在的更准，所以没有换。它能说明可能的波动有多大，但不能预测涨还是跌。',
        '页面还给出"途中最深会跌多少"：每条模拟路径上，从期间内的高点到之后低点的最大跌幅。"一般情况"是中间那条路径。"坏情况"如果直接取模拟里最差的 5%，回测显示偏轻（一年期里，真实跌幅比它更深的占一成），所以改取更靠尾部的一档：3 个月取 3%，6 个月取 1.5%，一年取 1%。这三档是在 2016 年以前的数据上选定、再用之后的数据验证的。',
      ] },
      { h: '策略回测', body: [
        '用最多十年的真实价格，按固定的规则（均线交叉、RSI、MACD、布林带）模拟买卖：信号在收盘时出现，下一个交易日收盘成交。美股的规则读的是图上的收盘价（按拆股调整，不含分红），和 K 线图上画的线是同一种算法，所以买卖点能在 K 线图上对上；盈亏按把分红再投入的价格算。结果和"一直拿着不动"放在一起比，给出收益曲线、交易记录和最大回撤。A 股按 T+1 规则，手续费买入 0.03%、卖出 0.13%；美股和日股每次 0.1%，港股 0.2%。美股空仓时现金按国库券利率计息，也可以选做空（借券费按年化 1% 算）。过去的表现不代表未来。',
        '美股的回测结果下面有一张“经典策略成绩单”：9 条教科书里的规则（四组均线交叉、站上 200 日线、MACD、20 日突破、RSI、布林带），都用最常见的参数，各放到几百只美股大公司股票上跑一遍，分最近五年和全部历史两段。这些股票是标普 500 现在的成分股、已经离开指数但还在上市的公司，加上几十家在美上市的其他大公司（多数是外国公司）；破产或被收购的公司没有免费价格，所以样本偏向活下来的公司。规则和参数是先定好再看结果的，不按结果调整。',
        '成绩单上每条规则和两把尺子比。一把是“一直拿着”。另一把是“同样仓位”：不看任何信号，每只股票一直保持这条规则的平均持仓比例，其余拿现金，每天收盘后调回这个比例，调仓照付手续费。如果每天随机决定拿不拿股票，拿的机会就是这个比例，平均下来正好是“同样仓位”的结果（不算手续费），所以规则赢不过它，就说明买卖的时机没有帮上忙。表里的收益和最大回撤，取的是所有股票排在正中间的那一个；逐年的数字是所有股票的平均；打平不算赢。',
      ] },
      { h: '自己搭规则（回测页）', body: [
        '在回测页选"自己搭规则"，可以从一张固定的条件表里选买入条件和卖出条件，每一侧最多 4 个，可以要求全部满足，也可以满足一个就行。表里有：均线的位置和交叉、RSI、MACD、布林带、N 日新高和新低、N 日涨跌幅、连涨和连跌；卖出一侧还有止损、止盈、从最高点回落和持有天数。每个条件都按当天的收盘价判断，在下一个交易日收盘成交；手续费、现金利息和含分红的盈亏，都和上面的固定规则一样。止损和止盈也按收盘价判断，所以价格跳空时，实际亏损会比设定的比例多。服务器只认这张表里的条件和范围内的数字，不运行任何人写的代码。',
        '也可以用一句话描述规则，由 AI 转成表里的条件。AI 只做翻译：转出来的条件要过同一道检查；表里没有的内容（比如成交量）会明说没有转；句子里没有说、由 AI 补上的数字会标出来请你核对。AI 不评价规则，也不给买卖建议。',
        '结果下面有三样东西，帮你判断它是不是碰巧。一是把这段时间从中间切开，两半各自从空仓开始再跑一次。二是这次访问里在这只股票上已经试了几条规则。三是（美股）把同一条规则放到几百只美股大公司股票的最近五年上，样本和经典策略成绩单相同，偏向活下来的公司。在一只股票上多试几条规则，总能找到一条好看的，这不等于找到了规律。',
      ] },
      { h: '相似走势', body: [
        '用同行业公司的每日收益率和这只股票做皮尔逊相关系数，按相关程度从高到低排序。相关性高只说明过去走势像，不说明将来也会一起涨跌。',
      ] },
      { h: '为什么涨跌', body: [
        '找出一只股票过去一年里涨跌最大的几天，列出那天记录在案的事实：大盘和行业的涨跌、美国证监会（SEC）文件、美联储议息日、新闻标题、A 股的公司公告。只有在你点按钮时，AI 才会只根据这些事实写一段解释，并注明它可能出错。',
      ] },
      { h: 'AI 讲这一段（K 线图）', body: [
        '在美股 K 线图下面点"AI 讲这一段"，程序先用图上的每日价格算出这一段的事实：涨跌多少、和标普 500 指数基金相比怎样、最高价和最低价、途中最深的回落、涨跌最大的两天和当天有记录的事（美国证监会文件、美联储议息日、新闻标题）、均线的位置和交叉、分红、业绩发布日。AI 只拿到这些事实，把它们讲成一小段话。',
        '展示之前程序会检查这段话：里面的每个数字都必须是事实里的数字，百分比必须是事实里的百分比；不能出现支撑位、压力位、预测或买卖建议。第一次不通过会让 AI 重写一次，再不通过就只列出事实。事实清单始终显示在这段话下面，可以逐条对照。"当天有记录"只表示发生在同一天，不表示它就是原因。',
      ] },
      { h: '今日大事（新闻页）', body: [
        '每天美股收盘后生成一次。我们把当天的指数和行业涨跌、涨跌最大的大公司、美国公布的经济数据和最近 24 小时的新闻标题编号交给 AI（DeepSeek），由它挑出四件最重要的事，并写出标题和说明。',
        '保留之前会检查：每件事必须注明依据的是哪几条资料；文字里的每个数字都必须出现在资料里；不能有投资建议。检查不通过时，改用固定模板根据行情数据生成。配图只用免费授权的照片：讲某家公司时用这家公司在 Wikimedia 上的照片，其他用主题照片，从不用新闻社的照片。',
      ] },
      { h: 'AI 生成的内容', body: [
        'AI 老师、新闻摘要、涨跌原因、K 线图上的"AI 讲这一段"、经济学案例和今日大事由 DeepSeek 的模型生成。各功能都尽量只把事实交给 AI，并检查它的回答（例如数字必须一致、不能有承诺收益的说法）。但 AI 仍然可能出错，所有 AI 内容都会标明。',
      ] },
      { h: '模拟炒股的规则', body: [
        { list: [
          '初始虚拟资金：美股 10 万美元、A 股 100 万元人民币、港股 100 万港元、日股 1000 万日元。',
          '订单类型：市价单、限价单、止损单、止损限价单、追踪止损单；限价类订单可以当日有效，或 90 天内有效。',
          '手续费：A 股买入 0.03%、卖出 0.13%（含印花税），最低 5 元；美股卖出时收美国证监会规费；港股收 0.1% 印花税和交易所费用；日股不收。',
          'A 股实行 T+1，委托价格必须在当天的涨跌停范围内；只有美股可以做空，做空需要冻结 1.5 倍的资金，股价至少 1 美元。',
          '分红和拆股会按真实的公司行动计入账户。价格来自上面的数据源，可能有延迟。',
        ] },
      ] },
      { h: '自动规则（模拟盘）', body: [
        '在回测页搭好一条规则、看过它的回测之后，可以让它在美股模拟账户里自己交易。规则仍然只是从那张固定条件表里选出来的条件，服务器不运行任何人写的代码；它只能动模拟盘里的虚拟资金，随时可以停。',
        '每个交易日收盘前十分钟检查一次（页面上的“下次检查”按你所在时区的时间显示，北京时间通常是凌晨 4:50，美国夏令时期间是 3:50，提前收盘的日子更早），算法和回测一致：信号读前一个交易日的收盘价（图上的价格），在下一个交易日收盘前成交；买入时用这条规则的全部本金买整数股，卖出时全部卖出。成交价是检查那一刻的价格，和当天的收盘价会差一点。规则该不该持有，是把它从第一天起在已有的收盘价上重新算一遍得出的，所以某一天没有检查到（没拿到价格，或者服务器在维护），下一次会补上，并写进记录。',
        '每条规则有自己的本金：只花这笔钱，只卖自己买的股票，账户里其余的现金和手动买的股票不受影响。账户现金不够时会少买或者不买，并写进记录；它买的股票如果被手动卖掉一部分，账目对不上，规则就会停下。',
        '页面把每条规则和“一直拿着”放在一起：同样的本金，在规则第一次检查时买入整数股，之后不动。两边都计入分红，拆股时一起调整；模拟盘的现金没有利息。几个星期的结果说明不了一条规则好不好：检查不满 60 个交易日（大约一个季度）时页面会一直这样提醒；之后只要成交还不到 10 次，页面会说明买卖这么少、结果里运气的成分还很大。最多同时运行 3 条，每只股票一条，目前只支持美股；连续 60 天没有人打开模拟账户，规则会自动停下（它买的股票留在账户里）。',
      ] },
      { h: '历史穿越交易与"当一次美联储主席"', body: [
        '历史穿越交易使用当年真实的每日价格，一天一天往前推进，你只能看到"今天"以前的数据。"当一次美联储主席"使用美联储 FRB/US 数据库的真实历史数据，你改变利率后，模型估算通胀和失业相对历史会怎样变化。两者都是简化的教学模型。',
      ] },
      { h: '发现错误？', body: ['如果发现数字不对或说明不清楚，请通过[联系我们](/contact)告诉我们。'] },
    ],
  },
  en: {
    title: 'Methods and data sources',
    lead: 'Where the numbers on this site come from and how our own measures are calculated. They are learning tools: they cannot predict prices and are not investment advice.',
    sections: [
      { h: 'Data sources and delays', body: [
        'Market and financial data come from free public sources and can be delayed. Every price shows the time it is as of; go by that time.',
        { list: [
          'US stocks: quotes from Tencent Finance; price history, financial statements, dividends, splits and analyst estimates from Nasdaq.',
          'China A-shares: Tencent Finance, Sina Finance and AkShare; company announcements from cninfo.',
          'Hong Kong and Japan: Tencent Finance, the HKEX and JPX listings, and Japanese price history from the Financial Times.',
          'News: public feeds from the BBC, CNBC, the Guardian, Sina Finance and others. We show headlines and links only; read the full story on the original site.',
          'Economic calendar: Nasdaq’s economic calendar.',
          '"Be the Fed chair": real historical quarterly data from the Federal Reserve’s FRB/US database.',
          'Company logos and photos: Wikimedia Commons and companies’ own website icons; sources and licences are in [image credits](/logos/credits.html).',
        ] },
      ] },
      { h: 'Stock score (0–100)', body: [
        'Four parts are scored and added up: technicals 30 points (moving-average trend, RSI, MACD), fundamentals 40 (P/E, P/B, return on equity, revenue growth), sentiment 15 (volume trend, news) and risk 15 (annualised volatility, maximum drawdown).',
        'Grades: 90 and above A+, 80–89 A, 70–79 B+, 60–69 B, 50–59 C, below 50 D. Scores refresh hourly. They describe the numbers as they are now, not whether the stock will rise.',
      ] },
      { h: 'Radar chart', body: [
        'Six measures, each turned into 0–100: valuation (lower P/E scores higher), price-to-book (lower scores higher), momentum (one-year return), stability (lower volatility scores higher), volume (last 30 days against the year’s average) and correlation with the market (SPY for US stocks, the CSI 300 for A-shares).',
      ] },
      { h: 'Market sentiment index (0–100)', body: [
        'US sentiment averages a few scores: the index’s RSI; distance from the 52-week high (100 at the high, minus 5 for every 1% below); and the VIX (50 when the VIX is 20, minus 5 for every point above). A-share sentiment averages the index RSI and the share of stocks that rose.',
        'Below 30 is "extreme fear", 30–45 "fear", 45–55 "neutral", 55–70 "greed" and above 70 "extreme greed". It describes the market’s mood now; it does not predict the next move.',
      ] },
      { h: 'Monte Carlo price ranges', body: [
        'Three years of daily returns feed a volatility model that lets calm and stormy periods follow each other (GJR-GARCH). We then resample the stock’s own past moves to simulate thousands of possible price paths and report the chance of ending in each range.',
        'Checked on more than twenty thousand past forecasts for 111 stocks from 2006 to 2025: the range labelled "80%" held the real outcome about 80% of the time. In December 2026 it was checked again on 7,500 forecasts (30 US large companies drawn at random each month, including ones that later declined) and two more elaborate models were tried; neither was more accurate, so the model stayed. It shows how much prices may swing; it cannot say whether they will go up or down.',
        'The page also gives the "deepest drop on the way": on each simulated path, the largest fall from a high inside the period to a later low. The "middle case" is the middle path. Reading the "bad case" at the worst 5% of the simulation proved too mild in backtests (over a year the real drop went beyond it one time in ten), so it is read further out: at 3% for three months, 1.5% for six and 1% for a year. Those three levels were chosen on data before 2016 and then checked on later data.',
      ] },
      { h: 'Strategy back-tests', body: [
        'Fixed rules (moving-average cross, RSI, MACD, Bollinger bands) are traded on up to ten years of real prices: a signal appears at a close and is traded at the next day’s close. For US stocks a rule reads the quoted closes (adjusted for splits, not for dividends) with the same maths as the lines on the K-line chart, so its trades can be found on that chart; the money is counted on prices with dividends reinvested. The result is shown next to simply holding the stock, with an equity curve, the trades and the maximum drawdown. A-shares follow T+1 with fees of 0.03% to buy and 0.13% to sell; US and Japanese stocks pay 0.1% each way, Hong Kong 0.2%. For US stocks, cash earns the Treasury bill rate while out of the market, and a short side can be switched on (borrowing fee 1% a year). Past results do not predict the future.',
        'Under a US back-test there is a report card for the classic rules: nine rules from the textbooks (four moving-average crosses, the 200-day average, MACD, a 20-day breakout, RSI, Bollinger bands), each with its usual numbers, run on several hundred large US-listed stocks over the last five years and over the whole history. The stocks are today’s S&P 500 members, companies that left the index but are still listed, and a few dozen other large companies listed in the US, most of them foreign; companies that went bankrupt or were bought out have no free prices, so the sample leans towards survivors. The rules and their numbers were fixed before any result was looked at and are not adjusted to the results.',
        'On the card each rule is set against two yardsticks. One is buying and holding. The other is the same share: no signals at all, each stock kept at the rule’s average share of time invested, the rest in cash, brought back to that share after every close with the usual fee on what that trades. Deciding at random each day whether to hold the stock, with that same chance of holding it, comes to exactly this on average, before fees, so a rule that cannot beat it gained nothing from its timing. Returns and worst drops in the tables are those of the middle stock; the year-by-year figures are averages over all the stocks; a tie is not counted as a win.',
      ] },
      { h: 'Build your own rule (back-test page)', body: [
        'Under "Build your own" on the back-test page, a rule is put together from a fixed list of conditions: up to four on the buy side and four on the sell side, where either all of them or any one of them must hold. The list has the position and the crossing of moving averages, RSI, MACD, Bollinger bands, N-day highs and lows, the change over N days and runs of up or down days; the sell side also has a stop, a target, a fall from the highest close since the buy, and a number of days held. Every condition is read from a day’s close and traded at the next day’s close, with the fees, the cash interest and the dividends of the fixed rules above. Stops and targets are read at the close too, so on a gap the loss taken is larger than the percentage set. The server accepts only the conditions on this list with numbers inside their ranges; it runs no code written by a visitor.',
        'A rule can also be described in one sentence, which AI turns into conditions from the list. The AI only translates: its conditions pass the same check, anything the list does not have (trading volume, for example) is reported as left out, and numbers the sentence did not give are marked for you to check. It does not judge the rule or give advice.',
        'Three things under the result help to tell skill from chance. The window is cut in the middle and the rule is run again on each half, starting each with no position. The page counts how many rules have been tried on this stock in this visit. And for US stocks the same rule is run on several hundred large US-listed stocks over the last five years, the sample of the report card for the classic rules, which leans towards companies that survived. Try enough rules on one stock and one of them will look good; that is not the same as finding a pattern.',
      ] },
      { h: 'Similar trends', body: [
        'Companies in the same industry are ranked by the Pearson correlation of their daily returns with this stock’s. A high correlation means the prices moved alike in the past, not that they will in future.',
      ] },
      { h: 'Why it moved', body: [
        'The biggest daily moves of the past year are listed with the facts on record for each day: the market’s and the sector’s move, SEC filings, Fed decision days, headlines and, for A-shares, company announcements. Only when you press the button does AI write an explanation from those facts alone, marked as possibly wrong.',
      ] },
      { h: 'Explain this stretch (K-line chart)', body: [
        'Under the K-line chart of a US stock, "Explain this stretch" first has the program work out the facts of the stretch on screen from the chart’s daily prices: the change and how it compares with the S&P 500 fund, the highest and the lowest price, the deepest fall on the way, the two biggest days and what is on record for them (SEC filings, Fed decision days, headlines), where the averages stand and where they crossed, dividends and earnings days. The AI is given only these facts and tells them as a short paragraph.',
        'Before the paragraph is shown the program checks it: every number must be one of the facts’ numbers and every percentage one of their percentages, and it may not name support or resistance levels, predict, or advise. A text that fails is written once more; if that fails too, only the facts are shown. The facts are always listed under the paragraph, so each sentence can be checked. "On record for that day" means it happened the same day, not that it was the cause.',
      ] },
      { h: 'Today’s big events (news page)', body: [
        'Made once a day after the US close. The day’s index and sector moves, the biggest large-company moves, US economic releases and the last 24 hours of headlines are numbered and given to an AI model (DeepSeek), which picks the four most important events and writes a title and explanation for each.',
        'Before anything is kept: each event must name the facts it rests on, every number in the text must appear in those facts, and there must be no investment advice. If the checks fail, a plain version is made from the market data. Pictures are free-licence photos only: the company’s own photo on Wikimedia for a company event, otherwise a topic photo; never news-agency photos.',
      ] },
      { h: 'AI-written content', body: [
        'The AI teacher, news summaries, "why it moved", "explain this stretch" on the K-line chart, the economics case library and today’s big events are written by DeepSeek models. Each feature gives the model facts and checks the answer (for example, numbers must match and promises of returns are refused). AI can still be wrong, and all AI content is labelled.',
      ] },
      { h: 'Paper trading rules', body: [
        { list: [
          'Starting virtual cash: US$100,000 for US stocks, ¥1,000,000 for A-shares, HK$1,000,000 for Hong Kong and ¥10,000,000 for Japan.',
          'Order types: market, limit, stop, stop-limit and trailing stop; limit-type orders last for the day or up to 90 days.',
          'Fees: A-shares 0.03% to buy and 0.13% to sell (including stamp duty), at least ¥5; US sales pay the SEC fee; Hong Kong pays 0.1% stamp duty plus exchange levies; Japan has none.',
          'A-shares follow T+1 and orders must sit inside the day’s price limits. Only US stocks can be sold short; a short sets aside 1.5 times its value in cash, and the stock must trade at $1 or more.',
          'Dividends and splits are applied from the real corporate actions. Prices come from the sources above and can be delayed.',
        ] },
      ] },
      { h: 'Automatic rules (paper trading)', body: [
        'A rule built and back-tested on the back-test page can be left to trade the US paper account by itself. It is still nothing but conditions picked from the fixed list: the server runs nobody’s code. It can move paper money only, and it can be stopped at any time.',
        'The rule is checked ten minutes before each close (the page gives the next check in your own time zone), with the conventions of the back-test: a signal is read from the previous close (the price a chart shows) and traded just before the next close; a buy puts the rule’s whole budget into whole shares, a sale sells them all. The fill is the price at the moment of the check, a little off the day’s official close. Whether the rule should be holding is found by running it again from its first day over the closes so far, so a day that was not checked (no price, or the server under maintenance) is made up at the next check and written in the rule’s record.',
        'Every rule has a budget of its own: it spends that money only and sells only the shares it bought, and the rest of the account’s cash and the shares bought by hand are left alone. When the account is short of cash the rule buys fewer shares or none, and the record says so; if some of its shares are sold by hand its books no longer match the account, and the rule stops.',
        'The page sets every rule beside buying and holding: the same budget put into whole shares at the rule’s first check and left there. Both sides include dividends and are rescaled together on a split; cash in the paper account earns no interest. A few weeks of results say nothing about whether a rule is any good: the page keeps saying so until 60 trading days (about a quarter) have been checked, and after that, while the rule has made fewer than 10 trades, it says that with so few trades much of the result is still luck. Up to 3 rules run at a time, one per stock, US stocks only for now; a rule stops by itself once nobody has opened the paper account for 60 days (its shares stay in the account).',
      ] },
      { h: 'Time machine and "Be the Fed chair"', body: [
        'The time machine replays real daily prices from the period, one day at a time, showing only data up to "today". "Be the Fed chair" uses real history from the Fed’s FRB/US database: when you change the interest rate, a model estimates how inflation and unemployment would differ from history. Both are simplified teaching models.',
      ] },
      { h: 'Found a mistake?', body: ['If a number looks wrong or an explanation is unclear, please [tell us](/contact).'] },
    ],
  },
}
