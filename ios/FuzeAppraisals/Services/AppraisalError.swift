import Foundation

/// Why a call for an answer failed. The cases are a shared contract (#46): #8 maps the backend's
/// answers onto them and #18 shows each one on screen, so the words for people live there.
enum AppraisalError: Error, Equatable {
    /// The backend couldn't read the ad in the screenshot (422 `unreadable_screenshot`).
    case unreadableScreenshot
    /// No connection, or the server can't be reached.
    case offline
    /// A request, or the whole appraisal, took too long.
    case timedOut
    /// The server turned down the sign-in (401).
    case unauthorized
    /// Today's checks are used up (429).
    case rateLimited
    /// Anything else, with the server's message when it sent one.
    case server(message: String)
}

extension AppraisalError {
    var title: String {
        switch self {
        case .unreadableScreenshot: "We couldn't read that screenshot"
        case .offline: "No connection"
        case .timedOut: "This is taking longer than usual"
        case .unauthorized: "Please sign in again"
        case .rateLimited: "You've used today's checks"
        case .server: "Something went wrong"
        }
    }

    var message: String {
        switch self {
        case .unreadableScreenshot: "Try a clearer screenshot that shows the price and kilometres, or type the details yourself."
        case .offline: "Check your signal and try again. Your check is saved."
        case .timedOut: "The server is slow right now. Try again in a moment."
        case .unauthorized: "Your sign-in has expired. Your check is saved."
        case .rateLimited: "Your check is saved, so you can finish it tomorrow."
        case .server(let message): message.isEmpty ? "The server couldn't finish this check." : message
        }
    }
}
