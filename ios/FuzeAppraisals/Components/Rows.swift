import SwiftUI

/// Serif title at the top of a step, with an optional line under it.
struct StepTitle: View {
    let title: String
    var subtitle: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(Theme.stepTitle)
                .foregroundStyle(Theme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle).font(.subheadline).foregroundStyle(Theme.textSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.top, 12)
    }
}

struct SectionTitle: View {
    let text: String

    var body: some View {
        Text(text)
            .font(Theme.sectionTitle)
            .foregroundStyle(Theme.textPrimary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 24)
            .padding(.bottom, 2)
            .accessibilityAddTraits(.isHeader)
    }
}

struct RowDivider: View {
    var body: some View { Rectangle().fill(Theme.rowSeparator).frame(height: 1) }
}

struct SectionDivider: View {
    var body: some View { Rectangle().fill(Theme.separator).frame(height: 1) }
}

struct IconCircle: View {
    let symbol: String
    var tone: Tone = .neutral
    var size: CGFloat = 32

    var body: some View {
        Image(systemName: symbol)
            .font(.system(size: size * 0.47, weight: .semibold))
            .foregroundStyle(tone.text)
            .frame(width: size, height: size)
            .background(tone.background, in: Circle())
            .accessibilityHidden(true)
    }
}

/// Icon, a line and an optional detail: test-drive checks, recalls, questions for the seller.
struct ListRow: View {
    let symbol: String
    let text: String
    var detail: String?
    var tone: Tone = .neutral
    var showsDivider = true

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .top, spacing: 12) {
                IconCircle(symbol: symbol, tone: tone)
                VStack(alignment: .leading, spacing: 2) {
                    Text(text)
                        .font(detail == nil ? .body : .headline)
                        .foregroundStyle(Theme.textPrimary)
                    if let detail {
                        Text(detail).font(.subheadline).foregroundStyle(Theme.textSecondary)
                    }
                }
                .padding(.top, detail == nil ? 5 : 2)
                Spacer(minLength: 0)
            }
            .padding(.vertical, 12)
            .accessibilityElement(children: .combine)
            if showsDivider { RowDivider() }
        }
    }
}

/// A passed, warning or failed check.
struct CheckRow: View {
    let item: CheckItem
    var showsDivider = true

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                IconCircle(symbol: item.state.symbol, tone: item.state.tone, size: 30)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.title).font(.body).foregroundStyle(Theme.textPrimary)
                    if !item.detail.isEmpty {
                        Text(item.detail)
                            .font(.subheadline)
                            .monospacedDigit()
                            .foregroundStyle(item.state == .passed ? Theme.textSecondary : item.state.tone.text)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(.vertical, 12)
            .accessibilityElement(children: .combine)
            if showsDivider { RowDivider() }
        }
    }
}

/// Label on the left, value on the right: price ranges, condition.
struct ValueRow: View {
    let label: String
    var note: String?
    let value: String
    var valueNote: String?
    var showsDivider = true

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(label).foregroundStyle(Theme.textPrimary)
                if let note { Text(note).foregroundStyle(Theme.textSecondary) }
                Spacer(minLength: 12)
                Text(value).fontWeight(.semibold).monospacedDigit().foregroundStyle(Theme.textPrimary)
                if let valueNote { Text("· \(valueNote)").foregroundStyle(Theme.textSecondary) }
            }
            .font(.body)
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .padding(.vertical, 14)
            .accessibilityElement(children: .combine)
            if showsDivider { RowDivider() }
        }
    }
}

/// A past ad of a similar car, drawn faded with a dashed outline.
struct GhostCard: View {
    let ad: PastAd

    var body: some View {
        HStack(spacing: 12) {
            Text("\(ad.title) · \(Format.km(ad.kilometres))")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.85)
            Spacer(minLength: 0)
            Text(Format.dollars(ad.price))
                .font(Theme.serif(17))
                .monospacedDigit()
                .foregroundStyle(Theme.textSecondary)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .overlay {
            RoundedRectangle(cornerRadius: Theme.ghostRadius, style: .continuous)
                .strokeBorder(Theme.ghostOutline, style: StrokeStyle(lineWidth: 1.5, dash: [5, 4]))
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Past ad: \(ad.title), \(Format.km(ad.kilometres)), \(Format.dollars(ad.price))")
    }
}

/// A calm note, such as a missing record or a wide range.
struct InfoBox: View {
    var title: String?
    let text: String

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "info.circle")
                .font(.system(size: 18))
                .foregroundStyle(Theme.textSecondary)
                .padding(.top, 1)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                if let title {
                    Text(title).font(.headline).foregroundStyle(Theme.textPrimary)
                }
                Text(text)
                    .font(.subheadline)
                    .foregroundStyle(title == nil ? Theme.textPrimary : Theme.textSecondary)
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .background(Theme.surfaceSubtle, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(Theme.separator)
        }
    }
}
