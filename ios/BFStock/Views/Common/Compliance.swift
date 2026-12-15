import SwiftUI

// App Store rules that apply to the whole app:
// - 5.1.2(i): ask before anything a person types goes to a third-party AI (DeepSeek), and say so plainly.
// - 1.2: other people's nicknames (leaderboards, contests, class boards) can be reported and blocked.

// MARK: - AI consent

enum AIConsent {
    /// Bump the suffix if what is sent to the AI provider changes, so people are asked again.
    static let storageKey = "bfs_ai_consent_v1"
}

/// Shows a consent card in place of an AI feature until the person agrees once.
private struct AIConsentGate: ViewModifier {
    @AppStorage(AIConsent.storageKey) private var agreed = false

    func body(content: Content) -> some View {
        if agreed {
            content
        } else {
            AIConsentCard { agreed = true }
        }
    }
}

extension View {
    func aiConsentGate() -> some View { modifier(AIConsentGate()) }
}

private struct AIConsentCard: View {
    let onAgree: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Image(systemName: "hand.raised")
                    .font(.system(size: 24, weight: .regular))
                    .foregroundStyle(DS.accent)
                    .frame(width: 56, height: 56)
                    .background(DS.surfaceHi, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                Text(L("使用 AI 功能前，请先看一下"))
                    .font(.system(.title3).weight(.semibold))
                VStack(alignment: .leading, spacing: 12) {
                    point("paperplane", L("你在 AI 老师和模拟面试里输入的文字，会发给第三方 AI 服务 DeepSeek（服务器在中国）来生成回答。"))
                    point("externaldrive", L("我们的服务器不保存这些对话，但 DeepSeek 可能按它自己的隐私政策保存。"))
                    point("person.crop.circle.badge.xmark", L("请不要输入姓名、学校、电话、地址等个人信息。"))
                    point("exclamationmark.triangle", L("AI 的回答可能出错，只用于学习，不构成投资建议。"))
                }
                .card(padding: 16)
                Link(destination: URL(string: "https://bestfriendstock.com/privacy")!) {
                    Label(L("隐私政策 / Privacy Policy"), systemImage: "arrow.up.right")
                        .font(.footnote)
                }
                Button(action: onAgree) {
                    Text(L("同意并继续"))
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity).padding(.vertical, 13)
                        .background(DS.accentFill, in: RoundedRectangle(cornerRadius: DS.tileRadius, style: .continuous))
                        .foregroundStyle(.white)
                }
                Text(L("不同意也可以继续使用 App 的其他功能。之后可以在「关于」里撤回同意。"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(20)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(DS.bg.ignoresSafeArea())
    }

    private func point(_ icon: String, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(DS.accent)
                .frame(width: 22)
            Text(text)
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

// MARK: - Report and block nicknames

/// Nicknames this person chose to hide. Kept on the device only.
@MainActor
final class ModerationStore: ObservableObject {
    static let shared = ModerationStore()
    private static let key = "bfs_blocked_nicknames"

    @Published private(set) var blocked: Set<String>

    private init() {
        blocked = Set(UserDefaults.standard.stringArray(forKey: Self.key) ?? [])
    }

    func isBlocked(_ nickname: String) -> Bool { blocked.contains(nickname) }

    func block(_ nickname: String) { blocked.insert(nickname); save() }
    func unblockAll() { blocked.removeAll(); save() }

    private func save() { UserDefaults.standard.set(Array(blocked).sorted(), forKey: Self.key) }

    /// Sends a report to the site's message inbox (admin "用户留言"), where it is reviewed.
    func report(_ nickname: String, context: String) async -> Bool {
        struct Body: Encodable { let topic, message, page, lang: String }
        struct Reply: Decodable { let ok: Bool? }
        let body = Body(topic: "report", message: "举报昵称 / Reported nickname: \(nickname)\n\(context)",
                        page: "ios", lang: Lang.code)
        do {
            let _: Reply = try await APIClient.shared.post("/contact", body: body)
            return true
        } catch {
            return false
        }
    }
}

/// Another person's nickname: long-press to report or block. Blocked names show as a placeholder.
struct ModeratedName: View {
    let nickname: String
    let isMe: Bool
    let context: String
    var font: Font = .subheadline
    var suffix: String = ""

    @ObservedObject private var store = ModerationStore.shared
    @State private var confirmBlock = false
    @State private var reportResult: Bool?

    var body: some View {
        let hidden = !isMe && store.isBlocked(nickname)
        Text(hidden ? L("已屏蔽的用户") : nickname + suffix)
            .font(font)
            .foregroundStyle(hidden ? Color.secondary : Color.primary)
            .contextMenu {
                if !isMe {
                    Button { Task { reportResult = await store.report(nickname, context: context) } } label: {
                        Label(L("举报这个昵称"), systemImage: "flag")
                    }
                    if !hidden {
                        Button(role: .destructive) { confirmBlock = true } label: {
                            Label(L("屏蔽这个昵称"), systemImage: "eye.slash")
                        }
                    }
                }
            }
            .confirmationDialog(L("屏蔽后，这个昵称在你的 App 里会显示为「已屏蔽的用户」。"),
                                isPresented: $confirmBlock, titleVisibility: .visible) {
                Button(L("屏蔽"), role: .destructive) { store.block(nickname) }
            }
            .alert(reportResult == true ? L("已收到举报，我们会尽快处理") : L("发送失败，请稍后再试"),
                   isPresented: Binding(get: { reportResult != nil }, set: { if !$0 { reportResult = nil } })) {
                Button(L("好")) {}
            }
    }
}

/// One line under a list of nicknames, so people know the long-press exists.
struct ModerationHint: View {
    var body: some View {
        Text(L("长按昵称可以举报或屏蔽"))
            .font(.caption2)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}
