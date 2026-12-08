import Foundation

enum Formatters {

    // MARK: Price

    /// Grouped like the website: 7,811.54 (decimals fixed so columns line up).
    static func price(_ value: Double, decimals: Int = 2) -> String {
        let f = priceFormatters[decimals] ?? makePriceFormatter(decimals)
        return f.string(from: NSNumber(value: value)) ?? String(format: "%.\(decimals)f", value)
    }

    private static func makePriceFormatter(_ decimals: Int) -> NumberFormatter {
        let f = NumberFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.numberStyle = .decimal
        f.usesGroupingSeparator = true
        f.groupingSeparator = ","
        f.minimumFractionDigits = decimals
        f.maximumFractionDigits = decimals
        return f
    }
    private static let priceFormatters: [Int: NumberFormatter] = Dictionary(
        uniqueKeysWithValues: (0...4).map { ($0, makePriceFormatter($0)) }
    )

    // MARK: Change percentage / absolute

    static func changePct(_ value: Double) -> String {
        let sign = value >= 0 ? "+" : ""
        return "\(sign)\(String(format: "%.2f", value))%"
    }

    static func changeAbs(_ value: Double) -> String {
        let sign = value >= 0 ? "+" : ""
        return "\(sign)\(String(format: "%.2f", value))"
    }

    // MARK: Large numbers
    // zh / ja / ko group by 万 (10_000) and 亿 (100_000_000); en / fr use K / M / B.

    private static func scaled(_ value: Double, myriadDecimals: Int, unit: String = "") -> String {
        if Lang.usesMyriad {
            if value >= 1_0000_0000 {
                return String(format: "%.\(myriadDecimals)f", value / 1_0000_0000) + L("亿") + unit
            } else if value >= 1_0000 {
                return String(format: "%.\(myriadDecimals)f", value / 1_0000) + L("万") + unit
            }
        } else {
            if value >= 1_000_000_000 {
                return String(format: "%.2f", value / 1_000_000_000) + "B" + unit
            } else if value >= 1_000_000 {
                return String(format: "%.2f", value / 1_000_000) + "M" + unit
            } else if value >= 1_000 {
                return String(format: "%.1f", value / 1_000) + "K" + unit
            }
        }
        return String(format: "%.0f", value) + unit
    }

    static func cnyAmount(_ value: Double) -> String {
        scaled(value, myriadDecimals: 2)
    }

    /// A large amount of money behind its currency symbol (market value, turnover).
    /// English and French: $2.13T, HK$7.71B, ¥34.46T. Chinese, Japanese and Korean count in 万 and 亿, so the
    /// same figures read $2.13万亿, HK$77.10亿 and ¥34.46万亿: a Chinese page that says "¥40.27T" is half
    /// translated, and "18776.23亿" leaves the reader to move the decimal point.
    static func money(_ value: Double, symbol: String) -> String {
        guard value > 0, value.isFinite else { return "--" }
        if Lang.usesMyriad {
            // three or four figures: 1.88万亿, 771.0亿, 4162亿
            func figures(_ x: Double) -> String { String(format: x >= 1000 ? "%.0f" : x >= 100 ? "%.1f" : "%.2f", x) }
            if value >= 1e12 { return symbol + figures(value / 1e12) + L("万亿") }
            if value >= 1e8 { return symbol + figures(value / 1e8) + L("亿") }
            if value >= 1e4 { return symbol + figures(value / 1e4) + L("万") }
            return symbol + String(format: "%.0f", value)
        }
        if value >= 1e12 { return symbol + String(format: "%.2fT", value / 1e12) }
        if value >= 1e9 { return symbol + String(format: "%.2fB", value / 1e9) }
        if value >= 1e6 { return symbol + String(format: "%.1fM", value / 1e6) }
        return symbol + price(value, decimals: 0)
    }

    // MARK: Volume

    static func shareVolume(_ value: Double) -> String {
        scaled(value, myriadDecimals: 1, unit: L("股"))
    }

    /// Compact axis tick for volume charts ("100M", "1.2亿"); the unit is implied by the chart.
    static func volumeTick(_ value: Double) -> String {
        // "1000.0万" -> "1000万", "2.0亿" -> "2亿", "100.00M" -> "100M"; "1.5亿" stays
        scaled(value, myriadDecimals: 1)
            .replacingOccurrences(of: #"\.0+(?=[^0-9]|$)"#, with: "", options: .regularExpression)
    }

    /// A-share volume is quoted in lots (手) of 100 shares.
    static func volume(_ value: Double) -> String {
        scaled(value, myriadDecimals: 1, unit: L("手"))
    }

    // MARK: Date

    static func shortDate(_ iso: String) -> String {
        // Input: "2024-01-15", output: "01-15"
        guard iso.count >= 10 else { return iso }
        let s = iso.index(iso.startIndex, offsetBy: 5)
        let e = iso.index(iso.startIndex, offsetBy: 9)
        return String(iso[s...e])
    }
}
