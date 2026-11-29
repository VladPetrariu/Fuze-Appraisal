import SwiftUI

/// Step 4: what owners of this model complain about, recalls, and questions for the seller.
/// Saving here ends the at-home part; the check waits on Home for the viewing.
struct WhatToCheckStepView: View {
    let check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onSave: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 4, onBack: onBack, onClose: onClose)
            ScrollView {
                if let precheck = check.precheck {
                    content(precheck)
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .pinnedAction { PrimaryButton(title: "Save for the viewing", action: onSave) }
    }

    private func content(_ precheck: Precheck) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            StepTitle(title: "What to check", subtitle: check.listing.title)

            if let complaints = precheck.complaints {
                Text(Format.number(complaints.total))
                    .font(Theme.serif(48, relativeTo: .largeTitle))
                    .monospacedDigit()
                    .foregroundStyle(Theme.textPrimary)
                    .padding(.top, 22)
                Text("owner complaints about the \(check.listing.shortTitle). \(Format.number(complaints.topAreaCount)) are about the \(complaints.topArea).")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                ShareBar(fraction: Double(complaints.topAreaCount) / Double(max(complaints.total, 1)))
                    .padding(.top, 10)
                SectionDivider().padding(.top, 24)
                if !precheck.testDrive.isEmpty {
                    SectionTitle(text: "On the test drive")
                    ForEach(Array(precheck.testDrive.enumerated()), id: \.offset) { index, item in
                        ListRow(symbol: index == 0 ? "steeringwheel" : "clock", text: item, showsDivider: index < precheck.testDrive.count - 1)
                    }
                }
            } else {
                InfoBox(
                    title: "No complaint records found for the \(check.listing.title)",
                    text: "That can mean missing records, not a perfect \(check.listing.isTruck ? "truck" : "car"). Use the standard checks below."
                )
                .padding(.top, 22)
                SectionTitle(text: "Standard checks")
                ForEach(Array(precheck.standardChecks.enumerated()), id: \.element.id) { index, item in
                    ListRow(symbol: item.symbol, text: item.title, detail: item.detail, showsDivider: index < precheck.standardChecks.count - 1)
                }
            }

            if precheck.recalls > 0 {
                SectionTitle(text: "Recalls")
                ListRow(symbol: "wrench.and.screwdriver", text: "\(Format.count(precheck.recalls, "recall")). Ask for proof the work was done.", tone: .warning, showsDivider: false)
            }

            if !precheck.questions.isEmpty {
                SectionTitle(text: "Ask the seller")
                ForEach(Array(precheck.questions.enumerated()), id: \.offset) { index, question in
                    ListRow(symbol: "bubble.left", text: question, showsDivider: index < precheck.questions.count - 1)
                }
            }
        }
        .padding(.horizontal, Theme.margin)
        .padding(.bottom, 24)
    }
}

/// How much of the complaints one area accounts for.
private struct ShareBar: View {
    let fraction: Double

    var body: some View {
        GeometryReader { geometry in
            ZStack(alignment: .leading) {
                Capsule().fill(Theme.rowSeparator)
                Capsule().fill(Theme.accentFill).frame(width: geometry.size.width * min(max(fraction, 0), 1))
            }
        }
        .frame(height: 6)
        .accessibilityHidden(true)
    }
}
