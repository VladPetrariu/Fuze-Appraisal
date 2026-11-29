import SwiftUI

/// The wait while the report is made. Each line names the old data being used, so the wait
/// tells the story: these records were made for something else, and now they help the buyer.
struct CheckingView: View {
    let check: CarCheck
    let service: any AppraisalService
    let onClose: () -> Void
    let onSignIn: () -> Void
    let onDone: (Report) -> Void

    @State private var completed = 0
    @State private var attempt = 0
    @State private var isTakingLonger = false
    @State private var error: AppraisalError?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Spacer()
                Button(action: onClose) {
                    Image(systemName: "xmark").font(.system(size: 18, weight: .medium)).frame(width: 44, height: 44)
                }
                .foregroundStyle(Theme.textSecondary)
                .accessibilityLabel("Close and save")
            }
            .padding(.trailing, -28)

            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    GhostStack(scale: 0.5).padding(.bottom, 28)
                    Text("Checking your car").font(Theme.stepTitle).foregroundStyle(Theme.textPrimary)
                    Text(check.listing.title).font(.subheadline).foregroundStyle(Theme.textSecondary).padding(.top, 6)
                    VStack(alignment: .leading, spacing: 16) {
                        ForEach(lines.indices, id: \.self) { line($0) }
                    }
                    .padding(.top, 28)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 8)
            }
            if let error {
                ErrorBox(error: error)
                AppraisalRecoveryButtons(
                    error: error, onRetry: retry, onSignIn: onSignIn,
                    onAcknowledge: onClose, onClose: onClose
                )
                .padding(.top, 12)
            } else {
                Text(isTakingLonger ? "Still working. This one is taking longer than usual." : "Usually under a minute.")
                    .font(.footnote)
                    .foregroundStyle(Theme.textSecondary)
                    .frame(maxWidth: .infinity)
            }
        }
        .padding(.horizontal, 32)
        .padding(.bottom, 8)
        .background(Theme.background.ignoresSafeArea())
        .task(id: attempt) { await run() }
        .sensoryFeedback(.impact(weight: .light), trigger: completed)
    }

    /// Each line reads "Checking…" while it runs and "Checked" once it's done.
    private struct Line {
        let doing: String
        let done: String
    }

    private var lines: [Line] {
        let precheck = check.precheck
        let recalls = Format.count(precheck?.recalls ?? 0, "recall")
        let ads = Format.count(precheck?.comparableCount ?? 0, "past ad")
        let complaints: Line = precheck?.complaints.map {
            let count = Format.count($0.total, "owner complaint")
            return Line(doing: "Sorting \(count)", done: "Sorted \(count)")
        } ?? Line(doing: "Searching the complaint records", done: "Searched the complaint records")
        let photos: Line = check.photosTaken > 0
            ? Line(doing: "Grading \(Format.count(check.photosTaken, "photo"))", done: "Graded \(Format.count(check.photosTaken, "photo"))")
            : Line(doing: "Checking for photos", done: "No photos to grade")
        return [
            Line(doing: "Decoding the VIN", done: "Decoded the VIN"),
            complaints,
            Line(doing: "Checking \(recalls)", done: "Checked \(recalls)"),
            photos,
            Line(doing: "Comparing \(ads)", done: "Compared \(ads)"),
            Line(doing: "Writing your report", done: "Wrote your report"),
        ]
    }

    private func text(for index: Int) -> String {
        if index < completed { return lines[index].done }
        if index == completed, error == nil { return lines[index].doing + "…" }
        return lines[index].doing
    }

    @ViewBuilder
    private func line(_ index: Int) -> some View {
        HStack(spacing: 12) {
            Group {
                if index < completed {
                    Image(systemName: "checkmark")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundStyle(Theme.goodText)
                        .frame(width: 22, height: 22)
                        .background(Theme.goodBackground, in: Circle())
                        .transition(.scale(scale: 0.6).combined(with: .opacity))
                } else if index == completed, error == nil {
                    ProgressView().controlSize(.small).tint(Theme.accentFill).frame(width: 22, height: 22)
                } else {
                    Circle().strokeBorder(Theme.ghostOutline, lineWidth: 2).frame(width: 22, height: 22)
                }
            }
            Text(text(for: index))
                .font(index == completed ? .body.weight(.semibold) : .body)
                .monospacedDigit()
                .foregroundStyle(index > completed ? Theme.textSecondary : Theme.textPrimary)
        }
        .accessibilityElement(children: .combine)
    }

    private func retry() {
        completed = 0
        error = nil
        isTakingLonger = false
        attempt += 1
    }

    /// The progress lines have their own cadence. Only the service can finish the report.
    private func run() async {
        let progress = Task { @MainActor in
            for index in 0..<(lines.count - 1) {
                try await Task.sleep(for: .milliseconds(650))
                try Task.checkCancellation()
                withAnimation(.spring(duration: 0.3)) { completed = index + 1 }
            }
        }
        let slowNotice = Task { @MainActor in
            try await Task.sleep(for: .seconds(20))
            try Task.checkCancellation()
            isTakingLonger = true
        }
        defer {
            progress.cancel()
            slowNotice.cancel()
        }

        do {
            let result = try await service.appraise(check, photos: PhotoStore.allData(checkID: check.id))
            slowNotice.cancel()
            try await progress.value
            try Task.checkCancellation()
            withAnimation(.spring(duration: 0.3)) { completed = lines.count }
            try await Task.sleep(for: .milliseconds(450))
            onDone(result)
        } catch {
            if !Task.isCancelled, !(error is CancellationError) {
                self.error = AppraisalError(error)
            }
        }
    }
}
