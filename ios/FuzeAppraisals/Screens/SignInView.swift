import AuthenticationServices
import SwiftUI

/// One tap with Sign in with Apple. Checks stay on the phone.
struct SignInView: View {
    @Environment(Session.self) private var session
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        VStack(spacing: 0) {
            Spacer()
            VStack(spacing: 0) {
                AppIconMark(size: 96)
                Text("Fuze Appraisals")
                    .font(Theme.serif(38, relativeTo: .largeTitle))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .padding(.top, 24)
                Text("Other owners' hindsight, before you buy.")
                    .font(.body)
                    .foregroundStyle(Theme.textSecondary)
                    .multilineTextAlignment(.center)
                    .padding(.top, 8)
                VStack(alignment: .leading, spacing: 14) {
                    ValueLine(symbol: "chart.bar.xaxis", text: "Is the price fair? Checked against past sales.")
                    ValueLine(symbol: "exclamationmark.triangle", text: "What breaks on this model, from owner complaints.")
                    ValueLine(symbol: "doc.text", text: "What to offer, with a report to back it up.")
                }
                .padding(.top, 40)
            }
            .padding(.horizontal, 32)
            Spacer()
            VStack(spacing: 14) {
                SignInWithAppleButton(.signIn) { request in
                    request.requestedScopes = []
                } onCompletion: { _ in
                    // Prototype: continue either way, so the Simulator works without an Apple ID.
                    // With the backend, the server verifies Apple's identity token first.
                    session.signIn()
                }
                .signInWithAppleButtonStyle(colorScheme == .dark ? .white : .black)
                .frame(height: Theme.buttonHeight)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))

                Label("Your checks stay on your phone.", systemImage: "lock")
                    .font(.footnote)
                    .foregroundStyle(Theme.textSecondary)
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, 8)
        }
        .background(Theme.background.ignoresSafeArea())
    }
}

private struct ValueLine: View {
    let symbol: String
    let text: String

    var body: some View {
        HStack(spacing: 12) {
            IconCircle(symbol: symbol)
            Text(text).font(.subheadline).foregroundStyle(Theme.textPrimary)
            Spacer(minLength: 0)
        }
    }
}

#Preview {
    SignInView().environment(Session())
}
