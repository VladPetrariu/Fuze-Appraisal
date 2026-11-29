import SwiftUI

/// Step 2: confirm what the app read, or type it in. Each row edits in place.
struct DetailsStepView: View {
    @Binding var listing: ListingDetails
    let isWorking: Bool
    let error: AppraisalError?
    let onBack: () -> Void
    let onClose: () -> Void
    let onConfirm: () -> Void
    let onSignIn: () -> Void
    let onAcknowledge: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 2, onBack: onBack, onClose: onClose)
            ScrollViewReader { scroll in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        StepTitle(
                            title: "Is this right?",
                            subtitle: listing.make.isEmpty ? "Type what the ad says." : "Check each row against the ad. Tap a row to fix it."
                        )
                        VStack(spacing: 0) {
                            SectionDivider()
                            FieldRow(label: "Year", text: number(\.year), prompt: "2014", keyboard: .numberPad)
                            FieldRow(label: "Make", text: $listing.make, prompt: "Ford")
                            FieldRow(label: "Model", text: $listing.model, prompt: "Focus")
                            FieldRow(label: "Trim", text: $listing.trim, prompt: "SE")
                            FieldRow(label: "Kilometres", text: number(\.kilometres, format: Format.number), prompt: "128,000", keyboard: .numberPad)
                            FieldRow(label: "Asking", text: number(\.askingPrice, format: Format.dollars), prompt: "$8,400", keyboard: .numberPad)
                            SellerRow(seller: $listing.seller)
                            FieldRow(label: "Where", text: $listing.location, prompt: "Kelowna, BC", showsDivider: false)
                        }
                        .padding(.top, 24)

                        Label("Read on the way in. The server doesn't keep it.", systemImage: "lock")
                            .font(.footnote)
                            .foregroundStyle(Theme.textSecondary)
                            .padding(.top, 16)
                        if let error {
                            ErrorBox(error: error)
                                .padding(.top, 16)
                                .id("precheck-error")
                        }
                    }
                    .padding(.horizontal, Theme.margin)
                    .padding(.bottom, 24)
                }
                .scrollDismissesKeyboard(.interactively)
                .onChange(of: error) {
                    if error != nil {
                        withAnimation { scroll.scrollTo("precheck-error", anchor: .bottom) }
                    }
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .pinnedAction {
            if let error {
                AppraisalRecoveryButtons(
                    error: error, onRetry: onConfirm, onSignIn: onSignIn, onAcknowledge: onAcknowledge
                )
            } else {
                PrimaryButton(title: isWorking ? "Checking the price" : "Looks right", isBusy: isWorking, action: onConfirm)
                    .disabled(!listing.isComplete)
                    .opacity(listing.isComplete ? 1 : 0.5)
            }
        }
    }

    /// A text binding for a whole-number field, shown formatted and stored as digits.
    private func number(_ keyPath: WritableKeyPath<ListingDetails, Int?>, format: @escaping (Int) -> String = { String($0) }) -> Binding<String> {
        Binding(
            get: { listing[keyPath: keyPath].map(format) ?? "" },
            set: { listing[keyPath: keyPath] = Int($0.filter(\.isNumber)) }
        )
    }
}

private struct FieldRow: View {
    let label: String
    @Binding var text: String
    var prompt = ""
    var keyboard: UIKeyboardType = .default
    var showsDivider = true

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Text(label)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 96, alignment: .leading)
                TextField(label, text: $text, prompt: Text(prompt))
                    .font(.headline)
                    .monospacedDigit()
                    .foregroundStyle(Theme.textPrimary)
                    .keyboardType(keyboard)
                    .autocorrectionDisabled()
            }
            .padding(.vertical, 16)
            if showsDivider { RowDivider() }
        }
    }
}

private struct SellerRow: View {
    @Binding var seller: String

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Text("Seller")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 96, alignment: .leading)
                Menu {
                    Picker("Seller", selection: $seller) {
                        Text("Private").tag("Private")
                        Text("Dealer").tag("Dealer")
                    }
                } label: {
                    HStack {
                        Text(seller).font(.headline).foregroundStyle(Theme.textPrimary)
                        Spacer()
                        Image(systemName: "chevron.up.chevron.down").font(.footnote).foregroundStyle(Theme.textSecondary)
                    }
                }
            }
            .padding(.vertical, 16)
            RowDivider()
        }
    }
}
