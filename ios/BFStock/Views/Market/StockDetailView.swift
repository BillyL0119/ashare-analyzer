import SwiftUI
import Charts

struct StockDetailView: View {
    let code: String
    let name: String
    let market: Market

    @StateObject private var vm: StockDetailViewModel
    @ObservedObject private var watchlist = WatchlistStore.shared
    @StateObject private var paper = PaperTradingViewModel()
    @State private var showPaperTrade = false
    @State private var paperMessage: String?
    /// The big price at the top has scrolled under the bar: the bar then carries the price in its place
    @State private var priceOffscreen = false
    #if DEBUG
    @State private var debugQuoteScreen: String?
    #endif

    init(code: String, name: String, market: Market) {
        self.code = code
        self.name = name
        self.market = market
        _vm = StateObject(wrappedValue: StockDetailViewModel(code: code, market: market))
    }

    private static let scrollSpace = "stockScroll"

    /// Sets `past` while a scroll view is scrolled further than `points` from its top (iOS 18 and later)
    private struct ScrolledPast: ViewModifier {
        let points: CGFloat
        @Binding var past: Bool

        func body(content: Content) -> some View {
            if #available(iOS 18.0, *) {
                content.onScrollGeometryChange(for: Bool.self) { geo in
                    geo.contentOffset.y + geo.contentInsets.top > points
                } action: { _, now in
                    past = now
                }
            } else {
                content
            }
        }
    }

    /// Lower edge of the big price, measured from the top of the scroll view
    private struct PriceBottomKey: PreferenceKey {
        static let defaultValue: CGFloat = 0
        static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = nextValue() }
    }

    /// Neither the quote nor the chart could be loaded (offline, server unreachable): the page says so once.
    /// Each card used to print the same message with its own retry button, one under the other.
    private var pageError: String? {
        guard vm.quote == nil, vm.candles.isEmpty, vm.chartError != nil else { return nil }
        return vm.quoteError
    }

    var body: some View {
        ScrollView {
            if let err = pageError {
                ErrorRetryView(message: err) { Task { await vm.loadAll() } }
                    .containerRelativeFrame(.vertical) { height, _ in height * 0.75 }
            } else {
                pageContent
            }
        }
        .coordinateSpace(name: Self.scrollSpace)
        .onPreferenceChange(PriceBottomKey.self) { bottom in
            // iOS 17: the price's lower edge is above the scroll view's top. (On iOS 27 this value is not
            // refreshed while the page scrolls, so later systems are told by the scroll view itself, below.)
            let hidden = bottom < 0
            if hidden != priceOffscreen { priceOffscreen = hidden }
        }
        .modifier(ScrolledPast(points: 72, past: $priceOffscreen))    // 72: the big price's lower edge in the page
        .background(DS.bg.ignoresSafeArea())
        .navigationTitle(name)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                VStack(spacing: 1) {
                    Text(name)
                        .font(.subheadline.weight(.semibold))
                        .lineLimit(1)
                    // Only once the big price is out of sight: at the top of the page the same number stood
                    // twice, a few points apart
                    if let q = vm.quote, priceOffscreen {
                        HStack(spacing: 5) {
                            Text(Formatters.price(q.price))
                            Text(Formatters.changePct(q.pctChange))
                        }
                        .font(.system(.caption2).weight(.semibold))
                        .monospacedDigit()
                        .foregroundStyle(Theme.changeColor(q.pctChange, market: market))
                        .transition(.opacity)
                    }
                }
                .animation(.easeOut(duration: 0.15), value: priceOffscreen)
            }
            ToolbarItem(placement: .topBarTrailing) {
                let watched = watchlist.isWatched(code: code, market: market)
                Button {
                    let impact = UIImpactFeedbackGenerator(style: .light)
                    impact.impactOccurred()
                    watchlist.toggle(code: code, name: name, market: market)
                } label: {
                    Image(systemName: watched ? "star.fill" : "star")
                        .foregroundStyle(watched ? DS.warn : .secondary)
                }
                .accessibilityLabel(watched ? L("移出自选") : L("加入自选"))
            }
        }
        .task { await vm.loadAll() }
        #if DEBUG
        // Screenshot job (.github/workflows/ios.yml): `-openQuote statistics|history|holders|analysts|summary`
        .task {
            if market == .us, debugQuoteScreen == nil, let screen = UserDefaults.standard.string(forKey: "openQuote") {
                debugQuoteScreen = screen
            }
        }
        .navigationDestination(item: $debugQuoteScreen) { screen in
            switch screen {
            case "statistics": QuoteStatisticsView(code: code)
            case "history": QuoteHistoryView(code: code)
            case "holders": QuoteHoldersView(code: code)
            case "analysts": QuoteAnalystsView(code: code)
            default: ScrollView { QuoteSummarySections(code: code).padding(.horizontal, 16) }.background(DS.bg.ignoresSafeArea())
            }
        }
        #endif
        .refreshable { await vm.loadAll() }
        .onChange(of: showPaperTrade) { _, open in
            if open { Task { await paper.loadAccount() } }    // cash for the order form
        }
        .sheet(isPresented: $showPaperTrade) {
            TradeSheet(market: market, view: paper.account?.view(market), initialSymbol: code) { draft in
                Task {
                    await paper.placeOrder { draft.body(deviceId: $0, market: market, gameId: nil) }
                    paperMessage = paper.tradeError ?? paper.tradeResult?.message
                }
            }
        }
        .alert(paperMessage ?? "", isPresented: Binding(get: { paperMessage != nil }, set: { if !$0 { paperMessage = nil } })) {
            Button(L("好的"), role: .cancel) {}
        }
        .safeAreaInset(edge: .bottom) {
            Text("disclaimer")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 4)
                .background(.bar)
        }
    }

    private var pageContent: some View {
        VStack(alignment: .leading, spacing: 16) {
            quoteHeader
                .padding(.horizontal, 4)

            if market == .us {
                // The website's Summary tab: status line, range chart, key statistics, performance vs the
                // S&P 500, analysts, peers, profile, and links to Statistics / Historical data / Holders / Analysts
                QuoteSummarySections(code: code)
            } else if let q = vm.quote, market != .cn || q.marketCap != nil {
                keyStats(q)
            }

            VStack(alignment: .leading, spacing: 0) {
                periodPicker
                indicatorPicker
                    .padding(.top, 8)

                chartSection
                    .padding(.top, 12)
                volumeSection
                subIndicatorSection

                indicatorLegend
                    .padding(.top, 10)
            }
            .card(padding: 12)

            if let q = vm.quote, market != .us {    // US: the key statistics above already show these
                quoteGrid(q)
            }

            if market == .us {
                FundamentalsSection(symbol: code, price: vm.quote?.price, pe: vm.quote?.peRatio)
            }

            // Hong Kong / Japan: the score, simulation, peer and news services cover US and A-shares
            if !market.isHKJP {
                MonteCarloSection(code: code, market: market)

                StockScoreSection(symbol: code)

                SimilarStocksSection(code: code, market: market)

                StockNewsSection(
                    items: vm.newsItems,
                    overall: vm.newsOverall,
                    isLoading: vm.isLoadingNews,
                    error: vm.newsError,
                    onRetry: { Task { await vm.loadNews() } }
                )
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, 24)
    }

    // MARK: - Quote Header

    private var quoteHeader: some View {
        VStack(alignment: .leading, spacing: 4) {
            if vm.isLoadingQuote && vm.quote == nil {
                ProgressView().padding(.vertical, 8)
            } else if let err = vm.quoteError, vm.quote == nil {
                ErrorRetryView(message: err) { Task { await vm.loadQuote() } }
            } else if let q = vm.quote {
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Text(Formatters.price(q.price))
                        .font(.system(size: 44, weight: .medium))
                        .monospacedDigit()
                        .contentTransition(.numericText(value: q.price))
                        .animation(.snappy(duration: 0.5), value: q.price)
                        .minimumScaleFactor(0.6)
                        .lineLimit(1)
                        .foregroundStyle(.primary)   // as on the website: the price in text colour, the change carries the colour
                        .background(GeometryReader { g in
                            Color.clear.preference(key: PriceBottomKey.self, value: g.frame(in: .named(Self.scrollSpace)).maxY)
                        })

                    VStack(alignment: .leading, spacing: 4) {
                        PctPill(pct: q.pctChange, market: market, minWidth: 0)
                            .fixedSize()
                        Text(Formatters.changeAbs(q.change))
                            .font(.system(.caption).weight(.medium))
                            .monospacedDigit()
                            .foregroundStyle(Theme.changeColor(q.pctChange, market: market))
                            .padding(.leading, 4)
                    }
                }
                if market == .jp {
                    // Measured 2026-11-26: Japanese quotes are exchange-delayed at the source (same note as the website)
                    Text(L("日股行情约延迟 20 分钟（免费数据源的交易所规定）"))
                        .font(.caption)
                        .foregroundStyle(.secondary)                 // a note, not a link
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: 8) {
                    Text(q.name)
                        .font(.subheadline.weight(.medium))
                    Text(q.code)
                        .font(.system(.caption, design: .monospaced))
                        .foregroundStyle(.secondary)
                    Text(market.label)
                        .font(.caption2.weight(.medium))
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(DS.surfaceHi, in: Capsule())
                        .foregroundStyle(.secondary)
                    Spacer(minLength: 6)
                    Button { showPaperTrade = true } label: {
                        Text(L("模拟买入"))
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 12).padding(.vertical, 6)
                            .foregroundStyle(.white)
                            .background(DS.accentFill, in: Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    // MARK: - Period Picker

    private var periodPicker: some View {
        Picker("", selection: Binding(
            get: { vm.period },
            set: { vm.changePeriod($0) }
        )) {
            ForEach(ChartPeriod.allCases) { p in
                Text(p.label).tag(p)
            }
        }
        .pickerStyle(.segmented)
        .sensoryFeedback(.selection, trigger: vm.period)
    }

    // MARK: - Indicator Picker

    private var indicatorPicker: some View {
        Picker("", selection: $vm.indicator) {
            ForEach(Indicator.allCases) { ind in
                Text(ind.label).tag(ind)
            }
        }
        .pickerStyle(.segmented)
        .sensoryFeedback(.selection, trigger: vm.indicator)
    }

    // MARK: - Chart

    private var chartSection: some View {
        Group {
            if vm.isLoadingChart && vm.candles.isEmpty {
                SkeletonBar(height: 240, radius: DS.tileRadius)
            } else if let err = vm.chartError, vm.candles.isEmpty {
                ErrorRetryView(message: err) { Task { await vm.loadCandles() } }
                    .frame(minHeight: 220)
            } else if !vm.candles.isEmpty {
                let boll = vm.indicator == .boll ? vm.bollTuple : (upper: [Double?](), middle: [Double?](), lower: [Double?]())
                KLineChart(
                    candles:    vm.candles,
                    ma5:        vm.indicator == .boll ? [] : vm.ma5,
                    ma10:       vm.indicator == .boll ? [] : vm.ma10,
                    ma20:       vm.indicator == .boll ? [] : vm.ma20,
                    market:     market,
                    priceRange: vm.chartPriceRange,
                    bollUpper:  boll.upper,
                    bollMiddle: boll.middle,
                    bollLower:  boll.lower,
                    slots:      vm.period.count
                )
                .frame(height: 240)
                .padding(.horizontal, 4)
            }
        }
    }

    private var volumeSection: some View {
        Group {
            if !vm.candles.isEmpty {
                VolumeChart(candles: vm.candles, market: market, slots: vm.period.count)
                    .frame(height: 70)
                    .padding(.horizontal, 4)
                    .padding(.top, 4)
            }
        }
    }

    // MARK: - Sub-indicator (MACD / RSI)

    @ViewBuilder
    private var subIndicatorSection: some View {
        if !vm.candles.isEmpty {
            switch vm.indicator {
            case .macd:
                let m = vm.macdTuple
                VStack(alignment: .leading, spacing: 2) {
                    macdLegendRow(m)
                        .padding(.horizontal, 8)
                        .padding(.top, 4)
                    MACDChart(
                        candles:    vm.candles,
                        macdLine:   m.macdLine,
                        signalLine: m.signalLine,
                        histogram:  m.histogram,
                        market:     market,
                        slots:      vm.period.count
                    )
                    .frame(height: 90)
                    .padding(.horizontal, 4)
                }
            case .rsi:
                VStack(alignment: .leading, spacing: 2) {
                    rsiLegendRow
                        .padding(.horizontal, 8)
                        .padding(.top, 4)
                    RSIChart(candles: vm.candles, values: vm.rsi14, slots: vm.period.count)
                        .frame(height: 90)
                        .padding(.horizontal, 4)
                }
            default:
                EmptyView()
            }
        }
    }

    // MARK: - Legends

    @ViewBuilder
    private var indicatorLegend: some View {
        switch vm.indicator {
        case .none, .macd, .rsi:
            maLegend
        case .boll:
            bollLegend
        }
    }

    private var maLegend: some View {
        legendRow([LegendItem(label: "MA5", color: DS.ma5, values: vm.ma5),
                   LegendItem(label: "MA10", color: DS.ma10, values: vm.ma10),
                   LegendItem(label: "MA20", color: DS.ma20, values: vm.ma20)])
    }

    private var bollLegend: some View {
        let b = vm.bollTuple
        return legendRow([LegendItem(label: "UP", color: DS.boll.opacity(0.9), values: b.upper),
                          LegendItem(label: "MID", color: DS.boll.opacity(0.55), values: b.middle),
                          LegendItem(label: "DN", color: DS.boll.opacity(0.9), values: b.lower)])
    }

    private struct LegendItem: Identifiable {
        let label: String
        let color: Color
        let values: [Double?]
        var id: String { label }
        var last: Double? { values.last(where: { $0 != nil }) ?? nil }
    }

    /// The legend on one line, in the widest form that fits: full, tighter, then without the colour bars (the
    /// label wears the colour instead). A four-figure price used to wrap inside the number ("1,487.7" / "4").
    private func legendRow(_ items: [LegendItem]) -> some View {
        ViewThatFits(in: .horizontal) {
            legendLine(items, spacing: 16, bar: 16)
            legendLine(items, spacing: 10, bar: 8)
            legendLine(items, spacing: 10, bar: 0)
            legendLine(items, spacing: 8, bar: 0, fixed: false)       // nothing fits: shrink the type, never wrap
        }
        .font(.caption)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func legendLine(_ items: [LegendItem], spacing: CGFloat, bar: CGFloat, fixed: Bool = true) -> some View {
        HStack(spacing: spacing) {
            ForEach(items) { item in
                HStack(spacing: 4) {
                    if bar > 0 {
                        RoundedRectangle(cornerRadius: 1).fill(item.color).frame(width: bar, height: 2)
                    }
                    Text(item.label)
                        .foregroundStyle(bar > 0 ? AnyShapeStyle(.secondary) : AnyShapeStyle(item.color))
                    if let v = item.last {
                        Text(Formatters.price(v)).foregroundStyle(item.color).monospacedDigit()
                    }
                }
                .lineLimit(1)
                .minimumScaleFactor(fixed ? 1 : 0.6)
                .fixedSize(horizontal: fixed, vertical: false)
            }
        }
    }

    private func macdLegendRow(_ m: (macdLine: [Double?], signalLine: [Double?], histogram: [Double?])) -> some View {
        HStack(spacing: 12) {
            // US convention: MACD / Signal / Histogram; A-share convention: DIF / DEA / MACD bars.
            let us = market == .us
            legendLabel(us ? "MACD" : "DIF", color: .primary, values: m.macdLine)
            legendLabel(us ? "Signal" : "DEA", color: DS.ma5, values: m.signalLine)
            legendLabel(us ? "Hist" : "MACD", color: .secondary, values: m.histogram)
        }
        .font(.caption)
    }

    private var rsiLegendRow: some View {
        HStack(spacing: 12) {
            legendLabel("RSI(14)", color: .purple, values: vm.rsi14)
            Text("超买:70").font(.caption).foregroundStyle(.secondary)
            Text("超卖:30").font(.caption).foregroundStyle(.secondary)
        }
    }

    private func legendLabel(_ label: String, color: Color, values: [Double?]) -> some View {
        HStack(spacing: 4) {
            Text(label).foregroundStyle(.secondary)
            if let v = values.last(where: { $0 != nil }), let val = v {
                Text(String(format: "%.4f", val))
                    .foregroundStyle(color)
                    .monospacedDigit()
            }
        }
    }

    // MARK: - Quote Grid

    /// Large amounts in the market's currency: $2.13T, HK$7.71B, ¥34.46T (¥34.46万亿 for readers who count in 万 and 亿)
    private func usd(_ v: Double) -> String {
        Formatters.money(v, symbol: market.currencySymbol)
    }

    private func keyStats(_ q: RealtimeQuote) -> some View {
        func ratio(_ v: Double?, _ digits: Int) -> String { (v ?? 0) > 0 ? String(format: "%.\(digits)f", v!) : "--" }
        // A-shares: turnover is already in the grid below, so P/B takes its place
        let cap = q.marketCap ?? 0
        let items: [(String, String)] = market == .cn ? [
            (L("总市值"), usd(cap)),
            (L("市盈率"), ratio(q.peTtm, 1)),
            (L("市净率"), ratio(q.pb, 2)),
        ] : [
            (L("总市值"), usd(cap)),
            (L("市盈率"), ratio(q.peRatio, 1)),
            (L("成交额"), usd(q.amount)),
        ]
        return HStack(spacing: 0) {
            ForEach(Array(items.enumerated()), id: \.offset) { i, item in
                VStack(spacing: 3) {
                    Text(item.0).font(.caption2).foregroundStyle(.secondary)
                    Text(item.1)
                        .font(.system(.subheadline).weight(.semibold)).monospacedDigit()
                        .minimumScaleFactor(0.7).lineLimit(1)
                }
                .frame(maxWidth: .infinity)
                if i < items.count - 1 {
                    Rectangle().fill(DS.stroke).frame(width: 1, height: 26)
                }
            }
        }
        .padding(.vertical, 12)
        .background(DS.surfaceHi.opacity(0.7), in: RoundedRectangle(cornerRadius: DS.tileRadius, style: .continuous))
    }

    private func quoteGrid(_ q: RealtimeQuote) -> some View {
        let last = vm.candles.last
        // The US realtime feed has no open/high/low/turnover: fall back to the latest candle.
        let open   = q.open  > 0 ? q.open  : (last?.open  ?? 0)
        let high   = q.high  > 0 ? q.high  : (last?.high  ?? 0)
        let low    = q.low   > 0 ? q.low   : (last?.low   ?? 0)
        let volume = q.volume > 0 ? q.volume : (last?.volume ?? 0)
        func px(_ v: Double) -> String { v > 0 ? Formatters.price(v) : "--" }
        let items: [(String, String)] = [
            (L("今开"), px(open)),
            (L("昨收"), px(q.prevClose)),
            (L("最高"), px(high)),
            (L("最低"), px(low)),
            (L("成交量"), volume > 0 ? (market != .cn ? Formatters.shareVolume(volume) : Formatters.volume(volume)) : "--"),
            market != .cn
                ? (L("日内振幅"), (high > 0 && low > 0 && q.prevClose > 0) ? String(format: "%.2f%%", (high - low) / q.prevClose * 100) : "--")
                : (L("成交额"), q.amount > 0 ? Formatters.cnyAmount(q.amount) : "--"),
        ]
        return VStack(alignment: .leading, spacing: 16) {
            LazyVGrid(columns: Array(repeating: .init(.flexible()), count: 3), spacing: 14) {
                ForEach(items, id: \.0) { label, value in
                    VStack(alignment: .leading, spacing: 3) {
                        Text(label)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                        Text(value)
                            .font(.system(.subheadline).weight(.semibold))
                            .monospacedDigit()
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            rangeBar(price: q.price, week52: (q.week52Low ?? 0) > 0 && (q.week52High ?? 0) > 0 ? (q.week52Low!, q.week52High!) : nil)
        }
        .card()
    }

    @ViewBuilder
    private func rangeBar(price: Double, week52: (Double, Double)?) -> some View {
        if let (lo, hi) = week52 ?? vm.candles.map(\.low).min().flatMap({ l in vm.candles.map(\.high).max().map { (l, $0) } }), hi > lo {
            let pos = min(max((price - lo) / (hi - lo), 0), 1)
            VStack(spacing: 8) {
                HStack {
                    Text(week52 != nil ? L("52周最低") : L("区间最低")).foregroundStyle(.secondary)
                    Spacer()
                    Text(week52 != nil ? L("52周最高") : L("区间最高")).foregroundStyle(.secondary)
                }
                .font(.caption2)
                GeometryReader { geo in
                    let w = geo.size.width
                    ZStack(alignment: .leading) {
                        Capsule().fill(DS.surfaceHi)
                        Capsule()
                            .fill(LinearGradient(colors: [Theme.downColor(market: market).opacity(0.7),
                                                          Theme.upColor(market: market).opacity(0.7)],
                                                 startPoint: .leading, endPoint: .trailing))
                            .frame(height: 6)
                        Circle()
                            .fill(.white)
                            .frame(width: 14, height: 14)
                            .overlay(Circle().strokeBorder(DS.stroke, lineWidth: 1))
                            .shadow(color: .black.opacity(0.25), radius: 2, y: 1)
                            .offset(x: (w - 14) * pos)
                    }
                    .frame(height: 14)
                }
                .frame(height: 14)
                HStack {
                    Text(Formatters.price(lo))
                    Spacer()
                    Text(Formatters.price(hi))
                }
                .font(.system(.caption).weight(.semibold))
                .monospacedDigit()
            }
        }
    }
}
