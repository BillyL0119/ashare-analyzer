// 隐私政策 (/privacy), covering the website and the iOS app. Rewritten 2026-12-01 to match what the site really
// collects (the earlier text was written for the app alone and said no e-mail addresses were collected).

export const PRIVACY = {
  zh: {
    title: '隐私政策',
    lead: '这份政策说明 Best Friend Stock 网站（bestfriendstock.com）和 iOS App 收集哪些信息、为什么收集、怎么保护。我们尽量少收集，不出售任何个人信息，也不用于广告。',
    sections: [
      { h: '1. 我们收集的信息', body: [{ list: [
        '账号：如果你用邮箱注册登录，邮箱地址和登录凭证由我们的登录服务商 Supabase 处理和保存。我们的服务器只保存账号的随机编号，用来关联你的模拟账户、班级和其他设置。',
        '设备编号：第一次使用时，会在浏览器（或 iPhone 的钥匙串）里生成一个随机编号，用于没有登录时的模拟炒股账户和访问统计。它不包含你的姓名或任何身份信息。',
        '你主动提供的内容：模拟交易记录、昵称、评论、班级名称和作业，以及你在"联系我们"里写的留言和选择留下的邮箱。',
        '使用统计：访问次数、用了哪些功能、搜索过哪些股票代码，按随机设备编号统计，不和你的身份关联。',
        '服务器日志：为了网站安全和排查故障，服务器会记录访问的 IP 地址、时间和请求的页面，日志会定期轮换删除。',
        '自选股和提醒：登录后，你的自选股、价格提醒、财报提醒设置和收到的通知保存在我们的服务器上，按账号的随机编号存放，所以换一台设备也能看到。通知最多保留最近 60 条。',
        '浏览器通知：如果你开启了浏览器通知，浏览器会给我们一个推送地址（由浏览器厂商的推送服务提供），我们只用它给你发提醒。关闭通知或退出登录后，这个地址会失效并从服务器上删除。',
        '浏览器本地存储：语言、主题等偏好，以及没登录时的自选股，保存在你自己的浏览器里。我们不用广告 Cookie，也不做跨网站追踪。',
      ] }] },
      { h: '2. 我们怎么使用这些信息', body: [
        '用来提供网站功能、防止滥用和攻击、改进网站，以及回复你的留言。我们不出售、不出租个人信息，也不用于广告。',
      ] },
      { h: '3. 第三方服务', body: [{ list: [
        'Supabase：处理账号注册和登录。',
        '浏览器推送服务：开启浏览器通知后，提醒经由你的浏览器厂商的推送服务送达（Chrome 和 Edge 是 Google 或微软，Firefox 是 Mozilla，Safari 是 Apple）。通知内容经过加密，只有你的浏览器能读。',
        'DeepSeek：AI 老师的对话、以及部分功能使用的新闻标题和行情数据，会发给 DeepSeek 生成回答。AI 老师的对话不会保存在我们的服务器上。请不要在对话里输入个人隐私信息。',
        'Google Fonts：网页的部分字体从 Google 的服务器加载，你的浏览器会因此向 Google 发送 IP 地址等信息。',
        '行情和新闻数据：由我们的服务器向腾讯财经、纳斯达克等数据源请求，请求里不包含你的个人信息。',
        '服务器：网站运行在腾讯云的服务器上。你的信息可能在你所在国家或地区以外存储和处理。',
      ] }] },
      { h: '4. 保存和删除', body: [
        '模拟账户可以在模拟炒股页面重置，服务器上相关的交易数据会被清除。提醒可以在[提醒页面](/alerts)删除，自选股删掉后服务器上也随之删除。想删除账号或与你有关的其他数据，请通过[联系我们](/contact)告诉我们，我们会删除服务器上相关的数据。留言在问题处理完后会定期清理。',
      ] },
      { h: '5. 未成年人', body: [
        '本网站面向中学生。13 岁以下的用户，请在家长或老师的同意和指导下使用，不要注册账号，也不要在评论或昵称里填写个人信息。如果家长认为孩子向我们提供了个人信息，请联系我们删除。',
      ] },
      { h: '6. 安全', body: [
        '网站全程使用 HTTPS 加密；敏感数据只保存在服务器上，并限制访问。但没有任何系统是绝对安全的。',
      ] },
      { h: '7. 你的权利', body: [
        '你可以要求查看、更正或删除与你有关的个人信息，请通过[联系我们](/contact)提出。',
      ] },
      { h: '8. 政策的修改', body: ['我们可能更新这份政策，页面顶部会显示更新日期。'] },
      { h: '9. 联系我们', body: ['对隐私有任何问题，请通过[联系我们](/contact)留言。'] },
    ],
  },
  en: {
    title: 'Privacy policy',
    lead: 'This policy explains what the Best Friend Stock website (bestfriendstock.com) and iOS app collect, why, and how it is protected. We collect as little as we can, never sell personal information and do not use it for advertising.',
    sections: [
      { h: '1. What we collect', body: [{ list: [
        'Account: if you sign up with an e-mail address, the address and your sign-in credentials are handled and stored by our sign-in provider, Supabase. Our server keeps only the account’s random ID, to link your paper-trading account, classes and other settings.',
        'Device ID: on first use a random ID is created in your browser (or your iPhone’s Keychain). It is used for paper trading without an account and for visit statistics, and contains no name or other identity information.',
        'What you give us: paper trades, nicknames, comments, class names and assignments, and the messages you send through the contact form with any e-mail address you choose to leave.',
        'Usage statistics: visits, features used and ticker symbols searched, counted by random device ID and not linked to your identity.',
        'Server logs: for security and troubleshooting, the server records IP addresses, times and the pages requested; logs are rotated and deleted regularly.',
        'Watchlist and alerts: when you are signed in, your watchlist, price alerts, earnings-reminder setting and the notifications you received are kept on our server under your account’s random ID, so they appear on every device. We keep the latest 60 notifications.',
        'Browser notifications: if you turn them on, your browser gives us a push address (from your browser maker’s push service), which we use only to send your alerts. When you turn notifications off or sign out, the address stops working and is deleted from our server.',
        'Browser storage: preferences such as language and theme, and your watchlist while signed out, are kept in your own browser. We use no advertising cookies and no cross-site tracking.',
      ] }] },
      { h: '2. How we use it', body: [
        'To provide the site’s features, prevent abuse and attacks, improve the site and answer your messages. We do not sell or rent personal information and do not use it for advertising.',
      ] },
      { h: '3. Third-party services', body: [{ list: [
        'Supabase: account sign-up and sign-in.',
        'Browser push services: with notifications on, alerts travel through your browser maker’s push service (Google or Microsoft for Chrome and Edge, Mozilla for Firefox, Apple for Safari). They are encrypted so that only your browser can read them.',
        'DeepSeek: AI teacher conversations, and the headlines and market data some features use, are sent to DeepSeek to generate answers. AI teacher conversations are not stored on our server. Please do not type personal information into the chat.',
        'Google Fonts: some fonts load from Google’s servers, so your browser sends Google your IP address and similar information.',
        'Market and news data: our server requests it from Tencent Finance, Nasdaq and other sources; these requests contain no personal information about you.',
        'Hosting: the site runs on Tencent Cloud servers. Your information may be stored and processed outside your country or region.',
      ] }] },
      { h: '4. Keeping and deleting data', body: [
        'You can reset your paper-trading account on the paper-trading page, which clears its trading data on the server. Alerts can be removed on the [alerts page](/alerts), and a stock removed from your watchlist is removed from the server too. To delete your account or other data about you, [write to us](/contact) and we will delete it from our server. Contact messages are cleared regularly once handled.',
      ] },
      { h: '5. Children', body: [
        'The site is meant for secondary-school students. Users under 13 should use it with a parent’s or teacher’s consent and guidance, should not create an account and should not put personal information in comments or nicknames. If a parent believes their child has given us personal information, please contact us and we will delete it.',
      ] },
      { h: '6. Security', body: [
        'The whole site uses HTTPS; sensitive data is kept only on the server with restricted access. No system is perfectly secure.',
      ] },
      { h: '7. Your rights', body: ['You can ask to see, correct or delete personal information about you through the [contact form](/contact).'] },
      { h: '8. Changes', body: ['We may update this policy; the date at the top shows the latest version.'] },
      { h: '9. Contact', body: ['Questions about privacy? Please [write to us](/contact).'] },
    ],
  },
}
