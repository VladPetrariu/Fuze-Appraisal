import SwiftUI

/// Step 5, at the car: scan the VIN.
///
/// The prototype pretends the camera found a demo VIN after a moment (the Simulator has no camera).
/// The checks on it are real: the check digit, and whether the VIN's year and maker match the ad.
/// On a phone, VisionKit's DataScannerViewController replaces the pretend scan.
struct VINStepView: View {
    @Binding var check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onNext: () -> Void

    @State private var foundVIN: String?
    @State private var typing = false
    @State private var typedVIN = ""

    var body: some View {
        VStack(spacing: 0) {
            StepHeader(step: 5, onCamera: true, onBack: onBack, onClose: onClose)
            Spacer(minLength: 16)
            scanFrame
            Spacer(minLength: 16)
            sheet
        }
        .background(Theme.camera.ignoresSafeArea())
        .task {
            if let vin = check.vin {
                foundVIN = vin
                return
            }
            try? await Task.sleep(for: .seconds(1.4))
            if foundVIN == nil {
                withAnimation(.spring(duration: 0.35)) { foundVIN = MockData.demoVIN }
            }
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

    private var scanFrame: some View {
        VStack(spacing: 18) {
            ZStack {
                ScanCorners()
                    .stroke(foundVIN == nil ? Theme.onCamera : Color(hex: 0x6FD49B), style: StrokeStyle(lineWidth: 4, lineCap: .round))
                Text(foundVIN ?? "Point at the VIN")
                    .font(.system(size: foundVIN == nil ? 15 : 20, design: .monospaced))
                    .tracking(foundVIN == nil ? 0 : 1.5)
                    .foregroundStyle(Theme.onCamera)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .padding(.horizontal, 12)
                    .frame(maxWidth: .infinity, minHeight: 36)
                    .background(Theme.cameraPanel, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .padding(.horizontal, 22)
            }
            .frame(width: 310, height: 96)

            if foundVIN != nil {
                Label("VIN found", systemImage: "checkmark")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color(hex: 0x12703F))
                    .padding(.horizontal, 14)
                    .padding(.vertical, 6)
                    .background(Color.white, in: Capsule())
                    .transition(.scale.combined(with: .opacity))
            }
        }
    }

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
