import SwiftUI

/// Step 6, at the car: eight guided photos, one at a time.
///
/// The shutter takes a photo with the back camera and saves it on the phone with `PhotoStore`
/// right away; `CheckingView` sends them for grading. Without a camera the step still completes:
/// the Simulator saves a placeholder for each shot, and a phone with no camera or no camera access
/// counts each shot without a photo.
struct WalkAroundStepView: View {
    @Binding var check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onNext: () -> Void

    @State private var index = 0
    @State private var flash = false
    @State private var camera = CameraController()
    /// True from the shutter press until the photo is saved.
    @State private var saving = false
    @State private var saveFailed = false
    /// The capture in flight, cancelled if the step goes away first.
    @State private var captureTask: Task<Void, Never>?
    /// Counts shots taken, for the haptic.
    @State private var shutterCount = 0
    @Environment(\.openURL) private var openURL
    private let shots = WalkAroundShot.all

    var body: some View {
        ZStack {
            VStack(spacing: 0) {
                VStack(spacing: 0) {
                    StepHeader(step: 6, onCamera: true, onBack: onBack, onClose: onClose)
                    Spacer(minLength: 16)
                    guide
                    Spacer(minLength: 16)
                }
                .background {
                    // Reaches under the sheet's rounded corners.
                    viewfinder.padding(.bottom, -Theme.sheetRadius).ignoresSafeArea(edges: .top)
                }
                sheet
            }
            if flash {
                Color.white.ignoresSafeArea().allowsHitTesting(false).transition(.opacity)
            }
        }
        .background(Theme.camera.ignoresSafeArea())
        .onAppear { index = min(check.photosTaken, shots.count - 1) }
        .task { await camera.start() }
        .onDisappear {
            captureTask?.cancel()
            camera.stop()
        }
        .sensoryFeedback(.impact(weight: .light), trigger: shutterCount)
    }

    /// The live camera, with a shade at the top so the white header stays readable.
    @ViewBuilder
    private var viewfinder: some View {
        if let session = camera.session {
            CameraPreview(session: session)
                .overlay(alignment: .top) {
                    LinearGradient(colors: [.black.opacity(0.45), .clear], startPoint: .top, endPoint: .bottom)
                        .frame(height: 140)
                }
                .transition(.opacity)
                .accessibilityHidden(true)
        }
    }

    private var shot: WalkAroundShot { shots[index] }

    private var guide: some View {
        VStack(spacing: 20) {
            Group {
                switch shot.guide {
                case .circle:
                    Circle()
                        .strokeBorder(Theme.onCamera, style: StrokeStyle(lineWidth: 3, dash: [9, 7]))
                        .frame(width: 220, height: 220)
                case .wide:
                    RoundedRectangle(cornerRadius: 24, style: .continuous)
                        .strokeBorder(Theme.onCamera, style: StrokeStyle(lineWidth: 3, dash: [9, 7]))
                        .frame(width: 300, height: 190)
                }
            }
            .shadow(color: .black.opacity(0.35), radius: 3)
            .id(index)
            .transition(.opacity)

            Text(shot.guide == .circle ? "Fit the tire inside the circle" : "Fit the \(shot.name.lowercased()) inside the frame")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Color(hex: 0x111114))
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(Color.white, in: Capsule())
        }
        .accessibilityHidden(true)
    }

    private var sheet: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .firstTextBaseline) {
                Text(shot.name).font(Theme.sheetTitle).foregroundStyle(Theme.textPrimary)
                Spacer()
                Text("Photo \(index + 1) of \(shots.count)")
                    .font(.subheadline)
                    .monospacedDigit()
                    .foregroundStyle(Theme.textSecondary)
            }
            Text(shot.tip).font(.subheadline).foregroundStyle(Theme.textSecondary).padding(.top, 6)
            cameraNote

            HStack(spacing: 6) {
                ForEach(shots.indices, id: \.self) { thumb($0) }
            }
            .padding(.top, 16)
            .accessibilityHidden(true)

            ZStack {
                HStack {
                    Button("Skip") { advance(counted: false) }
                        .disabled(saving)
                        .font(.body)
                        .foregroundStyle(Theme.textSecondary)
                        .frame(minWidth: 44, minHeight: 44)
                    Spacer()
                }
                Button(action: takePhoto) {
                    ZStack {
                        Circle().strokeBorder(Theme.textPrimary, lineWidth: 4).frame(width: 76, height: 76)
                        Circle().fill(Theme.accentFill).frame(width: 58, height: 58)
                    }
                }
                .buttonStyle(PressableStyle())
                .disabled(!shutterReady)
                .opacity(shutterReady ? 1 : 0.5)
                .accessibilityLabel("Take photo")
            }
            .padding(.top, 18)
            .padding(.bottom, 4)
        }
        .padding(.horizontal, Theme.margin)
        .padding(.top, 22)
        .background {
            UnevenRoundedRectangle(topLeadingRadius: Theme.sheetRadius, topTrailingRadius: Theme.sheetRadius, style: .continuous)
                .fill(Theme.background)
                .ignoresSafeArea(edges: .bottom)
        }
    }

    @ViewBuilder
    private func thumb(_ position: Int) -> some View {
        let shape = RoundedRectangle(cornerRadius: 8, style: .continuous)
        if position < index {
            shape.fill(Theme.track)
                .frame(height: 34)
                .overlay {
                    Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundStyle(Theme.textSecondary)
                }
        } else if position == index {
            shape.strokeBorder(Theme.accentFill, lineWidth: 2).frame(height: 34)
        } else {
            shape.strokeBorder(Theme.ghostOutline, style: StrokeStyle(lineWidth: 1.5, dash: [4, 3])).frame(height: 34)
        }
    }

    /// One line under the tip when the shutter can't take a real photo, or the last one failed.
    @ViewBuilder
    private var cameraNote: some View {
        if saveFailed {
            note("Couldn't save that photo. Try again.")
        } else {
            switch camera.availability {
            case .starting, .live:
                EmptyView()
            case .simulator:
                note("No camera in the Simulator. Each shot saves a placeholder.")
            case .unavailable:
                note("Camera not available. Shots count without a photo.")
            case .denied:
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    note("Camera access is off. Shots count without a photo.")
                    Button("Settings") {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    }
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.accentText)
                }
            }
        }
    }

    private func note(_ text: String) -> some View {
        Label(text, systemImage: "info.circle")
            .font(.subheadline)
            .foregroundStyle(Theme.textSecondary)
            .padding(.top, 10)
    }

    /// Waits for the camera to start so a quick tap doesn't lose a photo.
    private var shutterReady: Bool {
        !saving && camera.availability != .starting
    }

    /// Captures, saves the photo for this shot, then moves on. Nothing full size stays in memory:
    /// the camera hands over a photo already scaled down, and it's saved before the next shot.
    private func takePhoto() {
        guard shutterReady else { return }
        flashScreen()
        let position = index
        let checkID = check.id
        let availability = camera.availability
        guard availability == .live || availability == .simulator else {
            // No camera or no access: count the shot so the flow still demos.
            shutterCount += 1
            advance(counted: true)
            return
        }
        saving = true
        saveFailed = false
        captureTask = Task {
            do {
                let image = availability == .live
                    ? try await camera.capturePhoto()
                    : CameraController.placeholderPhoto(for: shots[position], index: position)
                // Left the step while the photo was being taken: keep nothing, move nowhere.
                try Task.checkCancellation()
                // A shot taken again replaces its photo and isn't counted twice.
                let isNew = !PhotoStore.hasPhoto(checkID: checkID, index: position)
                try await Task.detached(priority: .userInitiated) {
                    try PhotoStore.save(image, checkID: checkID, index: position)
                }.value
                saving = false
                shutterCount += 1
                advance(counted: isNew)
            } catch is CancellationError {
                saving = false
            } catch {
                saving = false
                saveFailed = true
            }
        }
    }

    private func flashScreen() {
        withAnimation(.easeOut(duration: 0.06)) { flash = true }
        Task {
            try? await Task.sleep(for: .milliseconds(110))
            withAnimation(.easeIn(duration: 0.2)) { flash = false }
        }
    }

    /// Moves to the next shot, or on to checking after the last one. `counted` adds one to the
    /// check's photo count; Skip passes false and saves nothing.
    private func advance(counted: Bool) {
        if counted {
            check.photosTaken += 1
        }
        saveFailed = false
        if index + 1 >= shots.count {
            onNext()
        } else {
            withAnimation(.snappy) { index += 1 }
        }
    }
}
