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
