import SwiftUI

/// Step 6, at the car: eight guided photos, one at a time.
///
/// The prototype's shutter counts a photo without the camera (the Simulator has none); on a phone
/// it will capture through AVFoundation and send the photos for grading.
struct WalkAroundStepView: View {
    @Binding var check: CarCheck
    let onBack: () -> Void
    let onClose: () -> Void
    let onNext: () -> Void

    @State private var index = 0
    @State private var flash = false
    private let shots = WalkAroundShot.all

    var body: some View {
        ZStack {
            VStack(spacing: 0) {
                StepHeader(step: 6, onCamera: true, onBack: onBack, onClose: onClose)
                Spacer(minLength: 16)
                guide
                Spacer(minLength: 16)
                sheet
            }
            if flash {
                Color.white.ignoresSafeArea().allowsHitTesting(false).transition(.opacity)
            }
        }
        .background(Theme.camera.ignoresSafeArea())
        .onAppear { index = min(check.photosTaken, shots.count - 1) }
        .sensoryFeedback(.impact(weight: .light), trigger: check.photosTaken)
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

            HStack(spacing: 6) {
                ForEach(shots.indices, id: \.self) { thumb($0) }
            }
            .padding(.top, 16)
            .accessibilityHidden(true)

            ZStack {
                HStack {
                    Button("Skip") { advance(tookPhoto: false) }
                        .font(.body)
                        .foregroundStyle(Theme.textSecondary)
                        .frame(minWidth: 44, minHeight: 44)
                    Spacer()
                }
                Button { advance(tookPhoto: true) } label: {
                    ZStack {
                        Circle().strokeBorder(Theme.textPrimary, lineWidth: 4).frame(width: 76, height: 76)
                        Circle().fill(Theme.accentFill).frame(width: 58, height: 58)
                    }
                }
                .buttonStyle(PressableStyle())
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

    private func advance(tookPhoto: Bool) {
        if tookPhoto {
            check.photosTaken += 1
            withAnimation(.easeOut(duration: 0.06)) { flash = true }
            Task {
                try? await Task.sleep(for: .milliseconds(110))
                withAnimation(.easeIn(duration: 0.2)) { flash = false }
            }
        }
        if index + 1 >= shots.count {
            onNext()
        } else {
            withAnimation(.snappy) { index += 1 }
        }
    }
}
