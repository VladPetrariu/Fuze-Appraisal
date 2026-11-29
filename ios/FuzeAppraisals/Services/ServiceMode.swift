import Foundation

/// Where the answers come from, picked in the Account sheet and stored with
/// `@AppStorage("serviceMode")`. Sample data is the default, so the Simulator and anyone without a
/// server keep working.
enum ServiceMode: String, CaseIterable, Identifiable {
    /// `MockAppraisalService`: canned answers that work offline.
    case sample
    /// `BackendAppraisalService`: the backend at the server address typed in Account.
    case live
    /// `RecordedAppraisalService`: answers bundled with the app.
    case offlineDemo

    var id: String { rawValue }

    var label: String {
        switch self {
        case .sample: "Sample data"
        case .live: "Live server"
        case .offlineDemo: "Offline demo"
        }
    }
}
