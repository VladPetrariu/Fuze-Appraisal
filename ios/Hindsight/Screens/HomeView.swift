import SwiftUI

/// Past checks, or one button to start the first one.
struct HomeView: View {
    @Environment(CheckStore.self) private var store
    @Environment(Session.self) private var session
    @State private var activeCheck: CarCheck?
    @State private var showingAccount = false
    @State private var toast: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            if store.checks.isEmpty {
                EmptyHome()
            } else {
                ScrollView {
                    LazyVStack(spacing: 0) {
                        SectionDivider()
                        ForEach(store.checks) { check in
                            Button { activeCheck = check } label: { HomeRow(check: check) }
                                .buttonStyle(PressableStyle())
                            SectionDivider()
                        }
                    }
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .overlay(alignment: .bottom) {
            if let toast {
                SavedToast(text: toast)
                    .padding(.bottom, 12)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .pinnedAction {
            PrimaryButton(title: "Check a car", systemImage: "plus") { activeCheck = CarCheck() }
        }
        .fullScreenCover(item: $activeCheck) { check in
            CheckFlowView(check: check, onFinish: show)
                .environment(store)
                .environment(session)
        }
        .sheet(isPresented: $showingAccount) {
            AccountSheet()
                .environment(store)
                .environment(session)
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Spacer()
                Button { showingAccount = true } label: {
                    Image(systemName: "person")
                        .font(.system(size: 18))
                        .frame(width: 44, height: 44)
                        .overlay { Circle().strokeBorder(Theme.track) }
                }
                .foregroundStyle(Theme.textPrimary)
                .accessibilityLabel("Account")
            }
            .padding(.horizontal, 12)
            Text("Your checks")
                .font(Theme.largeTitle)
                .foregroundStyle(Theme.textPrimary)
                .padding(.horizontal, Theme.margin)
                .padding(.top, 2)
                .padding(.bottom, 20)
                .accessibilityAddTraits(.isHeader)
        }
    }

    private func show(_ message: String?) {
        guard let message else { return }
        withAnimation(.spring(duration: 0.35)) { toast = message }
        Task {
            try? await Task.sleep(for: .seconds(3.5))
            withAnimation(.easeOut(duration: 0.3)) { toast = nil }
        }
    }
}

/// One check on Home: the car, where it stands, a price and a small price bar.
private struct HomeRow: View {
    let check: CarCheck

    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 12) {
                CarThumbnail(size: 52)
                VStack(alignment: .leading, spacing: 4) {
                    Text(check.listing.title)
                        .font(.headline)
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    status
                }
                Spacer(minLength: 8)
                if let price {
                    VStack(alignment: .trailing, spacing: 0) {
                        Text(Format.dollars(price.value))
                            .font(Theme.serif(24, relativeTo: .title2))
                            .monospacedDigit()
                            .foregroundStyle(Theme.textPrimary)
                        Text(price.caption).font(.footnote).foregroundStyle(Theme.textSecondary)
                    }
                }
            }
            if let precheck = check.precheck, let asking = check.listing.askingPrice {
                PriceBar(range: precheck.range, asking: asking, offer: check.report?.offer, size: .small)
            }
        }
        .padding(.horizontal, Theme.margin)
        .padding(.vertical, 18)
        .contentShape(Rectangle())
    }

    private var price: (value: Int, caption: String)? {
        if let offer = check.report?.offer { return (offer, "offer") }
        if let asking = check.listing.askingPrice { return (asking, "asking") }
        return nil
    }

    @ViewBuilder
    private var status: some View {
        if let report = check.report {
            if report.redFlag != nil {
                Chip(text: "Red flag", symbol: "exclamationmark.triangle", tone: .bad)
            } else if let precheck = check.precheck, let asking = check.listing.askingPrice {
                VerdictChip(verdict: precheck.verdict(for: asking))
            }
        } else {
            VStack(alignment: .leading, spacing: 2) {
                Text(check.step >= .vin ? "Ready for the viewing" : "In progress")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.accentText)
                Text("\(min(check.step.rawValue - 1, 6)) of 6 steps")
                    .font(.footnote)
                    .foregroundStyle(Theme.textSecondary)
            }
        }
    }
}

private struct EmptyHome: View {
    var body: some View {
        VStack(spacing: 0) {
            Spacer()
            GhostStack()
            Text("Check your first car")
                .font(Theme.serif(26, relativeTo: .title1))
                .foregroundStyle(Theme.textPrimary)
                .padding(.top, 28)
            Text("Screenshot an ad to see if the price is fair and what to check before you go.")
                .font(.body)
                .foregroundStyle(Theme.textSecondary)
                .multilineTextAlignment(.center)
                .padding(.top, 10)
            Spacer()
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 36)
    }
}

/// Account and the prototype's demo switches.
private struct AccountSheet: View {
    @Environment(Session.self) private var session
    @Environment(CheckStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @AppStorage("demoRedFlag") private var demoRedFlag = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Toggle("Next report shows a red flag", isOn: $demoRedFlag)
                    Button("Show the sample checks") { store.loadSamples(); dismiss() }
                    Button("Remove all checks", role: .destructive) { store.removeAll(); dismiss() }
                } header: {
                    Text("Prototype")
                } footer: {
                    Text("Every answer is a sample until the backend is connected.")
                }
                Section {
                    Button("Sign out", role: .destructive) { session.signOut(); dismiss() }
                }
            }
            .navigationTitle("Account")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
        .presentationDetents([.medium, .large])
    }
}

#Preview {
    HomeView()
        .environment(Session())
        .environment(CheckStore(fileName: "preview.json"))
}
