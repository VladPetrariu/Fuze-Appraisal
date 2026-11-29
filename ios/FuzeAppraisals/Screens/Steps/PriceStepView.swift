import SwiftUI

/// Step 3: where the asking price sits against similar past ads.
struct PriceStepView: View {
    let check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onNext: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 3, onBack: onBack, onClose: onClose)
            ScrollView {
                if let precheck = check.precheck, let asking = check.listing.askingPrice {
                    content(precheck: precheck, asking: asking)
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .pinnedAction { PrimaryButton(title: "Continue", action: onNext) }
    }

    private func content(precheck: Precheck, asking: Int) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            StepTitle(title: "How's the price?", subtitle: "\(check.listing.title) · \(Format.km(check.listing.kilometres ?? 0))")
            VerdictChip(verdict: precheck.verdict(for: asking), large: true).padding(.top, 24)
            Text("Asking").font(.subheadline).foregroundStyle(Theme.textSecondary).padding(.top, 18)
            Text(Format.dollars(asking))
                .font(Theme.bigNumber)
                .monospacedDigit()
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
            PriceBar(range: precheck.range, asking: asking).padding(.top, 14)
            if precheck.isThin {
                InfoBox(text: "Only \(Format.count(precheck.comparableCount, "similar past ad")), so the range is wide. Lean on the test drive.")
                    .padding(.top, 16)
            } else {
                Text("Compared with \(Format.count(precheck.comparableCount, "similar past ad")).")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                    .padding(.top, 12)
            }
            if !precheck.pastAds.isEmpty {
                SectionDivider().padding(.top, 24)
                SectionTitle(text: "Similar past ads")
                VStack(spacing: 8) {
                    ForEach(precheck.pastAds) { GhostCard(ad: $0) }
                }
                .padding(.top, 10)
            }
        }
        .padding(.horizontal, Theme.margin)
        .padding(.bottom, 24)
    }
}
