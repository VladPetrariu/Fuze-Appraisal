import Foundation
import Observation

/// Whether the person has signed in. The prototype keeps a flag on the phone.
/// With the backend, the server will verify Apple's identity token and cap checks per person.
@Observable
final class Session {
    private(set) var isSignedIn: Bool

    private let defaults: UserDefaults
    private static let key = "signedIn"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        isSignedIn = defaults.bool(forKey: Self.key)
    }

    func signIn() {
        isSignedIn = true
        defaults.set(true, forKey: Self.key)
    }

    func signOut() {
        isSignedIn = false
        defaults.set(false, forKey: Self.key)
    }
}
