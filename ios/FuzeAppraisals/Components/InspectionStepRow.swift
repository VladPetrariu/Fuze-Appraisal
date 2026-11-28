import SwiftUI

extension InspectionStep.Source {
    var symbol: String {
        switch self {
        case .model: "person.2"
        case .photos: "camera"
        case .recall: "wrench.and.screwdriver"
        case .standard: "checklist"
        }
    }
}

/// One numbered step in the report's inspection guide: what to do, and why it's on the list.
struct InspectionStepRow: View {
    let number: Int
    let step: InspectionStep
    var showsDivider = true

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .top, spacing: 12) {
                Text("\(number)")
                    .font(.subheadline.weight(.semibold))
                    .monospacedDigit()
                    .foregroundStyle(Theme.accentText)
                    .frame(width: 28, height: 28)
                    .background(Theme.accentSoft, in: Circle())
                VStack(alignment: .leading, spacing: 4) {
                    Text(step.title).font(.headline).foregroundStyle(Theme.textPrimary)
                    if !step.detail.isEmpty {
                        Text(step.detail).font(.subheadline).foregroundStyle(Theme.textPrimary)
                    }
                    Label(step.reason, systemImage: step.source.symbol)
                        .font(.footnote)
                        .monospacedDigit()
                        .foregroundStyle(Theme.textSecondary)
                        .padding(.top, 2)
                }
                .padding(.top, 3)
                Spacer(minLength: 0)
            }
            .padding(.vertical, 14)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Step \(number): \(step.title). \(step.detail) \(step.reason)")
            if showsDivider { RowDivider() }
        }
    }
}
