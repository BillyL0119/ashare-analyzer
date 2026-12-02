// "关于我们" (/about). Chinese and English; the other languages show the English text.
// Links inside a paragraph are written [text](/path).

export const ABOUT = {
  zh: {
    title: '关于 Best Friend Stock',
    lead: 'Best Friend Stock 是一个免费的投资与经济学学习网站。我们用真实的市场数据，帮中学生和初学者看懂股票、市场和经济是怎么运转的。',
    sections: [
      { h: '我们是谁', body: [
        '网站由两名高中生 Billy 和 Frank 开发和维护。我们自己在学经济学和投资时，发现很难找到一个既用真实数据、又把道理讲明白的地方，所以一边学一边做了这个网站。',
      ] },
      { h: '你可以在这里做什么', body: [{ list: [
        '看行情：美股、A 股、港股和日股的价格、图表、财务数据、分析师观点和涨跌原因。',
        '练习：用虚拟资金模拟炒股、和同学开比赛；穿越回 2008 年金融危机等历史时刻做交易；当一次美联储主席，自己定利率。',
        '学习：按 A-Level、IGCSE、IB、AP 考纲整理的经济学内容，从新闻写成的经济学案例，可以拖动的经济学图表，还有 AI 老师答疑。',
        '上课：老师可以建班级、布置作业、看到学生的学习进度。',
      ] }] },
      { h: '我们坚持的原则', body: [{ list: [
        '免费使用，不卖投资建议，也不推荐买卖任何股票。',
        '说清楚每个数字来自哪里、截至什么时候，算法写在[计算方法与数据来源](/methodology)里。',
        'AI 写的内容都会标明，并提醒它可能出错。',
        '尽量少收集个人信息，详见[隐私政策](/privacy)。',
      ] }] },
      { h: '数据从哪里来', body: [
        '我们用的是腾讯财经、纳斯达克、新浪财经、巨潮资讯、美联储等公开的免费数据源。它们可能有延迟，偶尔也会出错，所以本网站的数据不应该用来做真实交易的决定。详见[计算方法与数据来源](/methodology)和[用户协议与免责声明](/terms)。',
      ] },
      { h: '联系我们', body: [
        '发现数据错误、页面问题，或者有想法和建议，欢迎通过[联系我们](/contact)留言。老师想在课堂上使用，也可以在那里告诉我们。',
      ] },
    ],
  },
  en: {
    title: 'About Best Friend Stock',
    lead: 'Best Friend Stock is a free website for learning about investing and economics. It uses real market data to help secondary-school students and beginners understand how stocks, markets and the economy work.',
    sections: [
      { h: 'Who we are', body: [
        'The site is built and run by two high-school students, Billy and Frank. When we were learning economics and investing ourselves, we could not find one place that used real data and explained it clearly, so we built it while we learned.',
      ] },
      { h: 'What you can do here', body: [{ list: [
        'Follow markets: prices, charts, financials, analyst views and the reasons behind big moves for US, Chinese, Hong Kong and Japanese stocks.',
        'Practise: paper-trade with virtual money and run contests with classmates; go back to moments such as the 2008 financial crisis and trade day by day; be the Fed chair and set interest rates.',
        'Learn: economics organised by the A-Level, IGCSE, IB and AP syllabuses, essay examples written from the news, diagrams you can drag, and an AI teacher.',
        'Teach: teachers can create classes, set assignments and follow their students’ progress.',
      ] }] },
      { h: 'Our principles', body: [{ list: [
        'Free to use. We do not sell investment advice or recommend buying or selling any stock.',
        'Every number says where it comes from and how recent it is; the methods are in [Methods and data sources](/methodology).',
        'Anything written by AI is labelled, with a reminder that it can be wrong.',
        'We collect as little personal information as we can; see the [privacy policy](/privacy).',
      ] }] },
      { h: 'Where the data comes from', body: [
        'We use free public sources such as Tencent Finance, Nasdaq, Sina Finance, cninfo and the Federal Reserve. They can be delayed and are occasionally wrong, so data on this site should not be used to make real trading decisions. See [Methods and data sources](/methodology) and the [terms of use](/terms).',
      ] },
      { h: 'Contact us', body: [
        'Found a data error or a problem on a page, or have an idea? Please [write to us](/contact). Teachers who would like to use the site in class can tell us there too.',
      ] },
    ],
  },
}
