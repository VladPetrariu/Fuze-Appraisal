import SwiftUI

/// Back, a six-part progress bar and close. Closing saves the check.
struct StepHeader: View {
    let step: Int
    var showsBack = true
    /// White controls for the camera steps.
    var onCamera = false
    let onBack: () -> Void
    let onClose: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            if showsBack {
                Button(action: onBack) { control("arrow.left") }
                    .accessibilityLabel("Back")
            } else {
                Color.clear.frame(width: 44, height: 44)
            }

            HStack(spacing: 4) {
                ForEach(1...6, id: \.self) { index in
                    Capsule().fill(segmentColor(index)).frame(height: 3)
                }
            }
            .accessibilityElement()
            .accessibilityLabel("Step \(step) of 6")

            Button(action: onClose) { control("xmark") }
                .accessibilityLabel("Close and save")
        }
        .padding(.horizontal, 4)
        .frame(height: 44)
    }

    /// A filled circle inside the 44-point tap area.
    private func control(_ symbol: String) -> some View {
        Image(systemName: symbol)
            .font(.system(size: 15, weight: .semibold))
            .foregroundStyle(onCamera ? Theme.onCamera : Theme.textPrimary)
            .frame(width: 36, height: 36)
            .background(onCamera ? Theme.cameraPanel : Theme.fill, in: Circle())
            .frame(width: 44, height: 44)
            .contentShape(Rectangle())
    }

    private func segmentColor(_ index: Int) -> Color {
        if onCamera {
            return index <= step ? Theme.onCamera : Theme.onCamera.opacity(0.28)
        }
        return index <= step ? Theme.accentFill : Theme.track
    }
}
