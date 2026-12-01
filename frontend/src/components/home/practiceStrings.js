// Words and photos for the home page's "practice and games" block (PracticeGames.jsx), five languages.
// Photos: frontend/public/img/home/ (built by backend/tools/build_home_photos.py; credits in CREDITS.md there).

export const PRACTICE_ITEMS = [
  { key: 'time_machine', path: '/time-machine', img: 'lehman-2008' },
  { key: 'governor', path: '/governor', img: 'fed-eccles' },
  { key: 'paper', path: '/paper', img: 'nyse-floor' },
  { key: 'cases', path: '/cases', img: 'newsboys-1908' },
]

const CC_BY = 'https://creativecommons.org/licenses/by/2.0/'

export const PRACTICE = {
  zh: {
    title: '练习和游戏',
    time_machine: {
      kicker: '历史穿越交易 · 2008 年 9 月', title: '回到雷曼兄弟倒闭那一周，一天一天做决定',
      text: '用当年的真实价格交易，看你能不能比当时的人做得更好。还可以选 2020 年疫情、2015 年 A 股股灾和 2022 年美联储加息。',
      alt: '2008 年 9 月 15 日夜里，记者在纽约雷曼兄弟总部外做直播',
    },
    governor: { title: '当一次美联储主席', text: '你来定利率，看通胀和失业接下来怎么变', note: '数据来自美联储的 FRB/US 数据库', alt: '华盛顿的美联储总部大楼' },
    paper: { title: '模拟炒股', text: '10 万美元虚拟资金，用真实行情练习下单', note: '也可以和同学开比赛', alt: '纽约证券交易所的交易大厅' },
    cases: { title: '经济学案例库', text: '把最近的新闻写成经济学论文的例子', note: '适合 A-Level、IGCSE、IB 和 AP', alt: '1908 年辛辛那提街头拿着号外的报童' },
    credit: ['照片：', 'Robert Scoble', '（', 'CC BY 2.0', '，已裁剪）、美联储、Carol M. Highsmith 和 Lewis Hine（美国国会图书馆，公有领域），来自 Wikimedia Commons'],
  },
  en: {
    title: 'Practice and games',
    time_machine: {
      kicker: 'Time machine · September 2008', title: 'Go back to the week Lehman Brothers fell and decide one day at a time',
      text: 'Trade on the real prices of the time and see whether you do better than people did then. The 2020 pandemic, the 2015 China crash and the 2022 rate rises are there too.',
      alt: 'Reporters outside Lehman Brothers in New York on the night of 15 September 2008',
    },
    governor: { title: 'Be the Fed chair', text: 'Set the interest rate and watch what inflation and jobs do next', note: 'Uses the Fed’s FRB/US data', alt: 'The Federal Reserve’s headquarters in Washington' },
    paper: { title: 'Paper trading', text: 'US$100,000 of virtual cash to practise orders on real prices', note: 'Run a contest with your class', alt: 'The trading floor of the New York Stock Exchange' },
    cases: { title: 'Economics case library', text: 'Recent news written up as economics essay examples', note: 'For A-Level, IGCSE, IB and AP', alt: 'Newsboys holding a baseball extra in Cincinnati, 1908' },
    credit: ['Photos: ', 'Robert Scoble', ' (', 'CC BY 2.0', ', cropped), Federal Reserve, Carol M. Highsmith and Lewis Hine (Library of Congress, public domain), via Wikimedia Commons'],
  },
  ja: {
    title: '練習とゲーム',
    time_machine: {
      kicker: 'タイムマシン取引 · 2008年9月', title: 'リーマン・ブラザーズが破綻した週に戻り、1日ずつ判断する',
      text: '当時の実際の価格で取引し、当時の人より上手くやれるか試せます。2020年のコロナ危機、2015年の中国株急落、2022年の利上げも選べます。',
      alt: '2008年9月15日の夜、ニューヨークのリーマン・ブラザーズ本社前で中継する記者',
    },
    governor: { title: 'FRB議長になってみる', text: '金利を決めて、インフレと失業がどう動くかを見る', note: 'FRBのFRB/USデータを使用', alt: 'ワシントンの連邦準備制度理事会の本部ビル' },
    paper: { title: '模擬取引', text: '10万ドルの仮想資金で、実際の株価を使って注文を練習', note: 'クラスで大会も開けます', alt: 'ニューヨーク証券取引所の立会場' },
    cases: { title: '経済学ケース集', text: '最近のニュースを経済学の小論文の例にまとめたもの', note: 'A-Level、IGCSE、IB、AP向け', alt: '1908年、シンシナティで号外を持つ新聞売りの少年たち' },
    credit: ['写真：', 'Robert Scoble', '（', 'CC BY 2.0', '、トリミング済み）、連邦準備制度、Carol M. Highsmith、Lewis Hine（米国議会図書館、パブリックドメイン）、Wikimedia Commons より'],
  },
  ko: {
    title: '연습과 게임',
    time_machine: {
      kicker: '타임머신 트레이딩 · 2008년 9월', title: '리먼 브러더스가 무너진 그 주로 돌아가 하루씩 결정하기',
      text: '당시의 실제 가격으로 거래하며 그때 사람들보다 잘할 수 있는지 확인해 보세요. 2020년 팬데믹, 2015년 중국 증시 폭락, 2022년 금리 인상도 있습니다.',
      alt: '2008년 9월 15일 밤, 뉴욕 리먼 브러더스 본사 앞에서 보도하는 기자들',
    },
    governor: { title: '연준 의장 되어 보기', text: '금리를 정하고 물가와 실업이 어떻게 변하는지 보기', note: '연준의 FRB/US 데이터 사용', alt: '워싱턴의 연방준비제도 본부 건물' },
    paper: { title: '모의 투자', text: '가상 자금 10만 달러로 실제 시세에 맞춰 주문 연습', note: '반 친구들과 대회도 열 수 있어요', alt: '뉴욕증권거래소의 거래장' },
    cases: { title: '경제학 사례집', text: '최근 뉴스를 경제학 에세이 예시로 정리', note: 'A-Level, IGCSE, IB, AP 대비', alt: '1908년 신시내티에서 호외를 든 신문팔이 소년들' },
    credit: ['사진: ', 'Robert Scoble', ' (', 'CC BY 2.0', ', 잘라냄), 연방준비제도, Carol M. Highsmith, Lewis Hine(미국 의회도서관, 퍼블릭 도메인), Wikimedia Commons 제공'],
  },
  fr: {
    title: 'S’entraîner et jouer',
    time_machine: {
      kicker: 'Machine à remonter le temps · septembre 2008', title: 'Revivez la semaine de la faillite de Lehman Brothers, un jour après l’autre',
      text: 'Échangez aux vrais prix de l’époque et voyez si vous faites mieux que les gens d’alors. La pandémie de 2020, le krach chinois de 2015 et les hausses de taux de 2022 sont aussi au programme.',
      alt: 'Des journalistes devant Lehman Brothers à New York, le soir du 15 septembre 2008',
    },
    governor: { title: 'Présider la Fed', text: 'Fixez le taux d’intérêt et observez l’inflation et l’emploi', note: 'Données FRB/US de la Fed', alt: 'Le siège de la Réserve fédérale à Washington' },
    paper: { title: 'Bourse virtuelle', text: '100 000 $ virtuels pour s’exercer aux ordres sur les vrais cours', note: 'Organisez un concours avec votre classe', alt: 'La salle des marchés de la Bourse de New York' },
    cases: { title: 'Études de cas en économie', text: 'L’actualité récente rédigée en exemples de dissertation', note: 'Pour l’A-Level, l’IGCSE, l’IB et l’AP', alt: 'Des vendeurs de journaux avec une édition spéciale, Cincinnati, 1908' },
    credit: ['Photos : ', 'Robert Scoble', ' (', 'CC BY 2.0', ', recadrée), Réserve fédérale, Carol M. Highsmith et Lewis Hine (Bibliothèque du Congrès, domaine public), via Wikimedia Commons'],
  },
}

export const CC_BY_URL = CC_BY
