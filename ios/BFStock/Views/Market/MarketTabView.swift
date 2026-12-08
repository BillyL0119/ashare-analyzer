import SwiftUI

struct MarketTabView: View {
    @StateObject private var vm = MarketViewModel()
    @State private var selectedHotMarket: Market = .cn
    @AppStorage("marketTabMode") private var modeRaw = Market.us.rawValue
    @State private var searchText = ""
    @State private var showAbout = false
    @State private var selectedResult: StockSearchResult?
    #if DEBUG
    @State private var debugCalendar = false
    @State private var debugScreen: String?
    #endif
    @ObservedObject private var history = SearchHistoryStore.shared
    @StateObject private var lessons = HomeLessonStore()

    private var mode: Binding<Market> {
        Binding(get: { Market(rawValue: modeRaw) ?? .us }, set: { modeRaw = $0.rawValue })
    }

    /// Nothing could be loaded and nothing is saved from an earlier visit (a first launch without a connection):
    /// the tab says so once. Every card used to print the same message with its own retry button, under a
    /// quote placeholder that never stopped shimmering.
    private var pageError: String? {
        guard vm.sentiment == nil, let err = vm.sentimentError else { return nil }
        switch mode.wrappedValue {
        case .us: return vm.usOverview == nil && vm.usError != nil ? err : nil
        case .cn: return vm.overview == nil && vm.overviewError != nil ? err : nil
        default:  return lessons.failed.contains(mode.wrappedValue.rawValue) ? err : nil
        }
    }

    private func reload() async {
        await vm.loadAll()
        await lessons.load(mode.wrappedValue)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(spacing: 26) {
                    if let err = pageError {
                        MarketSegmentControl(selection: mode, order: [.us, .cn, .hk, .jp])
                            .frame(maxWidth: .infinity, alignment: .leading)
                        ErrorRetryView(message: err) { Task { await reload() } }
                            .padding(.top, 96)
                    } else {
                        sections
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 6)
                .padding(.bottom, 24)
            }
            .background(DS.bg.ignoresSafeArea())
            .navigationTitle("tab.market")
            .searchable(text: $searchText, prompt: Text("search.placeholder")) {
                if searchText.isEmpty && !history.items.isEmpty {
                    Section {
                        ForEach(history.items) { item in
                            Label(item.name, systemImage: "clock.arrow.circlepath")
                                .searchCompletion(item.name)
                        }
                    } header: {
                        HStack {
                            Text("最近搜索")
                            Spacer()
                            Button("清除") { history.clear() }
                                .font(.caption)
                        }
                    }
                }
            }
            .onChange(of: searchText) { _, new in vm.search(new) }
            .overlay(searchOverlay)
            .task { await vm.loadAll() }
            .task(id: modeRaw) { await lessons.load(mode.wrappedValue) }
            .refreshable { await reload() }
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { showAbout = true } label: {
                        Image(systemName: "info.circle")
                    }
                    .accessibilityLabel(L("关于"))
                    .tint(.secondary)
                }
            }
            .sheet(isPresented: $showAbout) { AboutSheet() }
            .navigationDestination(item: $selectedResult) { r in
                StockDetailView(code: r.code, name: r.name, market: r.resolvedMarket)
            }
            #if DEBUG
            .task {
                // Screenshot job (.github/workflows/ios.yml): `-openStock AAPL` opens that stock's page at launch,
                // `-openCalendar 1` the events calendar, `-openScreen career|universities|diagrams|governor|
                // timemachine|screener` one of the pages that otherwise sit at the bottom of a long tab
                if selectedResult == nil, let code = UserDefaults.standard.string(forKey: "openStock") {
                    selectedResult = StockSearchResult(code: code, name: code, changePct: nil, market: nil)
                } else if UserDefaults.standard.bool(forKey: "openCalendar") {
                    debugCalendar = true
                } else if debugScreen == nil, let name = UserDefaults.standard.string(forKey: "openScreen") {
                    debugScreen = name
                }
            }
            .navigationDestination(isPresented: $debugCalendar) { EventsCalendarView() }
            .navigationDestination(item: $debugScreen) { name in
                switch name {
                case "career": CareerGuideView()
                case "universities": UniversitiesView()
                case "diagrams": DiagramLabView()
                case "governor": GovernorView()
                case "timemachine": TimeMachineView()
                case "screener": ScreenerView()
                default: Text(name)
                }
            }
            #endif
            .safeAreaInset(edge: .bottom) {
                Text("disclaimer")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 4)
                    .background(.bar)
            }
        }
    }

    @ViewBuilder
    private var sections: some View {
        QuoteOfDayCard()
        // Full row width (an HStack with a Spacer kept 8 points back, and "Japan Stocks" broke into two lines
        // on a 375-point screen)
        MarketSegmentControl(selection: mode, order: [.us, .cn, .hk, .jp])
            .frame(maxWidth: .infinity, alignment: .leading)
        HomeLessonCard(store: lessons, market: mode.wrappedValue)
        if mode.wrappedValue == .hk || mode.wrappedValue == .jp {
            IntlHotSection(store: lessons, market: mode.wrappedValue)
            WatchlistSection()
            GlobalMarketSection(
                sentiment: vm.sentiment,
                isLoading: vm.isLoadingSentiment,
                error: vm.sentimentError,
                onRetry: { Task { await vm.loadSentiment() } }
            )
        } else if mode.wrappedValue == .us {
            USMarketSection(
                overview: vm.usOverview,
                earnings: vm.earnings,
                afterOverview: AnyView(VStack(spacing: 26) { ScreenerEntryCard(); WatchlistSection(); MarketHeatmapSection(market: .us); MacroEventsSection() }),
                isLoading: vm.isLoadingUS,
                error: vm.usError,
                onRetry: { Task { await vm.loadUSOverview() } }
            )
            GlobalMarketSection(
                sentiment: vm.sentiment,
                isLoading: vm.isLoadingSentiment,
                error: vm.sentimentError,
                onRetry: { Task { await vm.loadSentiment() } }
            )
        } else {
            overviewSection
            WatchlistSection()
            MarketHeatmapSection(market: .cn)
            GlobalMarketSection(
                sentiment: vm.sentiment,
                isLoading: vm.isLoadingSentiment,
                error: vm.sentimentError,
                onRetry: { Task { await vm.loadSentiment() } }
            )
            SectorListSection(
                sectors: vm.sectors,
                isLoading: vm.isLoadingSectors,
                error: vm.sectorsError,
                onRetry: { Task { await vm.loadSectors() } }
            )
            hotSection
        }
    }

    // MARK: Overview

    @ViewBuilder
    private var overviewSection: some View {
        if vm.isLoadingOverview && vm.overview == nil {
            VStack(alignment: .leading, spacing: 16) {
                SkeletonBar(width: 90, height: 14)
                HStack(spacing: 10) {
                    ForEach(0..<3, id: \.self) { _ in
                        SkeletonBar(height: 78, radius: DS.tileRadius)
                    }
                }
                SkeletonBar(height: 8, radius: 4)
            }
            .card()
        } else if let err = vm.overviewError, vm.overview == nil {
            ErrorRetryView(message: err) { Task { await vm.loadOverview() } }
                .card()
        } else if let ov = vm.overview {
            MarketOverviewCard(overview: ov)
        }
    }

    // MARK: Hot stocks

    private var hotStocks: [HotStock] {
        selectedHotMarket == .cn ? vm.cnHotStocks : vm.usHotStocks
    }

    private var hotSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            SectionHeader(L("热门股票")) { marketSegment }
            Group {
                if vm.isLoadingHot && hotStocks.isEmpty {
                    SkeletonRows(rows: 5)
                } else if let err = vm.hotError, hotStocks.isEmpty {
                    ErrorRetryView(message: err) { Task { await vm.loadHotStocks() } }
                } else if hotStocks.isEmpty {
                    VStack(spacing: 8) {
                        Image(systemName: "flame")
                            .font(.title2)
                            .foregroundStyle(.tertiary)
                        Text("暂无热门股数据，稍后下拉刷新")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 28)
                } else {
                    let rows = Array(hotStocks.prefix(20).enumerated())
                    VStack(spacing: 0) {
                        ForEach(rows, id: \.element.id) { idx, stock in
                            NavigationLink(destination: StockDetailView(
                                code: stock.code, name: stock.name, market: stock.resolvedMarket
                            )) {
                                HStack(spacing: 12) {
                                    Text("\(idx + 1)")
                                        .font(.system(.footnote).weight(.semibold))
                                        .monospacedDigit()
                                        .foregroundStyle(idx < 3 ? DS.accent : Color.secondary.opacity(0.6))
                                        .frame(width: 20)
                                    StockRow(
                                        code: stock.code, name: stock.name,
                                        changePct: stock.changePct, market: stock.resolvedMarket
                                    )
                                }
                                .padding(.horizontal, 16)
                                .padding(.vertical, 10)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            if idx < rows.count - 1 { RowDivider() }
                        }
                    }
                }
            }
            .card(padding: 0)
        }
    }

    private var marketSegment: some View {
        MarketSegmentControl(selection: $selectedHotMarket)
    }

    // MARK: Search

    @ViewBuilder
    private var searchOverlay: some View {
        if !searchText.isEmpty {
            ScrollView {
                VStack(spacing: 0) {
                    if vm.isSearching {
                        ProgressView(L("loading"))
                            .frame(maxWidth: .infinity, minHeight: 80)
                    } else if let err = vm.searchError {
                        Text(err).foregroundStyle(.secondary).font(.subheadline).padding()
                    } else if vm.searchResults.isEmpty {
                        Text("暂无结果").foregroundStyle(.secondary).font(.subheadline)
                            .frame(maxWidth: .infinity, minHeight: 80)
                    } else {
                        let rows = Array(vm.searchResults.enumerated())
                        ForEach(rows, id: \.element.id) { idx, result in
                            Button {
                                history.record(code: result.code, name: result.name, market: result.resolvedMarket)
                                selectedResult = result
                            } label: {
                                HStack(spacing: 8) {
                                    StockRow(
                                        code: result.code, name: result.name,
                                        changePct: result.changePct, market: result.resolvedMarket
                                    )
                                    Text(result.resolvedMarket.label)
                                        .font(.caption2.weight(.medium))
                                        .padding(.horizontal, 7)
                                        .padding(.vertical, 3)
                                        .background(DS.surfaceHi, in: Capsule())
                                        .foregroundStyle(.secondary)
                                }
                                .padding(.horizontal, 16)
                                .padding(.vertical, 10)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            if idx < rows.count - 1 { RowDivider() }
                        }
                    }
                }
                .card(padding: 0)
                .padding(16)
            }
            .background(DS.bg)
        }
    }
}

// MARK: - Quote of the day

/// The day's quote from a business leader, first thing on the market tab, as on the website.
/// English is set in New York italic; Chinese in a brush script (see `BrushFont`), upright.
/// The quote marks carry the accent; everything around the quote stays in the interface font.
struct QuoteOfDayCard: View {
    @State private var quote: DailyQuote? = APIClient.shared.cached("/quotes/today")
    @State private var failed = false
    @ObservedObject private var brush = BrushFont.shared

    var body: some View {
        Group {
            if let q = quote, let text = quoteText(q) {
                card(q, text: text)
            } else if !failed {
                // Keeps the tab from jumping when the quote arrives on a first launch. Gone once the request has
                // failed: a placeholder that shimmers for ever promises something that is not coming
                VStack(alignment: .leading, spacing: 12) {
                    SkeletonBar(width: 110, height: 11)
                    SkeletonBar(height: 16)
                    SkeletonBar(width: 220, height: 16)
                }
                .card()
                .accessibilityHidden(true)
            }
        }
        .task {
            do {
                let fresh: DailyQuote = try await APIClient.shared.get("/quotes/today", persist: true)
                quote = fresh
            } catch {
                if quote == nil, !Task.isCancelled { failed = true }
            }
        }
    }

    private var isZh: Bool { Lang.code == "zh" }

    /// Chinese readers get the Chinese text; everyone else the English one (the only two the quotes come in)
    private func quoteText(_ q: DailyQuote) -> String? {
        let t = isZh ? (q.quoteCn ?? q.quoteEn) : (q.quoteEn ?? q.quoteCn)
        guard let t, !t.trimmingCharacters(in: .whitespaces).isEmpty else { return nil }
        return t
    }

    private func card(_ q: DailyQuote, text: String) -> some View {
        let chinese = text == q.quoteCn
        let author = isZh ? (q.authorCn ?? q.author) : (q.author ?? q.authorCn)
        let role = isZh ? (q.titleCn ?? q.title) : (q.title ?? q.titleCn)
        return VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .firstTextBaseline) {
                Text(L("今日语录")).font(.footnote.weight(.medium)).foregroundStyle(DS.accent)
                Spacer()
                Text(Date.now.formatted(.dateTime.month(.wide).day().locale(Lang.locale)))
                    .font(.footnote).foregroundStyle(.secondary)
            }
            // Chinese fonts set curly quotes full-width, which leaves a gap inside the quote; the marks
            // come from the serif instead so they sit against the text, as on the website
            Text(marked(text, markFont: chinese ? .system(size: 22, weight: .regular, design: .serif) : nil))
                .font(quoteFont(chinese: chinese, long: text.count > (chinese ? 60 : 140)))
                .lineSpacing(chinese ? 6 : 3)
                .foregroundStyle(.primary)
                .fixedSize(horizontal: false, vertical: true)
                .environment(\.locale, Locale(identifier: chinese ? "zh-Hans" : "en"))
            if let author {
                HStack(spacing: 12) {
                    if let slug = q.portrait { PortraitMedal(slug: slug) }
                    VStack(alignment: .leading, spacing: 1) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text(author).font(.subheadline.weight(.medium))
                            if let m = q.memorial, let born = m.born, let died = m.died {
                                Text(verbatim: "\(born)–\(died)").font(.caption).monospacedDigit().foregroundStyle(.secondary)
                            }
                        }
                        if let role { Text(role).font(.caption).foregroundStyle(.secondary) }
                    }
                }
            }
        }
        .card(padding: 18)
        .accessibilityElement(children: .combine)
        .onAppear { if chinese { brush.request() } }
    }

    private func quoteFont(chinese: Bool, long: Bool) -> Font {
        if chinese {
            // A brush hand sits small in its em box, so it is set a step larger than the serif
            let size: CGFloat = long ? 20 : 22
            if let name = brush.name { return .custom(name, size: size, relativeTo: .title3) }
            return .system(size: size - 2, weight: .regular, design: .serif)
        }
        return .system(size: long ? 17 : 19, weight: .regular, design: .serif).italic()
    }

    /// The quote between accent-coloured curly quotes
    private func marked(_ text: String, markFont: Font?) -> AttributedString {
        var open = AttributedString("\u{201C}"); open.foregroundColor = DS.accent
        var close = AttributedString("\u{201D}"); close.foregroundColor = DS.accent
        if let markFont { open.font = markFont; close.font = markFont }
        return open + AttributedString(text) + close
    }

}

/// The quoted person's ink portrait in a round medal: a white disc with a thin gold rim, as on the website.
/// The disc stays white in the dark theme (the drawing is ink on white). When there is no portrait, or the
/// picture cannot be loaded, nothing stands in for it: the name is enough, and initials in a circle say nothing.
private struct PortraitMedal: View {
    let slug: String
    private let size: CGFloat = 44
    private static let gold = Color(r: 0xC9, g: 0xA2, b: 0x4D)

    var body: some View {
        AsyncImage(url: URL(string: "https://bestfriendstock.com/img/portraits/\(slug).webp")) { phase in
            switch phase {
            case .success(let image):
                image.resizable().scaledToFill()
                    .frame(width: size, height: size)
                    .background(Color.white)
                    .clipShape(Circle())
                    .overlay(Circle().strokeBorder(Self.gold, lineWidth: 1))
            case .failure:
                EmptyView()
            default:
                Circle().fill(DS.surfaceHi).frame(width: size, height: size)     // holds the place while it loads
            }
        }
        .accessibilityHidden(true)
    }
}

