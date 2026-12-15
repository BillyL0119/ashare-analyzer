import SwiftUI

struct LeaderboardView: View {
    @ObservedObject var vm: PaperTradingViewModel
    let market: Market
    @Environment(\.dismiss) private var dismiss

    private var top3: [LeaderboardEntry] { Array(vm.leaderboard.prefix(3)) }
    private var rest: [LeaderboardEntry] { Array(vm.leaderboard.dropFirst(3)) }

    var body: some View {
        NavigationStack {
            Group {
                if !vm.leaderboardLoaded {
                    ProgressView("加载排行榜…")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if vm.leaderboard.isEmpty {
                    Text(L("还没有人在这个市场交易过，完成第一笔交易就能上榜"))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(32)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        VStack(spacing: 20) {
                            podium
                            if !rest.isEmpty {
                                VStack(spacing: 0) {
                                    ForEach(Array(rest.enumerated()), id: \.element.id) { idx, entry in
                                        LeaderboardRow(entry: entry, market: market)
                                            .padding(.horizontal, 16)
                                            .padding(.vertical, 11)
                                            .background(entry.isMe ? DS.accent.opacity(0.12) : Color.clear)
                                        if idx < rest.count - 1 { RowDivider() }
                                    }
                                }
                                .clipShape(RoundedRectangle(cornerRadius: DS.radius, style: .continuous))
                                .card(padding: 0)
                            }
                            ModerationHint()
                        }
                        .padding(16)
                    }
                }
            }
            .background(DS.bg.ignoresSafeArea())
            .navigationTitle(L("收益排行榜") + " · " + market.label)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("关闭") { dismiss() }
                }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationBackground(DS.bg)
        .task { await vm.loadLeaderboard(market: market) }
    }

    // Order 2 – 1 – 3 with the winner raised.
    private var podium: some View {
        let order: [Int] = top3.count >= 3 ? [1, 0, 2] : Array(top3.indices)
        return HStack(alignment: .bottom, spacing: 10) {
            ForEach(order, id: \.self) { i in
                PodiumCard(entry: top3[i], isFirst: top3[i].rank == 1, market: market)
            }
        }
    }
}

private func medalColor(_ rank: Int) -> Color? {
    switch rank {
    case 1: return Color(r: 0xF5, g: 0xC5, b: 0x42)
    case 2: return Color(r: 0xB8, g: 0xC2, b: 0xD0)
    case 3: return Color(r: 0xD9, g: 0x8A, b: 0x4E)
    default: return nil
    }
}

private struct PodiumCard: View {
    let entry: LeaderboardEntry
    let isFirst: Bool
    let market: Market

    var body: some View {
        let medal = medalColor(entry.rank) ?? .secondary
        VStack(spacing: 8) {
            Image(systemName: isFirst ? "crown.fill" : "medal.fill")
                .font(.system(size: isFirst ? 22 : 18, weight: .semibold))
                .foregroundStyle(medal)
            Text("\(entry.rank)")
                .font(.system(size: isFirst ? 30 : 24, weight: .semibold))
                .foregroundStyle(medal)
            ModeratedName(nickname: entry.nickname, isMe: entry.isMe,
                          context: "leaderboard \(market.rawValue) #\(entry.rank)",
                          font: .caption.weight(.semibold), suffix: entry.isMe ? L("（我）") : "")
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            PctPill(pct: entry.returnPct, market: market, minWidth: 0)
                .fixedSize()
            Text(market.currencySymbol + entry.totalValue.formatted(.number.precision(.fractionLength(0))))
                .font(.system(.caption2))
                .monospacedDigit()
                .foregroundStyle(.secondary)
        }
        .padding(.vertical, isFirst ? 20 : 14)
        .padding(.horizontal, 8)
        .frame(maxWidth: .infinity)
        .background {
            RoundedRectangle(cornerRadius: DS.radius, style: .continuous)
                .fill(DS.surface)
        }
        .overlay(
            RoundedRectangle(cornerRadius: DS.radius, style: .continuous)
                .strokeBorder(entry.isMe ? DS.accent : medal.opacity(0.35), lineWidth: entry.isMe ? 1.5 : 1)
        )
    }
}

private struct LeaderboardRow: View {
    let entry: LeaderboardEntry
    let market: Market

    var body: some View {
        HStack(spacing: 12) {
            Text("\(entry.rank)")
                .font(.system(.subheadline).weight(.semibold))
                .monospacedDigit()
                .foregroundStyle(.secondary)
                .frame(width: 28)

            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    ModeratedName(nickname: entry.nickname, isMe: entry.isMe,
                                  context: "leaderboard \(market.rawValue) #\(entry.rank)",
                                  font: .subheadline.weight(entry.isMe ? .semibold : .regular))
                    if entry.isMe {
                        Text("我")
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(DS.accentFill, in: Capsule())
                    }
                }
                Text(market.currencySymbol + entry.totalValue.formatted(.number.precision(.fractionLength(0))))
                    .font(.caption)
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
            }

            Spacer()
            PctPill(pct: entry.returnPct, market: market)
        }
    }
}
