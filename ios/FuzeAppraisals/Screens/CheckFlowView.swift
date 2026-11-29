import SwiftUI

/// One check, one screen at a time: listing, details, price, what to check, VIN, walk-around,
/// then the checking screen and the report. Closing saves the check so it can be finished later.
struct CheckFlowView: View {
    @Environment(CheckStore.self) private var store
    @Environment(Session.self) private var session
    @Environment(\.dismiss) private var dismiss
    @AppStorage("demoRedFlag") private var demoRedFlag = false
    @AppStorage("demoFailure") private var demoFailure = "none"
    @AppStorage("serviceMode") private var serviceMode: ServiceMode = .sample
    @AppStorage("serverURL") private var serverURL = ""

    @State private var check: CarCheck
    @State private var step: CheckStep
    @State private var movingForward = true
    @State private var isWorking = false
    @State private var isLeaving = false
    @State private var precheckError: AppraisalError?
    private let onFinish: (String?) -> Void

    init(check: CarCheck, onFinish: @escaping (String?) -> Void) {
        _check = State(initialValue: check)
        let start: CheckStep = check.isDone ? .report : (check.step == .checking ? .walkAround : check.step)
        _step = State(initialValue: start)
        self.onFinish = onFinish
    }

    private var service: any AppraisalService {
        switch serviceMode {
        case .sample:
            return MockAppraisalService(simulateRedFlag: demoRedFlag, simulatedError: simulatedError)
        case .live: return BackendAppraisalService(address: serverURL)
        case .offlineDemo: return RecordedAppraisalService()
        }
    }

    private var simulatedError: AppraisalError? {
        switch demoFailure {
        case "unreadable": .unreadableScreenshot
        case "offline": .offline
        case "timedOut": .timedOut
        case "unauthorized": .unauthorized
        case "rateLimited": .rateLimited
        case "server": .server(message: "Test failure from the Account sheet.")
        default: nil
        }
    }

    var body: some View {
        ZStack {
            screen
                .id(step)
                .transition(.push(from: movingForward ? .trailing : .leading))
        }
        .background(Theme.background.ignoresSafeArea())
        // The camera steps hide the status bar. It's controlled here, not in those steps, so it
        // comes back before the flow closes (a dismissed cover otherwise leaves it hidden).
        .statusBarHidden(!isLeaving && (step == .vin || step == .walkAround))
    }

    @ViewBuilder
    private var screen: some View {
        switch step {
        case .listing:
            ListingStepView(
                service: service,
                onClose: close,
                onSignIn: signInAgain,
                onScreenshot: saveListingThumbnail,
                onRead: { details in
                    check.listing = details
                    go(.details)
                },
                onTypeInstead: { go(.details) }
            )
        case .details:
            DetailsStepView(
                listing: $check.listing, isWorking: isWorking, error: precheckError,
                onBack: back, onClose: close, onConfirm: confirmDetails, onSignIn: signInAgain,
                onAcknowledge: { precheckError = nil }
            )
        case .price:
            PriceStepView(check: check, onBack: back, onClose: close, onNext: { go(.whatToCheck) })
        case .whatToCheck:
            WhatToCheckStepView(check: check, onBack: back, onClose: close, onSave: saveForViewing)
        case .vin:
            VINStepView(check: $check, onBack: back, onClose: close, onNext: { go(.walkAround) })
        case .walkAround:
            WalkAroundStepView(check: $check, onBack: back, onClose: close, onNext: { go(.checking) })
        case .checking:
            CheckingView(check: check, service: service, onClose: close, onSignIn: signInAgain, onDone: finish)
        case .report:
            ReportView(check: check, onDone: { leave(message: nil) })
        }
    }

    private func go(_ next: CheckStep) {
        precheckError = nil
        movingForward = next > step
        withAnimation(.snappy(duration: 0.32)) { step = next }
    }

    private func back() {
        guard let previous = step.previous else { return }
        go(previous)
    }

    /// Prices the listing, then shows the Price step. On a failure the Details step stays put.
    private func confirmDetails() {
        guard !isWorking, check.listing.isComplete else { return }
        precheckError = nil
        isWorking = true
        Task {
            do {
                let precheck = try await service.precheck(for: check.listing)
                isWorking = false
                guard !isLeaving, step == .details else { return }
                check.precheck = precheck
                go(.price)
            } catch {
                isWorking = false
                if !isLeaving, step == .details, !(error is CancellationError) {
                    precheckError = AppraisalError(error)
                }
            }
        }
    }

    private func saveForViewing() {
        check.step = .vin
        store.save(check)
        leave(message: "Saved. Open this check at the car.")
    }

    private func finish(_ report: Report) {
        check.report = report
        check.step = .report
        store.save(check)
        go(.report)
    }

    /// Close and save: keeps the check on Home when there's anything worth keeping.
    /// Keeps a square crop of the car photo from the ad's screenshot as the check's thumbnail.
    private func saveListingThumbnail(_ screenshot: UIImage) {
        let checkID = check.id
        Task.detached(priority: .utility) {
            guard let thumbnail = ListingThumbnail.make(from: screenshot) else { return }
            try? PhotoStore.saveListingThumbnail(thumbnail, checkID: checkID)
        }
    }

    private func close() {
        guard !check.listing.title.isEmpty else { return leave(message: nil) }
        check.step = step == .checking ? .walkAround : step
        store.save(check)
        leave(message: "Saved to your checks.")
    }

    private func signInAgain() {
        close()
        session.signOut()
    }

    private func leave(message: String?) {
        isLeaving = true
        onFinish(message)
        Task {
            // One frame for the status bar to come back before the cover goes.
            try? await Task.sleep(for: .milliseconds(50))
            dismiss()
        }
    }
}
