import SwiftUI

struct ErrorRetryView: View {
    let message: String
    let onRetry: () -> Void

    var body: some View {
        VStack(spacing: 14) {
            // Same tile as everywhere else in the app: an accent outline glyph on the raised neutral, no tinted disc
            Image(systemName: "wifi.exclamationmark")
                .font(.system(size: 24, weight: .regular))
                .foregroundStyle(DS.accent)
                .frame(width: 56, height: 56)
                .background(DS.surfaceHi, in: Circle())
            Text(message)
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Button(action: onRetry) {
                Label("button.retry", systemImage: "arrow.clockwise")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 18)
                    .padding(.vertical, 9)
                    .background(DS.accentFill, in: Capsule())
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity)
        .padding(20)
    }
}
