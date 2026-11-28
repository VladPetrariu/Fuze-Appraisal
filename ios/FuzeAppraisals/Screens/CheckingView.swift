import SwiftUI

/// The wait while the report is made. Each line names the old data being used, so the wait
/// tells the story: these records were made for something else, and now they help the buyer.
struct CheckingView: View {
    let check: CarCheck
    let service: any AppraisalService
    let onClose: () -> Void
    let onDone: (Report) -> Void

    @State private var completed = 0
    @State private var attempt = 0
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

            Spacer()
            GhostStack(scale: 0.5).padding(.bottom, 28)
            Text("Checking your car").font(Theme.stepTitle).foregroundStyle(Theme.textPrimary)
            Text(check.listing.title).font(.subheadline).foregroundStyle(Theme.textSecondary).padding(.top, 6)

            VStack(alignment: .leading, spacing: 16) {
                ForEach(lines.indices, id: \.self) { line($0) }
            }
            .padding(.top, 28)

            Spacer()
            Text("Usually under a minute.")
                .font(.footnote)
                .foregroundStyle(Theme.textSecondary)
                .frame(maxWidth: .infinity)
                .padding(.bottom, 8)
        }
        .padding(.horizontal, 32)
        .background(Theme.background.ignoresSafeArea())
        .task(id: attempt) { await run() }
        .sensoryFeedback(.impact(weight: .light), trigger: completed)
        .failureAlert("Couldn't finish the report", error: $error) {
            Button("Close and save", action: onClose)
            Button("Try again") {
                completed = 0
                attempt += 1
            }
        }
    }

    /// Each line reads "Checking…" while it runs and "Checked" once it's done.
    private struct Line {
        let doing: String
        let done: String
    }

    private var lines: [Line] {
        let precheck = check.precheck
        let recalls = precheck?.recalls ?? 0
        let ads = Format.number(precheck?.comparableCount ?? 0)
        let complaints: Line = precheck?.complaints.map {
            Line(doing: "Sorting \(Format.number($0.total)) owner complaints", done: "Sorted \(Format.number($0.total)) owner complaints")
        } ?? Line(doing: "Searching the complaint records", done: "Searched the complaint records")
        return [
            Line(doing: "Decoding the VIN", done: "Decoded the VIN"),
            complaints,
            Line(doing: "Checking \(recalls) recalls", done: "Checked \(recalls) recalls"),
            Line(doing: "Grading \(check.photosTaken) photos", done: "Graded \(check.photosTaken) photos"),
            Line(doing: "Comparing \(ads) past ads", done: "Compared \(ads) past ads"),
            Line(doing: "Writing your report", done: "Wrote your report"),
        ]
    }

    private func text(for index: Int) -> String {
        if index < completed { return lines[index].done }
        if index == completed { return lines[index].doing + "…" }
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
                } else if index == completed {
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

    /// Ticks the lines off while the report is made; the last line waits for the real answer.
    /// On a failure the screen stays put and the alert offers to try again.
    private func run() async {
        async let report = service.appraise(check, photos: PhotoStore.allData(checkID: check.id))
        for index in 0..<(lines.count - 1) {
            try? await Task.sleep(for: .milliseconds(650))
            withAnimation(.spring(duration: 0.3)) { completed = index + 1 }
        }
        do {
            let result = try await report
            withAnimation(.spring(duration: 0.3)) { completed = lines.count }
            try? await Task.sleep(for: .milliseconds(450))
            onDone(result)
        } catch {
            if !(error is CancellationError) { self.error = AppraisalError(error) }
        }
    }
}
