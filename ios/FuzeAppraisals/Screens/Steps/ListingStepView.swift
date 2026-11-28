import PhotosUI
import SwiftUI

/// Step 1: a screenshot of the ad, or type the details.
struct ListingStepView: View {
    let service: any AppraisalService
    let onClose: () -> Void
    let onRead: (ListingDetails) -> Void
    let onTypeInstead: () -> Void

    @State private var showingPicker = false
    @State private var selection: PhotosPickerItem?
    @State private var screenshot: UIImage?
    @State private var screenshotData: Data?
    @State private var isReading = false
    @State private var error: AppraisalError?

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 1, showsBack: false, onBack: {}, onClose: onClose)
            VStack(alignment: .leading, spacing: 0) {
                StepTitle(
                    title: "Start with the listing",
                    subtitle: "Screenshot the ad on Marketplace or Craigslist. The app reads the car, price and kilometres from it."
                )
                Button { showingPicker = true } label: { dropArea }
                    .buttonStyle(PressableStyle())
                    .padding(.top, 28)
                    .accessibilityLabel(screenshot == nil ? "Add a screenshot of the ad" : "Choose a different screenshot")
                Button("Type the details instead", action: onTypeInstead)
                    .font(.headline)
                    .foregroundStyle(Theme.accentText)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .padding(.top, 12)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Theme.margin)
        }
        .background(Theme.background.ignoresSafeArea())
        .photosPicker(isPresented: $showingPicker, selection: $selection, matching: .images)
        .onChange(of: selection) { _, item in
            Task { await load(item) }
        }
        .pinnedAction {
            if screenshot == nil {
                PrimaryButton(title: "Choose screenshot") { showingPicker = true }
            } else {
                PrimaryButton(title: isReading ? "Reading the ad" : "Continue", isBusy: isReading) {
                    Task { await read() }
                }
            }
        }
        .failureAlert("Couldn't read the ad", error: $error)
    }

    private var dropArea: some View {
        ZStack {
            if let screenshot {
                Image(uiImage: screenshot)
                    .resizable()
                    .scaledToFit()
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .padding(16)
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "photo.on.rectangle")
                        .font(.system(size: 26))
                        .foregroundStyle(Theme.accentText)
                        .frame(width: 64, height: 64)
                        .background(Theme.background, in: Circle())
                        .overlay { Circle().strokeBorder(Theme.track) }
                    Text("Add a screenshot of the ad").font(.headline).foregroundStyle(Theme.textPrimary)
                    Text("From your photos").font(.subheadline).foregroundStyle(Theme.textSecondary)
                }
            }
        }
        .frame(maxWidth: .infinity)
        .frame(height: 320)
        .background(Theme.surfaceSubtle, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 18, style: .continuous)
                .strokeBorder(Theme.ghostOutline, style: StrokeStyle(lineWidth: 1.5, dash: [6, 5]))
        }
    }

    private func load(_ item: PhotosPickerItem?) async {
        guard let data = try? await item?.loadTransferable(type: Data.self), let image = UIImage(data: data) else { return }
        screenshotData = data
        screenshot = image
    }

    /// Reads the ad, then shows the Details step. On a failure the screenshot stays on screen.
    private func read() async {
        isReading = true
        do {
            let details = try await service.readListing(screenshot: screenshotData ?? Data())
            isReading = false
            onRead(details)
        } catch {
            isReading = false
            if !(error is CancellationError) { self.error = AppraisalError(error) }
        }
    }
}
