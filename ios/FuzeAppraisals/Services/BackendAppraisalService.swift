import Foundation
import UIKit

/// The FastAPI backend. The routes, field names and error format are the contract in #46; the JSON
/// matches `Models.swift`. Every price comes from the backend's price model: this type only sends
/// what the person picked and decodes the answers.
struct BackendAppraisalService: AppraisalService {
    let baseURL: URL
    /// The backend's session token, sent as `Authorization: Bearer …` on every call (#12).
    /// `init(address:)` reads it from the Keychain.
    var sessionToken: String?

    private static let requestTimeout: TimeInterval = 30
    /// Signing in is often the call that wakes a sleeping server, which can take up to a minute.
    private static let signInTimeout: TimeInterval = 60
    private static let pollInterval: Duration = .seconds(1.5)
    private static let appraisalLimit: Duration = .seconds(90)
    /// Keeps uploads well under the server's 5 MB limit.
    private static let maxLongEdge: CGFloat = 2000

    /// POST /v1/listing/read, with the screenshot as the multipart file `screenshot`.
    func readListing(screenshot: Data) async throws -> ListingDetails {
        guard let jpeg = Self.uploadJPEG(from: screenshot) else { throw AppraisalError.unreadableScreenshot }
        var form = MultipartForm()
        form.add(name: "screenshot", filename: "screenshot.jpg", contentType: "image/jpeg", data: jpeg)
        var request = try makeRequest("POST", "v1/listing/read")
        form.attach(to: &request)
        return try decode(ListingDetails.self, from: try await send(request))
    }

    /// POST /v1/precheck, with the listing as JSON.
    func precheck(for listing: ListingDetails) async throws -> Precheck {
        var request = try makeRequest("POST", "v1/precheck")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try encoder.encode(listing)
        return try decode(Precheck.self, from: try await send(request))
    }

    /// POST /v1/appraisal starts a job; GET /v1/appraisal/{jobId} every 1.5 s until it's done,
    /// giving up after 90 s in all.
    ///
    /// Each photo taken goes as the file `photo<i>` (`photo<i>.jpg`, `image/jpeg`), where `i` is
    /// the shot's place in `WalkAroundShot.all`. A skipped shot sends no part. The photos are the
    /// JPEGs `PhotoStore` saved: at most 1600 px on the long edge at quality 0.7, so all eight
    /// together stay well under the server's 5 MB limit.
    func appraise(_ check: CarCheck, photos: [Data]) async throws -> Report {
        let deadline = ContinuousClock.now + Self.appraisalLimit
        var form = MultipartForm()
        form.add(name: "check", contentType: "application/json", data: try encoder.encode(check))
        for (index, photo) in photos.prefix(WalkAroundShot.all.count).enumerated() where !photo.isEmpty {
            form.add(name: "photo\(index)", filename: "photo\(index).jpg", contentType: "image/jpeg", data: photo)
        }
        var request = try makeRequest("POST", "v1/appraisal")
        form.attach(to: &request)
        let job = try decode(JobCreated.self, from: try await send(request))

        while true {
            try await Task.sleep(for: Self.pollInterval)
            try Task.checkCancellation()
            let remaining = deadline - ContinuousClock.now
            guard remaining > .zero else { throw AppraisalError.timedOut }
            var poll = try makeRequest("GET", "v1/appraisal/\(job.jobId)")
            poll.timeoutInterval = min(Self.requestTimeout, remaining / .seconds(1))
            let answer = try decode(AppraisalJob.self, from: try await send(poll))
            switch answer.status {
            case .queued, .running:
                continue
            case .done:
                guard let report = answer.report else { throw Self.unreadableAnswer }
                return report
            case .failed:
                throw Self.mapped(status: nil, body: answer.error)
            }
        }
    }

    /// GET /health, for Test connection in the Account sheet. Returns once the server answers
    /// `{"ok": true}`.
    func checkHealth() async throws {
        let health = try decode(Health.self, from: try await send(makeRequest("GET", "health")))
        guard health.ok else { throw AppraisalError.server(message: "The server answered but isn't ready.") }
    }

    /// POST /v1/auth/apple: swaps Sign in with Apple's identity token (the JWT as a string) for the
    /// backend's session token (#12). A token the server turns down throws `.unauthorized` without
    /// signing anyone out.
    func signIn(identityToken: String) async throws -> String {
        var request = try makeRequest("POST", "v1/auth/apple")
        request.setValue(nil, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try encoder.encode(AppleSignIn(identityToken: identityToken))
        request.timeoutInterval = Self.signInTimeout
        let answer = try decode(SessionToken.self, from: try await send(request, signsOutOnUnauthorized: false))
        guard !answer.token.isEmpty else { throw Self.unreadableAnswer }
        return answer.token
    }
}

extension BackendAppraisalService {
    /// The service for the server address typed in Account, with the session token from the
    /// Keychain. A missing `https://` is added. When the address still isn't an http or https
    /// address, every call throws `.server(message: "Set a server address in Account.")`.
    init(address: String, sessionToken: String? = Keychain.load()) {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty, !text.contains("://") { text = "https://" + text }
        self.init(baseURL: URL(string: text) ?? Self.noAddress, sessionToken: sessionToken)
    }

    /// Fails the address check in `makeRequest`.
    private static let noAddress = URL(string: "about:blank")!
}

// MARK: - Requests

private extension BackendAppraisalService {
    static let unreadableAnswer = AppraisalError.server(message: "The server sent something the app couldn't read.")

    var encoder: JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return encoder
    }

    var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }

    func makeRequest(_ method: String, _ path: String) throws -> URLRequest {
        guard let scheme = baseURL.scheme?.lowercased(), scheme == "https" || scheme == "http",
              let host = baseURL.host(), !host.isEmpty else {
            throw AppraisalError.server(message: "Set a server address in Account.")
        }
        var request = URLRequest(
            url: baseURL.appending(path: path),
            cachePolicy: .reloadIgnoringLocalCacheData,
            timeoutInterval: Self.requestTimeout
        )
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let sessionToken {
            request.setValue("Bearer \(sessionToken)", forHTTPHeaderField: "Authorization")
        }
        return request
    }

    /// The body of a 2xx answer. Everything else becomes an `AppraisalError`. A 401 also signs the
    /// person out (`Session.signInExpired`), so the sign-in screen gets a new token.
    func send(_ request: URLRequest, signsOutOnUnauthorized: Bool = true) async throws -> Data {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await URLSession.shared.data(for: request)
        } catch let error as URLError {
            throw Self.mapped(error)
        }
        guard let http = response as? HTTPURLResponse else { throw Self.unreadableAnswer }
        guard (200..<300).contains(http.statusCode) else {
            let body = try? JSONDecoder().decode(ErrorEnvelope.self, from: data).error
            #if DEBUG
            if body == nil { Self.log("HTTP \(http.statusCode) from \(request.url?.path() ?? "")", data: data) }
            #endif
            let failure = Self.mapped(status: http.statusCode, body: body)
            if failure == .unauthorized, signsOutOnUnauthorized {
                await MainActor.run { NotificationCenter.default.post(name: Session.signInExpired, object: nil) }
            }
            throw failure
        }
        return data
    }

    func decode<Answer: Decodable>(_ type: Answer.Type, from data: Data) throws -> Answer {
        do {
            return try decoder.decode(type, from: data)
        } catch {
            #if DEBUG
            Self.log("Couldn't decode \(type): \(error)", data: data)
            #endif
            throw Self.unreadableAnswer
        }
    }

    static func mapped(_ error: URLError) -> Error {
        switch error.code {
        case .cancelled:
            return CancellationError()
        case .notConnectedToInternet, .networkConnectionLost, .cannotFindHost, .cannotConnectToHost, .dataNotAllowed:
            return AppraisalError.offline
        case .timedOut:
            return AppraisalError.timedOut
        case .appTransportSecurityRequiresSecureConnection:
            return AppraisalError.server(message: "Use an https:// address. iOS blocks plain http.")
        default:
            return AppraisalError.server(message: error.localizedDescription)
        }
    }

    /// A non-2xx status or a failed job: 401 and 429 by status, the rest by the error code, else the
    /// server's message.
    static func mapped(status: Int?, body: ErrorBody?) -> AppraisalError {
        if status == 401 || body?.code == "unauthorized" { return .unauthorized }
        if status == 429 || body?.code == "rate_limited" { return .rateLimited }
        if body?.code == "unreadable_screenshot" { return .unreadableScreenshot }
        if let message = body?.message, !message.isEmpty { return .server(message: message) }
        if let status { return .server(message: "Something went wrong on the server (HTTP \(status)).") }
        return .server(message: "Something went wrong on the server.")
    }

    /// The screenshot as a JPEG at quality 0.8 with its long edge at most 2000 px. Nil when the
    /// data isn't an image.
    static func uploadJPEG(from data: Data) -> Data? {
        guard let image = UIImage(data: data) else { return nil }
        let pixels = CGSize(width: image.size.width * image.scale, height: image.size.height * image.scale)
        let longEdge = max(pixels.width, pixels.height)
        guard longEdge > 0 else { return nil }
        let factor = min(1, maxLongEdge / longEdge)
        let size = CGSize(width: max(1, (pixels.width * factor).rounded()), height: max(1, (pixels.height * factor).rounded()))
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        let resized = UIGraphicsImageRenderer(size: size, format: format).image { context in
            UIColor.white.setFill()
            context.fill(CGRect(origin: .zero, size: size))
            image.draw(in: CGRect(origin: .zero, size: size))
        }
        return resized.jpegData(compressionQuality: 0.8)
    }

    #if DEBUG
    static func log(_ problem: String, data: Data) {
        print("BackendAppraisalService: \(problem)\n\(String(decoding: data, as: UTF8.self))")
    }
    #endif
}

// MARK: - Wire types

private struct JobCreated: Decodable {
    let jobId: String
}

private struct AppraisalJob: Decodable {
    enum Status: String, Decodable { case queued, running, done, failed }

    let status: Status
    let report: Report?
    let error: ErrorBody?
}

private struct ErrorEnvelope: Decodable {
    let error: ErrorBody
}

private struct ErrorBody: Decodable {
    let code: String
    let message: String
}

private struct Health: Decodable {
    let ok: Bool
}

private struct AppleSignIn: Encodable {
    let identityToken: String
}

private struct SessionToken: Decodable {
    let token: String
}

/// A multipart/form-data body.
private struct MultipartForm {
    private let boundary = "Boundary-\(UUID().uuidString)"
    private var body = Data()

    /// A part with a filename arrives as a file; without one, as a form field.
    mutating func add(name: String, filename: String? = nil, contentType: String, data: Data) {
        var disposition = "form-data; name=\"\(name)\""
        if let filename { disposition += "; filename=\"\(filename)\"" }
        body.append(Data("--\(boundary)\r\nContent-Disposition: \(disposition)\r\nContent-Type: \(contentType)\r\n\r\n".utf8))
        body.append(data)
        body.append(Data("\r\n".utf8))
    }

    /// Sets the request's body and its Content-Type with the boundary.
    func attach(to request: inout URLRequest) {
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = body + Data("--\(boundary)--\r\n".utf8)
    }
}
