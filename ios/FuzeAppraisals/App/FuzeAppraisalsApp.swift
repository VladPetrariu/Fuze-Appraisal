import SwiftUI

/// Fuze Appraisals helps someone buying a used car from a stranger: is the price fair,
/// what breaks on this model, and what should they offer?
@main
struct FuzeAppraisalsApp: App {
    @State private var session = Session()
    @State private var store = CheckStore()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(session)
                .environment(store)
                .tint(Theme.accentFill)
        }
    }
}

/// Sign-in until the person has signed in, then their checks.
struct RootView: View {
    @Environment(Session.self) private var session

    var body: some View {
        ZStack {
            if session.isSignedIn {
                HomeView().transition(.opacity)
            } else {
                SignInView().transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.25), value: session.isSignedIn)
    }
}
