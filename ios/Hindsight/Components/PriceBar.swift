import SwiftUI

/// The signature element: the P10 to P90 range with the typical P25 to P75 band highlighted,
/// a marker for the asking price and, on the report, one for the offer. A price outside the
/// range sits at the nearest end.
struct PriceBar: View {
    enum Size { case large, small }

    let range: PriceRange
    let asking: Int
    var offer: Int?
    var size: Size = .large
    var labelsMarkers = false
    var showsScale = true
    /// Off for the PDF, which is drawn once with no animation.
    var animated = true

    @State private var settled = false

    var body: some View {
        VStack(spacing: 8) {
            GeometryReader { geometry in
                let width = geometry.size.width
                ZStack {
                    Rectangle()
                        .fill(Theme.track)
                        .frame(width: width, height: 2)
                        .position(x: width / 2, y: trackY)
                    Capsule()
                        .fill(Theme.accentSoft)
                        .frame(width: max(bandHeight, x(range.p75, in: width) - x(range.p25, in: width)), height: bandHeight)
                        .position(x: (x(range.p25, in: width) + x(range.p75, in: width)) / 2, y: trackY)
                    if let offer {
                        marker(at: x(offer, in: width), color: Theme.accentFill, label: "Offer", labelColor: Theme.accentText, width: width)
                    }
                    marker(
                        at: settled || !animated ? x(asking, in: width) : 0,
                        color: Theme.textPrimary, label: "Asking", labelColor: Theme.textPrimary, width: width
                    )
                }
            }
            .frame(height: height)

            if size == .large && showsScale {
                HStack {
                    Text(Format.dollars(range.p10))
                    Spacer(minLength: 8)
                    Text("Typical \(Format.range(range.p25, range.p75))")
                    Spacer(minLength: 8)
                    Text(Format.dollars(range.p90))
                }
                .font(.footnote)
                .monospacedDigit()
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            }
        }
        .onAppear {
            guard animated else { return }
            withAnimation(.spring(duration: 0.6, bounce: 0.2).delay(0.15)) { settled = true }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText)
    }

    private var height: CGFloat { size == .small ? 14 : (labelsMarkers ? 46 : 28) }
    private var trackY: CGFloat { size == .small ? 7 : (labelsMarkers ? 34 : 14) }
    private var bandHeight: CGFloat { size == .small ? 6 : 8 }
    private var markerHeight: CGFloat { size == .small ? 14 : (labelsMarkers ? 24 : 28) }

    private func x(_ value: Int, in width: CGFloat) -> CGFloat {
        let span = Double(max(range.p90 - range.p10, 1))
        let fraction = min(max(Double(value - range.p10) / span, 0), 1)
        return width * fraction
    }

    @ViewBuilder
    private func marker(at x: CGFloat, color: Color, label: String, labelColor: Color, width: CGFloat) -> some View {
        let clampedX = min(max(x, 1), width - 1)
        Rectangle()
            .fill(color)
            .frame(width: 2, height: markerHeight)
            .position(x: clampedX, y: trackY)
        if labelsMarkers && size == .large {
            Text(label)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(labelColor)
                .fixedSize()
                .position(x: min(max(clampedX, 24), width - 24), y: 9)
        }
    }

    private var accessibilityText: String {
        var text = "Asking \(Format.dollars(asking)). Typical price \(Format.range(range.p25, range.p75))."
        if let offer { text += " Offer \(Format.dollars(offer))." }
        return text
    }
}
