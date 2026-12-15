import SwiftUI

struct AboutSheet: View {
    @Environment(\.dismiss) private var dismiss
    @AppStorage("appearance") private var appearance = AppearanceSetting.system.rawValue
    @AppStorage(Lang.storageKey) private var language = AppLanguage.system.rawValue
    @AppStorage(AIConsent.storageKey) private var aiConsent = false
    @ObservedObject private var moderation = ModerationStore.shared

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 22) {
                    hero

                    VStack(alignment: .leading, spacing: 10) {
                        SectionHeader(L("外观"))
                        HStack(spacing: 8) {
                            ForEach(AppearanceSetting.allCases) { opt in
                                Button {
                                    withAnimation(.easeInOut(duration: 0.25)) { appearance = opt.rawValue }
                                } label: {
                                    Text(opt.label)
                                        .font(.subheadline.weight(.semibold))
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 10)
                                        .foregroundStyle(appearance == opt.rawValue ? Color.white : Color.primary)
                                        .background(appearance == opt.rawValue ? DS.accentFill : DS.surfaceHi, in: Capsule())
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .card()
                    }

                    VStack(alignment: .leading, spacing: 10) {
                        SectionHeader(L("语言"))
                        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: 3), spacing: 8) {
                            ForEach(AppLanguage.allCases) { opt in
                                Button {
                                    withAnimation(.easeInOut(duration: 0.25)) { language = opt.rawValue }
                                } label: {
                                    Text(opt.nativeName)
                                        .font(.subheadline.weight(.semibold))
                                        .lineLimit(1)
                                        .minimumScaleFactor(0.8)
                                        .frame(maxWidth: .infinity)
                                        .padding(.vertical, 10)
                                        .foregroundStyle(language == opt.rawValue ? Color.white : Color.primary)
                                        .background(language == opt.rawValue ? DS.accentFill : DS.surfaceHi, in: Capsule())
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .card()
                        .sensoryFeedback(.selection, trigger: language)
                    }

                    group(L("关于")) {
                        infoRow(L("开发者"), "Billy L.")
                        RowDivider()
                        infoRow(L("网站"), "bestfriendstock.com")
                        RowDivider()
                        linkRow(L("访问网站"), "safari", "https://bestfriendstock.com")
                    }

                    group(L("法律")) {
                        linkRow(L("用户协议与免责声明 / Terms"), "doc.text", "https://bestfriendstock.com/terms")
                        RowDivider()
                        linkRow(L("隐私政策 / Privacy Policy"), "hand.raised", "https://bestfriendstock.com/privacy")
                        RowDivider()
                        linkRow(L("数据来源与计算方法"), "function", "https://bestfriendstock.com/methodology")
                        RowDivider()
                        note(L("免责声明"), L("本应用仅供学习和教育目的，不构成投资、财务、税务或法律建议，也不是买卖任何证券的推荐。开发者不是持牌投资顾问，可能持有 App 中出现的股票。评分、信号和区间都是程序按公开数据算出来的，对所有人都一样，没有考虑你的个人情况。行情数据可能有延迟或错误。AI 内容由 AI 生成，可能出错。投资有风险，可能亏掉本金。"))
                    }

                    group(L("数据与隐私")) {
                        note(L("数据说明"), L("模拟盘记录、昵称和班级数据存储在我们的服务器上，通过设备匿名 ID 关联，不绑定任何个人身份。重置账户会删除相关的交易数据。AI 老师和模拟面试的对话不保存在我们的服务器上。"))
                        RowDivider()
                        Toggle(isOn: $aiConsent) {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(L("允许把 AI 对话发给 DeepSeek")).font(.subheadline)
                                Text(L("关闭后，AI 老师和模拟面试会先请你重新同意")).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .tint(DS.accentFill)
                        .padding(16)
                        if !moderation.blocked.isEmpty {
                            RowDivider()
                            Button { moderation.unblockAll() } label: {
                                HStack {
                                    Text(L("取消屏蔽全部昵称（%d 个）", moderation.blocked.count)).font(.subheadline)
                                    Spacer()
                                }
                                .padding(16)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                        RowDivider()
                        linkRow(L("联系 / 删除数据请求"), "envelope", "https://bestfriendstock.com/contact")
                    }
                }
                .padding(16)
            }
            .background(DS.bg.ignoresSafeArea())
            .navigationTitle("关于")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("关闭") { dismiss() }
                }
            }
        }
        .presentationDetents([.large])
        .presentationBackground(DS.bg)
    }

    private var hero: some View {
        VStack(spacing: 10) {
            Image(systemName: "chart.line.uptrend.xyaxis")
                .font(.system(size: 30, weight: .medium))
                .foregroundStyle(DS.accent)
                .frame(width: 76, height: 76)
                .background(DS.surfaceHi, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
            Text("BFStock")
                .font(.system(.title2).weight(.semibold))
            Text("Best Friend Stock · 版本 1.0")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.top, 8)
    }

    private func group<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            SectionHeader(title)
            VStack(spacing: 0, content: content).card(padding: 0)
        }
    }

    private func infoRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).font(.subheadline)
            Spacer()
            Text(value).font(.subheadline).foregroundStyle(.secondary)
        }
        .padding(16)
    }

    private func linkRow(_ title: String, _ icon: String, _ url: String) -> some View {
        Link(destination: URL(string: url)!) {
            HStack(spacing: 12) {
                Image(systemName: icon)
                    .foregroundStyle(DS.accent)
                    .frame(width: 22)
                Text(title).font(.subheadline).foregroundStyle(.primary)
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.tertiary)
            }
            .padding(16)
            .contentShape(Rectangle())
        }
    }

    private func note(_ title: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.subheadline.weight(.semibold))
            Text(text)
                .font(.footnote)
                .foregroundStyle(.secondary)
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
