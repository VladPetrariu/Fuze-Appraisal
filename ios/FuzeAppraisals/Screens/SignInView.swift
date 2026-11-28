import AuthenticationServices
import SwiftUI

/// One tap with Sign in with Apple. Checks stay on the phone.
///
/// With Live server picked in Account, Apple's identity token goes to the backend, which checks it
/// with Apple and answers with its own session token (#12). The token is kept in the Keychain and
/// sent on every call. With Sample data the app continues either way, so the Simulator works
/// without an Apple ID.
struct SignInView: View {
    @Environment(Session.self) private var session
    @Environment(\.colorScheme) private var colorScheme
    @AppStorage("serviceMode") private var serviceMode: ServiceMode = .sample
    @AppStorage("serverURL") private var serverURL = ""
    @State private var isSigningIn = false
    /// Why the last sign-in didn't finish, while the alert shows.
    @State private var failure: String?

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
                } onCompletion: { result in
                    if serviceMode == .live {
                        exchange(result)
                    } else {
                        // Sample data: continue either way, so the Simulator works without an Apple ID.
                        session.signIn()
                    }
                }
                .signInWithAppleButtonStyle(colorScheme == .dark ? .white : .black)
                .frame(height: Theme.buttonHeight)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(isSigningIn)
                .opacity(isSigningIn ? 0.5 : 1)

                if isSigningIn {
                    HStack(spacing: 8) {
                        ProgressView()
                        Text("Signing in…")
                    }
                    .font(.footnote)
                    .foregroundStyle(Theme.textSecondary)
                } else {
                    Label("Your checks stay on your phone.", systemImage: "lock")
                        .font(.footnote)
                        .foregroundStyle(Theme.textSecondary)
                }
            }
            .padding(.horizontal, Theme.margin)
            .padding(.bottom, 8)
        }
        .background(Theme.background.ignoresSafeArea())
        .alert(
            "Sign in didn't finish. Try again.",
            isPresented: Binding(get: { failure != nil }, set: { if !$0 { failure = nil } }),
            presenting: failure
        ) { _ in
            Button("OK", role: .cancel) {}
            // The way out when the server address is wrong or the server is down: Account can't
            // be opened before signing in.
            Button("Use sample data") {
                serviceMode = .sample
                session.signIn()
            }
        } message: { reason in
            Text(reason)
        }
    }

    /// Live server: sends Apple's identity token to POST /v1/auth/apple, keeps the session token
    /// the backend answers with, then signs in. Anything that goes wrong shows the alert and
    /// stays on this screen; closing Apple's sheet just stays.
    private func exchange(_ result: Result<ASAuthorization, Error>) {
        let identityToken: String
        switch result {
        case .failure(let error):
            if (error as? ASAuthorizationError)?.code == .canceled { return }
            failure = "Apple didn't finish signing you in."
            return
        case .success(let authorization):
            guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
                  let data = credential.identityToken,
                  let token = String(data: data, encoding: .utf8) else {
                failure = "Apple didn't send a sign-in token."
                return
            }
            identityToken = token
        }
        #if DEBUG
        // For testing the backend with curl (#12): the token lasts about 10 minutes.
        print("SignInView: Apple identity token (DEBUG builds only):\n\(identityToken)")
        #endif

        isSigningIn = true
        let service = BackendAppraisalService(address: serverURL, sessionToken: nil)
        Task {
            defer { isSigningIn = false }
            do {
                let sessionToken = try await service.signIn(identityToken: identityToken)
                try Keychain.save(sessionToken)
                session.signIn()
            } catch is Keychain.SaveError {
                failure = "Couldn't keep the sign-in on this iPhone."
            } catch is CancellationError {
                return
            } catch {
                let problem = AppraisalError(error)
                failure = problem == .unauthorized
                    ? "The server couldn't confirm your Apple sign-in."
                    : problem.plainDescription
            }
        }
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
