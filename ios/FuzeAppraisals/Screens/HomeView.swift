import SwiftUI

/// Past checks, or one button to start the first one.
struct HomeView: View {
    @Environment(CheckStore.self) private var store
    @Environment(Session.self) private var session
    @State private var activeCheck: CarCheck?
    @State private var pendingDelete: CarCheck?
    @State private var confirmedDeleteID: UUID?
    @State private var showingDeleteError = false
    @State private var showingAccount = false
    @State private var toast: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            if store.checks.isEmpty {
                EmptyHome()
            } else {
                List(store.checks) { check in
                    VStack(spacing: 0) {
                        if check.id == store.checks.first?.id {
                            SectionDivider()
                        }
                        Button { activeCheck = check } label: { HomeRow(check: check) }
                            .buttonStyle(PressableStyle())
                        SectionDivider()
                    }
                    .listRowInsets(EdgeInsets())
                    .listRowSeparator(.hidden)
                    .listRowBackground(Theme.background)
                    .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                        // Keep the row in place while the confirmation is open.
                        Button("Delete", systemImage: "trash") {
                            pendingDelete = check
                        }
                        .tint(Theme.badText)
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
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
        .confirmationDialog(
            "Delete this check?", isPresented: deleteConfirmationPresented,
            titleVisibility: .visible, presenting: pendingDelete
        ) { check in
            Button("Delete", role: .destructive) { confirmedDeleteID = check.id }
            Button("Cancel", role: .cancel) { pendingDelete = nil }
        } message: { check in
            let title = check.listing.title.trimmingCharacters(in: .whitespacesAndNewlines)
            let subject = title.isEmpty ? "this check" : "the \(title)"
            Text("The report and photos for \(subject) will be removed from this phone. This can't be undone.")
        }
        // Update the List separately from the confirmation dialog’s dismissal.
        .task(id: confirmedDeleteID) {
            guard let id = confirmedDeleteID else { return }
            delete(id: id)
            confirmedDeleteID = nil
        }
        .alert("Couldn't delete the check", isPresented: $showingDeleteError) {
            Button("OK", role: .cancel) {}
        } message: {
            Text("Your check is still saved. Try deleting it again.")
        }
    }

    private var deleteConfirmationPresented: Binding<Bool> {
        Binding(
            get: { pendingDelete != nil },
            set: { if !$0 { pendingDelete = nil } }
        )
    }

    private func delete(id: UUID) {
        do {
            try withAnimation { try store.delete(id: id) }
        } catch {
            showingDeleteError = true
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Spacer()
                Button { showingAccount = true } label: {
                    Image(systemName: "person")
                        .font(.system(size: 17, weight: .medium))
                        .frame(width: 44, height: 44)
                        .background(Theme.fill, in: Circle())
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

    @State private var thumbnail: UIImage?
    private static let thumbnails: NSCache<NSString, UIImage> = {
        let cache = NSCache<NSString, UIImage>()
        cache.countLimit = 100
        return cache
    }()

    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 12) {
                CarThumbnail(size: 52, image: thumbnail)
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
                            .font(Theme.display(24, relativeTo: .title2))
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
        .task(id: thumbnailKey) { await loadThumbnail() }
    }

    /// Changes when the check moves on a step or takes photos, so a thumbnail saved on the listing
    /// step or a new front photo shows up.
    private var thumbnailKey: String { "\(check.id.uuidString)-\(check.step.rawValue)-\(check.photosTaken)" }

    private func loadThumbnail() async {
        let key = thumbnailKey as NSString
        if let cached = Self.thumbnails.object(forKey: key) {
            thumbnail = cached
            return
        }

        let check = check
        let image = await Task.detached(priority: .utility) {
            CheckThumbnail.image(for: check, side: 156)
        }.value
        if let image { Self.thumbnails.setObject(image, forKey: key) }
        if !Task.isCancelled { thumbnail = image }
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
                .font(Theme.display(26, relativeTo: .title1))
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

/// Account: where the answers come from, the demo switches and sign out.
private struct AccountSheet: View {
    @Environment(Session.self) private var session
    @Environment(CheckStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @AppStorage("demoRedFlag") private var demoRedFlag = false
    @AppStorage("demoFailure") private var demoFailure = "none"
    @AppStorage("serviceMode") private var serviceMode: ServiceMode = .sample
    @AppStorage("serverURL") private var serverURL = ""
    @State private var showingDeleteError = false
    @State private var connection: ConnectionTest?
    @State private var connectionTask: Task<Void, Never>?
    /// Whether the backend's session token is on this iPhone, checked when Account opens.
    @State private var hasSessionToken = Keychain.load() != nil

    private enum ConnectionTest: Equatable {
        case testing, connected
        case failed(String)
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Picker("Answers from", selection: $serviceMode) {
                        ForEach(ServiceMode.allCases) { Text($0.label).tag($0) }
                    }
                    if serviceMode == .live {
                        TextField("Server address", text: $serverURL, prompt: Text("https://"))
                            .keyboardType(.URL)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                        Button(action: testConnection) {
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text("Test connection")
                                    Spacer()
                                    if connection == .testing { ProgressView() }
                                }
                                connectionResult
                            }
                        }
                        .disabled(connection == .testing || serverURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                } footer: {
                    Text(serviceFooter)
                }
                Section {
                    Toggle("Next report shows a red flag", isOn: $demoRedFlag)
                    Picker("Answers fail with", selection: $demoFailure) {
                        Text("None").tag("none")
                        Text("Unreadable screenshot").tag("unreadable")
                        Text("No connection").tag("offline")
                        Text("Timed out").tag("timedOut")
                        Text("Signed out").tag("unauthorized")
                        Text("Daily limit").tag("rateLimited")
                        Text("Server error").tag("server")
                    }
                    Button("Show the sample checks") { store.loadSamples(); dismiss() }
                    Button("Remove all checks", role: .destructive) {
                        do {
                            try store.removeAll()
                            dismiss()
                        } catch {
                            showingDeleteError = true
                        }
                    }
                } header: {
                    Text("Demo")
                } footer: {
                    Text("The red flag and failure settings only change Sample data answers.")
                }
                Section {
                    Button("Sign out", role: .destructive) { session.signOut(); dismiss() }
                }
            }
            .alert("Couldn't remove checks", isPresented: $showingDeleteError) {
                Button("OK", role: .cancel) {}
            } message: {
                Text("Your checks are still saved. Try removing them again.")
            }
            .navigationTitle("Account")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
            .onChange(of: serverURL) { resetConnection() }
            .onChange(of: serviceMode) { resetConnection() }
            .onDisappear {
                connectionTask?.cancel()
                // Live server needs a session token: without one, closing Account asks to sign in.
                session.signOutIfLiveServerHasNoToken()
            }
        }
        .presentationDetents([.medium, .large])
    }

    private var serviceFooter: String {
        if serviceMode == .offlineDemo {
            return "Replays the demo car's saved results. Works with no internet. Currently uses sample Ford Focus results."
        }
        let footer = "Sample data works offline. Live server sends your screenshot and photos to the backend, which doesn't keep them."
        return hasSessionToken ? footer : footer + " Switching to Live server asks you to sign in again."
    }

    @ViewBuilder
    private var connectionResult: some View {
        switch connection {
        case .connected:
            resultLine("Connected", symbol: "checkmark", color: Theme.goodText)
        case .failed(let problem):
            resultLine(problem, symbol: "xmark", color: Theme.badText)
        case .testing, nil:
            EmptyView()
        }
    }

    /// An icon and a word, kept together (a Label in a List row puts its icon in a wide column).
    private func resultLine(_ text: String, symbol: String, color: Color) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Image(systemName: symbol).font(.footnote.weight(.semibold))
            Text(text)
        }
        .font(.subheadline)
        .foregroundStyle(color)
    }

    /// GET /health at the typed address; the answer shows under the button.
    private func testConnection() {
        connectionTask?.cancel()
        connection = .testing
        let service = BackendAppraisalService(address: serverURL)
        connectionTask = Task {
            do {
                try await service.checkHealth()
                guard !Task.isCancelled else { return }
                connection = .connected
            } catch {
                guard !Task.isCancelled, !(error is CancellationError) else { return }
                connection = .failed(AppraisalError(error).plainDescription)
            }
        }
    }

    /// A result only stands for the address and mode it was tested with.
    private func resetConnection() {
        connectionTask?.cancel()
        connection = nil
    }
}

#Preview {
    HomeView()
        .environment(Session())
        .environment(CheckStore(fileName: "preview.json"))
}
