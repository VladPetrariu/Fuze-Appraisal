import SwiftUI

/// Step 5, at the car: scan the VIN.
///
/// On a phone, VisionKit's DataScannerViewController reads the VIN through the windshield (see
/// `VINScanner`). The Simulator has no camera, so there the step pretends the camera found a demo VIN
/// after a moment. On a phone that can't scan, or with camera access off, the person types the VIN.
/// The checks on it are real either way: the check digit, and whether the VIN's year and maker match
/// the ad.
struct VINStepView: View {
    @Binding var check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onNext: () -> Void

    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var scenePhase

    @State private var foundVIN: String?
    @State private var typing = false
    @State private var typedVIN = ""
    /// Nil until the step knows whether the camera can run, and always nil in the Simulator.
    @State private var camera: VINScanner.Availability?
    @State private var scannerFrame: CGRect = .zero
    @State private var scanFrameRect: CGRect = .zero

    private static let isSimulator: Bool = {
        #if targetEnvironment(simulator)
        true
        #else
        false
        #endif
    }()

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 5, onCamera: true, onBack: onBack, onClose: onClose)
            Spacer(minLength: 16)
            scanFrame
            Spacer(minLength: 16)
            sheet
        }
        .background { cameraBackground }
        .task {
            if let vin = check.vin {
                foundVIN = vin
            }
            if Self.isSimulator {
                guard foundVIN == nil else { return }
                try? await Task.sleep(for: .seconds(1.4))
                if foundVIN == nil {
                    withAnimation(.spring(duration: 0.35)) { foundVIN = MockData.demoVIN }
                }
            } else {
                camera = await VINScanner.availability()
            }
        }
        // Coming back from Settings with the camera turned on.
        .onChange(of: scenePhase) { _, phase in
            guard phase == .active, camera == .blocked else { return }
            Task { camera = await VINScanner.availability() }
        }
        .sensoryFeedback(.success, trigger: foundVIN)
        .alert("Type the VIN", isPresented: $typing) {
            TextField("17 characters", text: $typedVIN)
                .textInputAutocapitalization(.characters)
                .autocorrectionDisabled()
            Button("Use this VIN") {
                withAnimation { foundVIN = VINValidator.normalized(typedVIN) }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("It's on the dashboard at the bottom of the windshield, and on the driver's door frame.")
        }
    }

    // MARK: - Camera

    @ViewBuilder
    private var cameraBackground: some View {
        ZStack {
            Theme.camera
            if camera == .ready {
                VINScanner(
                    isScanning: isScanning,
                    regionOfInterest: regionOfInterest,
                    onVIN: accept,
                    onUnavailable: { camera = VINScanner.problem }
                )
                .accessibilityHidden(true)
            }
        }
        .ignoresSafeArea()
        .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { scannerFrame = $0 }
    }

    private var cameraIsOff: Bool {
        camera == .unsupported || camera == .blocked
    }

    /// Keeps reading until there's a VIN that passes, so a typed VIN that doesn't add up can be
    /// scanned again. Paused while the typing alert is up.
    private var isScanning: Bool {
        !typing && !(foundVIN.map(VINValidator.isValid) ?? false)
    }

    /// The scan frame with a little room around it, in the scanner's coordinates, so text elsewhere
    /// in view (stickers, the plate on a car behind) is ignored.
    private var regionOfInterest: CGRect? {
        guard !scannerFrame.isEmpty, !scanFrameRect.isEmpty else { return nil }
        let region = scanFrameRect
            .offsetBy(dx: -scannerFrame.minX, dy: -scannerFrame.minY)
            .insetBy(dx: -16, dy: -24)
            .intersection(CGRect(origin: .zero, size: scannerFrame.size))
        return region.isNull || region.isEmpty ? nil : region
    }

    private func accept(_ vin: String) {
        withAnimation(.spring(duration: 0.35)) { foundVIN = vin }
        AccessibilityNotification.Announcement("VIN found").post()
    }

    // MARK: - Scan frame

    private var scanFrame: some View {
        VStack(spacing: 18) {
            ZStack {
                ScanCorners()
                    .stroke(foundVIN == nil ? Theme.onCamera : Color(hex: 0x6FD49B), style: StrokeStyle(lineWidth: 4, lineCap: .round))
                // Empty while looking, so the camera shows the VIN through the frame.
                if let vin = foundVIN {
                    Text(vin)
                        .font(.system(size: 20, design: .monospaced))
                        .tracking(1.5)
                        .foregroundStyle(Theme.onCamera)
                        .lineLimit(1)
                        .minimumScaleFactor(0.6)
                        .padding(.horizontal, 12)
                        .frame(maxWidth: .infinity, minHeight: 36)
                        .background(Theme.cameraPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .padding(.horizontal, 22)
                        .transition(.opacity)
                }
            }
            .frame(width: 310, height: 96)
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { scanFrameRect = $0 }

            // The hint and the badge swap in the same spot.
            ZStack {
                if foundVIN != nil {
                    Label("VIN found", systemImage: "checkmark")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Color(hex: 0x12703F))
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(Color.white, in: Capsule())
                        .transition(.scale.combined(with: .opacity))
                } else if !cameraIsOff {
                    Text("Point at the VIN")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Theme.onCamera)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(Theme.cameraPanel, in: Capsule())
                        .transition(.opacity)
                }
            }
        }
    }

    // MARK: - Sheet

    private var sheet: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Scan the VIN").font(Theme.sheetTitle).foregroundStyle(Theme.textPrimary)
            Text("Bottom of the windshield, driver's side.")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
                .padding(.top, 6)
            VStack(spacing: 0) {
                if let vin = foundVIN {
                    CheckRow(item: digitCheck(vin))
                    CheckRow(item: adCheck(vin), showsDivider: false)
                } else if cameraIsOff {
                    cameraOffRow
                } else {
                    HStack(spacing: 12) {
                        ProgressView()
                        Text("Looking for the VIN").font(.body).foregroundStyle(Theme.textSecondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 22)
                }
            }
            .padding(.top, 10)
            PrimaryButton(title: "Continue") {
                check.vin = foundVIN
                onNext()
            }
            .disabled(foundVIN == nil)
            .opacity(foundVIN == nil ? 0.5 : 1)
            .padding(.top, 14)
            Button("Type it instead") {
                typedVIN = foundVIN ?? ""
                typing = true
            }
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Theme.accentText)
            .frame(maxWidth: .infinity, minHeight: 44)
        }
        .padding(.horizontal, Theme.margin)
        .padding(.top, 24)
        .background {
            UnevenRoundedRectangle(topLeadingRadius: Theme.sheetRadius, topTrailingRadius: Theme.sheetRadius, style: .continuous)
                .fill(Theme.background)
                .ignoresSafeArea(edges: .bottom)
        }
    }

    /// No camera: say so, and offer Settings when turning camera access on would fix it.
    private var cameraOffRow: some View {
        HStack(alignment: .top, spacing: 12) {
            IconCircle(symbol: "video.slash", size: 30)
            VStack(alignment: .leading, spacing: 0) {
                Text("Camera not available. Type the VIN instead.")
                    .font(.body)
                    .foregroundStyle(Theme.textPrimary)
                    .padding(.top, 4)
                if camera == .blocked, let settings = URL(string: UIApplication.openSettingsURLString) {
                    Button("Open Settings") { openURL(settings) }
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Theme.accentText)
                        .frame(minHeight: 44)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 12)
    }

    // MARK: - Checks

    private func digitCheck(_ vin: String) -> CheckItem {
        VINValidator.isValid(vin)
            ? CheckItem(state: .passed, title: "Check digit is valid")
            : CheckItem(state: .failed, title: "This VIN doesn't add up", detail: "Scan it again or type it")
    }

    private func adCheck(_ vin: String) -> CheckItem {
        let year = VINValidator.modelYear(vin)
        let make = VINValidator.make(vin)
        let yearMatches = year == nil || year == check.listing.year
        let makeMatches = make == nil || make?.caseInsensitiveCompare(check.listing.make) == .orderedSame
        if yearMatches && makeMatches {
            return CheckItem(state: .passed, title: "Matches the ad", detail: check.listing.title)
        }
        let says = [year.map(String.init), make].compactMap { $0 }.joined(separator: " ")
        return CheckItem(state: .failed, title: "Doesn't match the ad", detail: "The VIN says \(says)")
    }
}
