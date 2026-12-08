import Foundation

// MARK: - Quote of the day

/// GET /api/quotes/today: one business leader's quote a day (changes at midnight Beijing time), in English and Chinese
struct DailyQuote: Codable, Equatable {
    let id: Int?
    let quoteEn: String?
    let quoteCn: String?
    let author: String?
    let authorCn: String?
    let title: String?
    let titleCn: String?
    /// Name of the person's ink portrait on the website: /img/portraits/<portrait>.webp. Nil for people without one.
    let portrait: String?
    /// Present on the days the quotes remember someone who has died
    let memorial: Memorial?

    struct Memorial: Codable, Equatable {
        let born: Int?
        let died: Int?
    }
}

// MARK: - Market Overview

struct MarketOverview: Codable {
    let date: String
    let time: String
    let advanceCount: Int
    let declineCount: Int
    let flatCount: Int
    let totalVolume: String
    let shanghaiIndex: IndexQuote?
    let shenzhenIndex: IndexQuote?
    let chinextIndex: IndexQuote?
    let northboundFlow: String
    let sectorPerformance: [SectorPerf]
}

struct IndexQuote: Codable {
    let value: Double
    let change: Double
    let changePct: Double  // fractional: 0.0073 = 0.73%

    /// Display percentage. The API rounds the fraction to 4 decimals, so tiny moves become 0;
    /// recompute from the point change in that case.
    var pct: Double {
        if changePct == 0, change != 0, value - change > 0 { return change / (value - change) * 100 }
        return changePct * 100
    }
}

struct SectorPerf: Codable, Identifiable {
    var id: String { name }
    let name: String
    let changePct: Double  // already in percent: 1.23 = +1.23%
}

// MARK: - Hot Stock

struct HotStock: Codable, Identifiable {
    var id: String { "\(market)_\(code)" }
    let code: String
    let name: String
    let changePct: Double?   // percent: 2.34 = +2.34%
    let rank: Int
    let market: String       // "cn" | "us"

    var resolvedMarket: Market { Market(code: code, market: market) }
}

struct USSearchItem: Codable {
    let symbol: String
    let name: String
    let nameZh: String?
    let changePct: Double?

    var asResult: StockSearchResult {
        StockSearchResult(code: symbol, name: name, changePct: changePct, market: "us")
    }
}

// MARK: - Sector

struct SectorItem: Codable, Identifiable {
    var id: String { name }
    let name: String
    let changePct: Double
    let leader: String
    let leaderCode: String
}

struct SectorsResponse: Codable {
    let date: String
    let sectors: [SectorItem]
}

// MARK: - Search Result

struct StockSearchResult: Codable, Identifiable, Hashable {
    var id: String { "\(resolvedMarket.rawValue)_\(code)" }
    let code: String
    let name: String
    let changePct: Double?   // percent: 2.34 = +2.34%
    let market: String?      // "cn" | "us" | nil

    var resolvedMarket: Market { Market(code: code, market: market) }
}

/// /api/hk/search and /api/jp/search rows
struct IntlSearchItem: Codable {
    let symbol: String
    let name: String
    let nameEn: String?
    let nameZh: String?
    let changePct: Double?

    func asResult(market: Market) -> StockSearchResult {
        // Chinese readers get the Chinese name (腾讯控股, 丰田汽车), Japanese the local one, others English
        let shown: String
        switch Lang.code {
        case "zh": shown = (nameZh?.isEmpty == false ? nameZh! : name)
        case "ja": shown = market == .hk ? (nameZh?.isEmpty == false ? nameZh! : name) : name
        default: shown = (nameEn?.isEmpty == false ? nameEn! : name)
        }
        return StockSearchResult(code: symbol, name: shown, changePct: changePct, market: market.rawValue)
    }
}

// MARK: - Global sentiment & indices

struct SentimentGauge: Codable {
    let score: Double
    let labelZh: String
    let labelEn: String
}

struct GlobalIndex: Codable, Identifiable {
    var id: String { symbol }
    let symbol: String
    let name: String
    let nameZh: String
    let region: String
    let close: Double?
    let changePct: Double?   // percent: 0.66 = +0.66%

    var displayName: String { Lang.code == "zh" ? nameZh : name }
    /// East-Asian markets quote red-up / green-down like A-shares; the rest follow the US convention.
    var market: Market { ["cn", "hk", "jp", "kr"].contains(region) ? .cn : .us }
}

struct SentimentResponse: Codable {
    let usSentiment: SentimentGauge
    let cnSentiment: SentimentGauge
    let indices: [GlobalIndex]
}

// MARK: - US market overview (/us/market/overview)

struct USSession: Codable {
    let state: String          // "pre" | "regular" | "post" | "closed"
    let etTime: String
    let nextOpenUtc: String?
    let closesEarly: Bool?
}

struct USQuote: Codable, Identifiable {
    var id: String { symbol }
    let symbol: String
    let name: String
    let nameZh: String?
    let price: Double
    let change: Double?
    let pct: Double
    let amount: Double?
    let marketCap: Double?
}

struct USSectorTile: Codable, Identifiable {
    var id: String { symbol }
    let symbol: String
    let name: String
    let pct: Double
    let price: Double?
}

struct USBreadth: Codable {
    let advancing: Int
    let declining: Int
    let sample: Int
}

struct USOverview: Codable {
    let session: USSession
    let asOf: String
    let indices: [USQuote]
    let gainers: [USQuote]
    let losers: [USQuote]
    let active20: [USQuote]
    let sectors: [USSectorTile]
    let megaCaps: [USQuote]
    let breadth: USBreadth
}

// MARK: - Earnings calendar (/earnings/calendar)

struct EarningsEvent: Codable, Identifiable {
    var id: String { "\(date)_\(symbol)" }
    let date: String          // yyyy-MM-dd
    let symbol: String
    let name: String
    let epsEstimate: String?
    let timing: String?       // "BMO" | "AMC" | nil
}

struct EarningsCalendar: Codable {
    let us: [EarningsEvent]
}
