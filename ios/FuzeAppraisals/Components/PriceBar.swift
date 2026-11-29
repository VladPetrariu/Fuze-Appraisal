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
    /// Measured widths of the two marker labels, so they never overlap. The defaults fit the
    /// footnote size, for the PDF, which is drawn before anything is measured.
    @State private var offerLabelWidth: CGFloat = 36
    @State private var askingLabelWidth: CGFloat = 46

    var body: some View {
        VStack(spacing: 8) {
            GeometryReader { geometry in
                let width = geometry.size.width
                let offerX = offer.map { x($0, in: width) }
                let askingX = settled || !animated ? x(asking, in: width) : 0
                ZStack {
                    Capsule()
                        .fill(Theme.track)
                        .frame(width: width, height: 4)
                        .position(x: width / 2, y: trackY)
                    Capsule()
                        .fill(Theme.accentSoft)
                        .frame(width: max(bandHeight, x(range.p75, in: width) - x(range.p25, in: width)), height: bandHeight)
                        .position(x: (x(range.p25, in: width) + x(range.p75, in: width)) / 2, y: trackY)
                    if let offerX {
                        marker(at: offerX, color: Theme.accentFill, width: width)
                    }
                    marker(at: askingX, color: Theme.textPrimary, width: width)
                    if labelsMarkers && size == .large {
                        let centers = labelCenters(offerX: offerX, askingX: askingX, width: width)
                        if let offerCenter = centers.offer {
                            markerLabel("Offer", color: Theme.accentText, measured: $offerLabelWidth)
                                .position(x: offerCenter, y: 9)
                        }
                        markerLabel("Asking", color: Theme.textPrimary, measured: $askingLabelWidth)
                            .position(x: centers.asking, y: 9)
                    }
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

    private func marker(at x: CGFloat, color: Color, width: CGFloat) -> some View {
        Capsule()
            .fill(color)
            .frame(width: 3, height: markerHeight)
            .position(x: min(max(x, 1.5), width - 1.5), y: trackY)
    }

    private func markerLabel(_ text: String, color: Color, measured: Binding<CGFloat>) -> some View {
        Text(text)
            .font(.footnote.weight(.semibold))
            .foregroundStyle(color)
            .fixedSize()
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { measured.wrappedValue = $0 }
    }

    /// Where each label sits: over its marker, pushed apart when the offer and the asking price
    /// are close (the offer often equals the asking price on a great deal), and kept inside the bar.
    private func labelCenters(offerX: CGFloat?, askingX: CGFloat, width: CGFloat) -> (offer: CGFloat?, asking: CGFloat) {
        let askingHalf = askingLabelWidth / 2
        guard let offerX else {
            return (nil, min(max(askingX, askingHalf), width - askingHalf))
        }
        let offerHalf = offerLabelWidth / 2
        let offerFirst = offerX <= askingX
        var left = offerFirst ? (x: offerX, half: offerHalf) : (x: askingX, half: askingHalf)
        var right = offerFirst ? (x: askingX, half: askingHalf) : (x: offerX, half: offerHalf)
        let needed = left.half + 8 + right.half
        if right.x - left.x < needed {
            let middle = (left.x + right.x) / 2
            left.x = middle - needed / 2
            right.x = middle + needed / 2
        }
        if left.x - left.half < 0 {
            let shift = left.half - left.x
            left.x += shift
            right.x += shift
        }
        if right.x + right.half > width {
            let shift = right.x + right.half - width
            left.x -= shift
            right.x -= shift
        }
        return offerFirst ? (left.x, right.x) : (right.x, left.x)
    }

    private var accessibilityText: String {
        var text = "Asking \(Format.dollars(asking)). Typical price \(Format.range(range.p25, range.p75))."
        if let offer { text += " Offer \(Format.dollars(offer))." }
        return text
    }
}
