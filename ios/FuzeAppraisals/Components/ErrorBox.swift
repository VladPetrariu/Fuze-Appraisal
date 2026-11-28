import SwiftUI

struct ErrorBox: View {
    let error: AppraisalError

    var body: some View {
        InfoBox(title: error.title, text: error.message)
            .onChange(of: error, initial: true) {
                AccessibilityNotification.Announcement("\(error.title). \(error.message)").post()
            }
    }
}

struct AppraisalRecoveryButtons: View {
    let error: AppraisalError
    let onRetry: () -> Void
    let onSignIn: () -> Void
    let onAcknowledge: () -> Void
    var onTypeInstead: (() -> Void)? = nil
    var onChooseAnother: (() -> Void)? = nil
    var onClose: (() -> Void)? = nil

    var body: some View {
        VStack(spacing: 4) {
            switch error {
            case .unreadableScreenshot:
                if let onTypeInstead {
                    PrimaryButton(title: "Type the details instead", action: onTypeInstead)
                } else {
                    retryButton
                }
                if let onChooseAnother {
                    secondaryButton("Choose another screenshot", action: onChooseAnother)
                }
            case .unauthorized:
                PrimaryButton(title: "Sign in again", action: onSignIn)
            case .rateLimited:
                PrimaryButton(title: "OK", action: onAcknowledge)
            case .offline, .timedOut, .server:
                retryButton
            }
            if let onClose, error != .rateLimited {
                secondaryButton("Close and save", action: onClose)
            }
        }
    }

    private var retryButton: some View {
        PrimaryButton(title: "Try again", action: onRetry)
    }

    private func secondaryButton(_ title: String, action: @escaping () -> Void) -> some View {
        Button(title, action: action)
            .font(.headline)
            .foregroundStyle(Theme.accentText)
            .frame(maxWidth: .infinity, minHeight: 44)
    }
}
