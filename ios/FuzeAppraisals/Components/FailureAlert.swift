import Foundation

extension AppraisalError {
    /// Any thrown error as an `AppraisalError`; anything else becomes `.server` with the system's
    /// description.
    init(_ error: Error) {
        self = error as? AppraisalError ?? .server(message: error.localizedDescription)
    }

    /// One plain sentence for these alerts and the Account sheet's connection test.
    var plainDescription: String {
        switch self {
        case .unreadableScreenshot: "Try a clearer screenshot that shows the price and kilometres, or type the details yourself."
        case .offline: "Couldn't reach the server. Check your connection and the server address."
        case .timedOut: "The server took too long to answer. Try again in a moment."
        case .unauthorized: "The server asked you to sign in again."
        case .rateLimited: "You've used today's checks. Try again tomorrow."
        case .server(let message): message.isEmpty ? "Something went wrong on the server." : message
        }
    }
}
