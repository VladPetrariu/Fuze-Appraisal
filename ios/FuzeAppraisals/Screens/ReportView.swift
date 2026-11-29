import SwiftUI

/// The end of a check: what to offer, the fair range, what was checked, and a PDF.
struct ReportView: View {
    let check: CarCheck
    let onDone: () -> Void

    @State private var pdfURL: URL?
    @State private var frontPhoto: UIImage?
    @State private var photos: [UIImage?] = []

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button("Done", action: onDone)
                    .font(.headline)
                    .foregroundStyle(Theme.accentText)
                    .padding(.horizontal, 16)
                    .frame(height: 44)
                Spacer()
                ShareLink(item: summary) {
                    Image(systemName: "square.and.arrow.up")
                        .font(.system(size: 18, weight: .medium))
                        .frame(width: 44, height: 44)
                }
                .foregroundStyle(Theme.accentText)
                .accessibilityLabel("Share a summary")
                .padding(.trailing, 4)
            }
            ScrollView {
                if let report = check.report, let precheck = check.precheck, let asking = check.listing.askingPrice {
                    content(report: report, precheck: precheck, asking: asking)
                }
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .pinnedAction {
            if let pdfURL {
                ShareLink(item: pdfURL) {
                    PrimaryButtonLabel(title: "Export PDF", systemImage: "doc.text")
                }
                .buttonStyle(PressableStyle())
            } else {
                PrimaryButtonLabel(title: "Preparing the PDF", isBusy: true)
            }
        }
        .task { pdfURL = ReportPDF.render(check) }
        .task(id: check.id) { await loadPhotos() }
    }

    private func content(report: Report, precheck: Precheck, asking: Int) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 14) {
                CarThumbnail(size: 60, image: frontPhoto)
                VStack(alignment: .leading, spacing: 2) {
                    Text(check.listing.title)
                        .font(Theme.display(24, relativeTo: .title2))
                        .foregroundStyle(Theme.textPrimary)
                        .accessibilityAddTraits(.isHeader)
                    Text(metaLine).font(.subheadline).foregroundStyle(Theme.textSecondary)
                }
            }
            .padding(.top, 8)

            if let flag = report.redFlag {
                Chip(text: "Red flag", symbol: "exclamationmark.triangle", tone: .bad).padding(.top, 20)
                Text("Hold your offer")
                    .font(Theme.display(44, relativeTo: .largeTitle))
                    .foregroundStyle(Theme.textPrimary)
                    .padding(.top, 6)
                Text("Ask the seller about the difference first.")
                    .font(.body)
                    .foregroundStyle(Theme.textSecondary)
                    .padding(.top, 4)
                RedFlagBox(flag: flag).padding(.top, 16)
            } else if let offer = report.offer {
                Text("Offer").font(.subheadline).foregroundStyle(Theme.textSecondary).padding(.top, 24)
                Text(Format.dollars(offer))
                    .font(Theme.display(76, relativeTo: .largeTitle))
                    .monospacedDigit()
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                HStack(spacing: 10) {
                    Text("Asking \(Format.dollars(asking))")
                        .font(.subheadline)
                        .monospacedDigit()
                        .foregroundStyle(Theme.textSecondary)
                    VerdictChip(verdict: precheck.verdict(for: asking))
                }
                .padding(.top, 6)
            }

            PriceBar(range: precheck.range, asking: asking, offer: report.offer, labelsMarkers: true).padding(.top, 18)
            SectionDivider().padding(.top, 24)

            if let flag = report.redFlag {
                SectionTitle(text: "Checks")
                checkRows(report.checks)
                inspectionGuide(report.inspectionGuide)
                SectionTitle(text: "Private sale price")
                if let photoKilometres = flag.photoKilometres, let repricedLow = flag.repricedLow, let repricedHigh = flag.repricedHigh {
                    ValueRow(label: "At \(Format.km(check.listing.kilometres ?? 0))", note: "(the ad)", value: Format.range(report.privateLow, report.privateHigh))
                    ValueRow(label: "At \(Format.km(photoKilometres))", note: "(the photo)", value: Format.range(repricedLow, repricedHigh), showsDivider: false)
                } else {
                    ValueRow(label: "At \(Format.km(check.listing.kilometres ?? 0))", note: "(the ad)", value: Format.range(report.privateLow, report.privateHigh), showsDivider: false)
                }
                photoSection
            } else {
                SectionTitle(text: "Price and condition")
                ValueRow(label: "Private sale", value: Format.range(report.privateLow, report.privateHigh))
                ValueRow(label: "Trade-in", value: Format.range(report.tradeInLow, report.tradeInHigh))
                ValueRow(
                    label: "Condition", value: report.condition,
                    valueNote: report.isGraded ? "from your photos" : nil, showsDivider: false
                )
                SectionTitle(text: "Checks")
                checkRows(report.checks)
                inspectionGuide(report.inspectionGuide)
                photoSection
                if !report.similarCars.isEmpty {
                    SectionTitle(text: "Same money, other cars")
                    ForEach(Array(report.similarCars.enumerated()), id: \.offset) { index, car in
                        Text(car)
                            .font(.body)
                            .foregroundStyle(Theme.textPrimary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.vertical, 14)
                        if index < report.similarCars.count - 1 { RowDivider() }
                    }
                }
            }

            Text(Report.sourcesNote)
                .font(.footnote)
                .foregroundStyle(Theme.textSecondary)
                .padding(.top, 20)
        }
        .padding(.horizontal, Theme.margin)
        .padding(.bottom, 24)
    }

    private func loadPhotos() async {
        let checkID = check.id
        let (front, grid) = await Task.detached(priority: .userInitiated) {
            var front: UIImage?
            let grid = WalkAroundShot.all.indices.map { index -> UIImage? in
                guard let image = PhotoStore.image(checkID: checkID, index: index) else { return nil }
                if index == 0 {
                    front = image.preparingThumbnail(of: CGSize(width: 180, height: 180))
                }
                return image.preparingThumbnail(of: CGSize(width: 300, height: 300))
            }
            return (front, grid)
        }.value
        guard !Task.isCancelled else { return }
        frontPhoto = front
        photos = grid
    }

    @ViewBuilder
    private var photoSection: some View {
        if photos.contains(where: { $0 != nil }) {
            SectionTitle(text: "Your photos")
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8, alignment: .top), count: 4), spacing: 8) {
                ForEach(WalkAroundShot.all.indices, id: \.self) { index in
                    let name = WalkAroundShot.all[index].name
                    let photo = photos[index]
                    VStack(spacing: 4) {
                        Theme.fill
                            .aspectRatio(1, contentMode: .fit)
                            .overlay {
                                GeometryReader { proxy in
                                    if let photo {
                                        Image(uiImage: photo)
                                            .resizable()
                                            .scaledToFill()
                                            .frame(width: proxy.size.width, height: proxy.size.height)
                                    } else {
                                        Text("Skipped")
                                            .font(.caption)
                                            .foregroundStyle(Theme.textSecondary)
                                            .frame(width: proxy.size.width, height: proxy.size.height)
                                    }
                                }
                            }
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        Text(name)
                            .font(.caption)
                            .foregroundStyle(Theme.textSecondary)
                            .multilineTextAlignment(.center)
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(photo == nil ? "\(name), skipped" : "Photo: \(name)")
                }
            }
            .padding(.top, 6)
        }
    }

    /// "How to inspect this car": numbered steps, most important first. Hidden for reports saved
    /// before the guide existed.
    @ViewBuilder
    private func inspectionGuide(_ steps: [InspectionStep]?) -> some View {
        if let steps, !steps.isEmpty {
            SectionTitle(text: "How to inspect this car")
            Text("Most important first: what your photos showed, then what owners of this model report.")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
                .padding(.bottom, 2)
            ForEach(Array(steps.enumerated()), id: \.element.id) { index, step in
                InspectionStepRow(number: index + 1, step: step, showsDivider: index < steps.count - 1)
            }
        }
    }

    private func checkRows(_ items: [CheckItem]) -> some View {
        ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
            CheckRow(item: item, showsDivider: index < items.count - 1)
        }
    }

    private var metaLine: String {
        [check.listing.kilometres.map(Format.km), check.listing.location.isEmpty ? nil : check.listing.location]
            .compactMap { $0 }
            .joined(separator: " · ")
    }

    private var summary: String {
        let title = check.listing.title
        guard let report = check.report else { return title }
        if let flag = report.redFlag { return "\(title): red flag. \(flag.detail) Checked with Fuze Appraisals." }
        let asking = check.listing.askingPrice.map(Format.dollars) ?? "?"
        let offer = report.offer.map(Format.dollars) ?? "?"
        return "\(title): offer \(offer), asking \(asking). Checked with Fuze Appraisals."
    }
}

private struct RedFlagBox: View {
    let flag: RedFlag

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(flag.title).font(.headline).foregroundStyle(Theme.badText)
            Text(flag.detail).font(.subheadline).monospacedDigit().foregroundStyle(Theme.textPrimary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .background(Theme.badBackground, in: RoundedRectangle(cornerRadius: Theme.cardRadius, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.cardRadius, style: .continuous).strokeBorder(Theme.badBorder)
        }
        .accessibilityElement(children: .combine)
    }
}
