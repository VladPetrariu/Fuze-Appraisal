import SwiftUI

/// One check, one screen at a time: listing, details, price, what to check, VIN, walk-around,
/// then the checking screen and the report. Closing saves the check so it can be finished later.
struct CheckFlowView: View {
    @Environment(CheckStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @AppStorage("demoRedFlag") private var demoRedFlag = false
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
        case .sample: return MockAppraisalService(simulateRedFlag: demoRedFlag)
        case .live: return BackendAppraisalService(address: serverURL)
        case .offlineDemo: return RecordedAppraisalService()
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
        .failureAlert("Couldn't check the price", error: $precheckError)
    }

    @ViewBuilder
    private var screen: some View {
        switch step {
        case .listing:
            ListingStepView(
                service: service,
                onClose: close,
                onRead: { details in
                    check.listing = details
                    go(.details)
                },
                onTypeInstead: { go(.details) }
            )
        case .details:
            DetailsStepView(listing: $check.listing, isWorking: isWorking, onBack: back, onClose: close, onConfirm: confirmDetails)
        case .price:
            PriceStepView(check: check, onBack: back, onClose: close, onNext: { go(.whatToCheck) })
        case .whatToCheck:
            WhatToCheckStepView(check: check, onBack: back, onClose: close, onSave: saveForViewing)
        case .vin:
            VINStepView(check: $check, onBack: back, onClose: close, onNext: { go(.walkAround) })
        case .walkAround:
            WalkAroundStepView(check: $check, onBack: back, onClose: close, onNext: { go(.checking) })
        case .checking:
            CheckingView(check: check, service: service, onClose: close, onDone: finish)
        case .report:
            ReportView(check: check, onDone: { leave(message: nil) })
        }
    }

    private func go(_ next: CheckStep) {
        movingForward = next > step
        withAnimation(.snappy(duration: 0.32)) { step = next }
    }

    private func back() {
        guard let previous = step.previous else { return }
        go(previous)
    }

    /// Prices the listing, then shows the Price step. On a failure the Details step stays put.
    private func confirmDetails() {
        isWorking = true
        Task {
            do {
                check.precheck = try await service.precheck(for: check.listing)
                isWorking = false
                go(.price)
            } catch {
                isWorking = false
                if !(error is CancellationError) { precheckError = AppraisalError(error) }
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
    private func close() {
        guard !check.listing.title.isEmpty else { return leave(message: nil) }
        check.step = step == .checking ? .walkAround : step
        store.save(check)
        leave(message: "Saved to your checks.")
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
