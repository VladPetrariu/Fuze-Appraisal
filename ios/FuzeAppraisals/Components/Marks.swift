import SwiftUI

/// The app icon's mark: a rear-view mirror with a check inside. Same drawing as the icon PNGs.
struct MirrorShape: Shape {
    func path(in rect: CGRect) -> Path {
        let unit = rect.width / 60
        var path = Path()
        path.move(to: CGPoint(x: 30 * unit, y: 9 * unit))
        path.addLine(to: CGPoint(x: 30 * unit, y: 18 * unit))
        path.addRoundedRect(
            in: CGRect(x: 6 * unit, y: 18 * unit, width: 48 * unit, height: 22 * unit),
            cornerSize: CGSize(width: 11 * unit, height: 11 * unit)
        )
        path.move(to: CGPoint(x: 21.5 * unit, y: 29.5 * unit))
        path.addLine(to: CGPoint(x: 27 * unit, y: 34 * unit))
        path.addLine(to: CGPoint(x: 38.5 * unit, y: 23.5 * unit))
        return path.offsetBy(dx: rect.minX, dy: rect.minY)
    }
}

struct AppIconMark: View {
    var size: CGFloat = 96

    var body: some View {
        RoundedRectangle(cornerRadius: size * 0.2237, style: .continuous)
            .fill(Theme.accentFill)
            .frame(width: size, height: size)
            .overlay {
                MirrorShape()
                    .stroke(.white, style: StrokeStyle(lineWidth: size * 0.043, lineCap: .round, lineJoin: .round))
                    .frame(width: size * 0.64, height: size * 0.64)
            }
            .accessibilityHidden(true)
    }
}

/// The front photo, or the car symbol when no front shot was saved.
struct CarThumbnail: View {
    var size: CGFloat = 52
    var image: UIImage? = nil

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.thumbRadius, style: .continuous)
        Group {
            if let image {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFill()
                    .frame(width: size, height: size)
                    .clipped()
                    .clipShape(shape)
            } else {
                Image(systemName: "car.side")
                    .font(.system(size: size * 0.42))
                    .foregroundStyle(Theme.textSecondary.opacity(0.7))
                    .frame(width: size, height: size)
                    .background(Theme.fill, in: shape)
            }
        }
        .accessibilityHidden(true)
    }
}

/// Past ads stacked behind a new one: the empty-state and loading illustration.
struct GhostStack: View {
    var scale: CGFloat = 1

    var body: some View {
        ZStack(alignment: .topLeading) {
            ghost.rotationEffect(.degrees(-7)).offset(x: 34 * scale, y: 2 * scale)
            ghost.rotationEffect(.degrees(5)).offset(x: 44 * scale, y: 12 * scale)
            front.offset(x: 20 * scale, y: 40 * scale)
        }
        .frame(width: 240 * scale, height: 150 * scale, alignment: .topLeading)
        .accessibilityHidden(true)
    }

    private var ghost: some View {
        RoundedRectangle(cornerRadius: 14 * scale, style: .continuous)
            .strokeBorder(Theme.ghostOutline, style: StrokeStyle(lineWidth: 1.5, dash: [5, 4]))
            .frame(width: 176 * scale, height: 92 * scale)
    }

    private var front: some View {
        VStack(alignment: .leading, spacing: 8 * scale) {
            Capsule().fill(Theme.track).frame(width: 120 * scale, height: 10 * scale)
            Capsule().fill(Theme.rowSeparator).frame(width: 80 * scale, height: 10 * scale)
            Spacer(minLength: 0)
            PriceBar(range: PriceRange(p10: 0, p25: 28, p50: 50, p75: 72, p90: 100), asking: 58, size: .small)
        }
        .padding(16 * scale)
        .frame(width: 200 * scale, height: 104 * scale)
        .background(Theme.background, in: RoundedRectangle(cornerRadius: 14 * scale, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 14 * scale, style: .continuous).strokeBorder(Theme.track)
        }
    }
}

/// The dark pill that confirms a save.
struct SavedToast: View {
    let text: String

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "checkmark")
                .font(.system(size: 14, weight: .bold))
                .foregroundStyle(Color(hex: 0x6FD49B))
            Text(text).font(.subheadline).foregroundStyle(.white)
        }
        .padding(.leading, 12)
        .padding(.trailing, 16)
        .padding(.vertical, 10)
        .background(Theme.toast, in: Capsule())
        .accessibilityElement(children: .combine)
    }
}

/// The four corner brackets of the VIN scan frame.
struct ScanCorners: Shape {
    var length: CGFloat = 26
    var radius: CGFloat = 14

    func path(in rect: CGRect) -> Path {
        var path = Path()
        // Top left
        path.move(to: CGPoint(x: rect.minX, y: rect.minY + length))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.minY + radius))
        path.addQuadCurve(to: CGPoint(x: rect.minX + radius, y: rect.minY), control: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.minX + length, y: rect.minY))
        // Top right
        path.move(to: CGPoint(x: rect.maxX - length, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX - radius, y: rect.minY))
        path.addQuadCurve(to: CGPoint(x: rect.maxX, y: rect.minY + radius), control: CGPoint(x: rect.maxX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY + length))
        // Bottom right
        path.move(to: CGPoint(x: rect.maxX, y: rect.maxY - length))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY - radius))
        path.addQuadCurve(to: CGPoint(x: rect.maxX - radius, y: rect.maxY), control: CGPoint(x: rect.maxX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.maxX - length, y: rect.maxY))
        // Bottom left
        path.move(to: CGPoint(x: rect.minX + length, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.minX + radius, y: rect.maxY))
        path.addQuadCurve(to: CGPoint(x: rect.minX, y: rect.maxY - radius), control: CGPoint(x: rect.minX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY - length))
        return path
    }
}
