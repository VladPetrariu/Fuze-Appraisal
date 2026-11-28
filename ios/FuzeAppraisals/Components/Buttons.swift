import SwiftUI

/// Pressed state for every tappable surface: a slight shrink and fade.
struct PressableStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .opacity(configuration.isPressed ? 0.85 : 1)
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

/// The one main action on a screen.
struct PrimaryButton: View {
    let title: String
    var systemImage: String?
    var isBusy = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            PrimaryButtonLabel(title: title, systemImage: systemImage, isBusy: isBusy)
        }
        .buttonStyle(PressableStyle())
        .disabled(isBusy)
    }
}

/// The look of the main button, for places that need a different control underneath (ShareLink).
struct PrimaryButtonLabel: View {
    let title: String
    var systemImage: String?
    var isBusy = false

    var body: some View {
        HStack(spacing: 8) {
            if isBusy {
                ProgressView().tint(.white)
            } else if let systemImage {
                Image(systemName: systemImage).font(.body.weight(.semibold))
            }
            Text(title).font(.headline)
        }
        .foregroundStyle(.white)
        .frame(maxWidth: .infinity, minHeight: Theme.buttonHeight)
        .background(Theme.accentFill, in: RoundedRectangle(cornerRadius: Theme.buttonRadius, style: .continuous))
        .contentShape(Rectangle())
    }
}

extension View {
    /// Pins a screen's main action above the home indicator, over the screen's background.
    func pinnedAction<Action: View>(@ViewBuilder _ action: () -> Action) -> some View {
        let content = action()
        return safeAreaInset(edge: .bottom, spacing: 0) {
            content
                .padding(.horizontal, 16)
                .padding(.top, 12)
                .padding(.bottom, 8)
                .background(Theme.background)
        }
    }
}
