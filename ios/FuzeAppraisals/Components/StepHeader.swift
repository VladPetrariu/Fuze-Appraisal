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
                Button(action: onBack) {
                    Image(systemName: "chevron.left")
                        .font(.system(size: 20, weight: .semibold))
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .foregroundStyle(onCamera ? Theme.onCamera : Theme.accentText)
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

            Button(action: onClose) {
                Image(systemName: "xmark")
                    .font(.system(size: 18, weight: .medium))
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .foregroundStyle(onCamera ? Theme.onCamera : Theme.textSecondary)
            .accessibilityLabel("Close and save")
        }
        .padding(.horizontal, 4)
        .frame(height: 44)
    }

    private func segmentColor(_ index: Int) -> Color {
        if onCamera {
            return index <= step ? Theme.onCamera : Theme.onCamera.opacity(0.28)
        }
        return index <= step ? Theme.accentFill : Theme.track
    }
}
