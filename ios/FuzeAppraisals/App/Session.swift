import Foundation
import Observation

/// Whether the person has signed in. In Live server mode, signing in also swaps Apple's identity
/// token for the backend's session token, kept in the Keychain (#12). Signing out removes it.
@Observable
final class Session {
    /// Posted when the backend turns the session token down (401). The app signs out, so the
    /// sign-in screen comes back and gets a new token.
    static let signInExpired = Notification.Name("FuzeAppraisals.signInExpired")

    private(set) var isSignedIn: Bool

    private let defaults: UserDefaults
    private static let key = "signedIn"
    @ObservationIgnored private var expiredObserver: NSObjectProtocol?

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        isSignedIn = defaults.bool(forKey: Self.key)
        signOutIfLiveServerHasNoToken()
        expiredObserver = NotificationCenter.default.addObserver(
            forName: Self.signInExpired, object: nil, queue: .main
        ) { [weak self] _ in
            self?.signOut()
        }
    }

    deinit {
        if let expiredObserver { NotificationCenter.default.removeObserver(expiredObserver) }
    }

    func signIn() {
        isSignedIn = true
        defaults.set(true, forKey: Self.key)
    }

    func signOut() {
        Keychain.delete()
        isSignedIn = false
        defaults.set(false, forKey: Self.key)
    }

    /// The Live server needs the backend's session token. Someone signed in without one (under
    /// Sample data, or with a build from before #12) is asked to sign in again, once a server
    /// address is set: signing in for Live sends Apple's token to that address.
    func signOutIfLiveServerHasNoToken() {
        let address = defaults.string(forKey: "serverURL") ?? ""
        guard isSignedIn,
              defaults.string(forKey: "serviceMode") == ServiceMode.live.rawValue,
              !address.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              Keychain.load() == nil else { return }
        signOut()
    }
}
