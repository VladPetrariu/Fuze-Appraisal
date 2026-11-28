import SwiftUI

/// Renders the one-page report as a US Letter PDF (612 by 792 points) in a temporary file.
enum ReportPDF {
    static let pageSize = CGSize(width: 612, height: 792)

    @MainActor
    static func render(_ check: CarCheck) -> URL? {
        let page = ReportPDFPage(check: check)
            .frame(width: pageSize.width, height: pageSize.height)
            .background(Color.white)
            .environment(\.colorScheme, .light)
        let renderer = ImageRenderer(content: page)
        let name = check.listing.title.isEmpty ? "car" : check.listing.title
        let url = URL.temporaryDirectory.appending(path: "Hindsight report, \(name).pdf")
        var didRender = false
        renderer.render { size, draw in
            var mediaBox = CGRect(origin: .zero, size: size)
            guard let context = CGContext(url as CFURL, mediaBox: &mediaBox, nil) else { return }
            context.beginPDFPage(nil)
            draw(context)
            context.endPDFPage()
            context.closePDF()
            didRender = true
        }
        return didRender ? url : nil
    }
}

/// The printed report: the same content as the report screen, laid out for paper.
struct ReportPDFPage: View {
    let check: CarCheck

    private let rule = Color(hex: 0xD9D9DF)

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Rectangle().fill(rule).frame(height: 1).padding(.top, 14)
            Text(check.listing.title)
                .font(.system(size: 28, weight: .semibold, design: .serif))
                .padding(.top, 18)
            Text(meta).font(.system(size: 11)).foregroundStyle(Theme.textSecondary).padding(.top, 4)

            if let report = check.report, let precheck = check.precheck, let asking = check.listing.askingPrice {
                hero(report: report, precheck: precheck, asking: asking)
                PriceBar(range: precheck.range, asking: asking, offer: report.offer, labelsMarkers: true, animated: false)
                    .padding(.top, 20)
                Rectangle().fill(rule).frame(height: 1).padding(.top, 20)
                details(report: report, precheck: precheck)
                Text("Same money, other cars")
                    .font(.system(size: 16, weight: .semibold, design: .serif))
                    .padding(.top, 20)
                Text(report.similarCars.joined(separator: " · ")).font(.system(size: 11.5)).padding(.top, 6)
            }

            Spacer(minLength: 0)
            footer
        }
        .padding(48)
        .foregroundStyle(Theme.textPrimary)
    }

    private var header: some View {
        HStack {
            HStack(spacing: 8) {
                AppIconMark(size: 24)
                Text("Hindsight").font(.system(size: 15, weight: .semibold, design: .serif))
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 1) {
                Text("Car check report").font(.system(size: 10, weight: .semibold))
                Text(check.createdAt.formatted(date: .long, time: .omitted))
                    .font(.system(size: 10))
                    .foregroundStyle(Theme.textSecondary)
            }
        }
    }

    private func hero(report: Report, precheck: Precheck, asking: Int) -> some View {
        HStack(alignment: .bottom, spacing: 36) {
            VStack(alignment: .leading, spacing: 0) {
                Text(report.redFlag == nil ? "Suggested offer" : "Red flag")
                    .font(.system(size: 10.5, weight: .semibold))
                    .foregroundStyle(report.redFlag == nil ? Theme.textSecondary : Theme.badText)
                Text(report.offer.map(Format.dollars) ?? "Hold your offer")
                    .font(.system(size: report.offer == nil ? 32 : 56, weight: .semibold, design: .serif))
                    .monospacedDigit()
                Text("Asking \(Format.dollars(asking)) · \(precheck.verdict(for: asking).label)")
                    .font(.system(size: 11))
                    .foregroundStyle(Theme.textSecondary)
                    .padding(.top, 4)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            VStack(spacing: 0) {
                pdfRow("Private sale", Format.range(report.privateLow, report.privateHigh))
                pdfRow("Trade-in", Format.range(report.tradeInLow, report.tradeInHigh))
                pdfRow("Condition", "\(report.condition), from \(check.photosTaken) photos", last: true)
            }
            .frame(maxWidth: .infinity)
        }
        .padding(.top, 20)
    }

    private func details(report: Report, precheck: Precheck) -> some View {
        HStack(alignment: .top, spacing: 36) {
            VStack(alignment: .leading, spacing: 0) {
                Text("Checks").font(.system(size: 16, weight: .semibold, design: .serif)).padding(.bottom, 4)
                ForEach(report.checks) { item in
                    HStack(alignment: .top, spacing: 8) {
                        Image(systemName: item.state.symbol)
                            .font(.system(size: 10, weight: .bold))
                            .foregroundStyle(item.state.tone.text)
                            .frame(width: 14)
                            .padding(.top, 2)
                        Text("\(Text(item.title).fontWeight(.semibold)). \(item.detail)")
                    }
                    .font(.system(size: 11.5))
                    .padding(.vertical, 6)
                }
                if let flag = report.redFlag {
                    Text(flag.detail).font(.system(size: 11.5)).foregroundStyle(Theme.badText).padding(.top, 4)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            VStack(alignment: .leading, spacing: 8) {
                Text("What owners report").font(.system(size: 16, weight: .semibold, design: .serif)).padding(.bottom, -4)
                if let complaints = precheck.complaints {
                    Text("\(Text("\(Format.number(complaints.total)) owner complaints").fontWeight(.semibold)) about the \(check.listing.shortTitle), \(Format.number(complaints.topAreaCount)) of them about the \(complaints.topArea).")
                } else {
                    Text("\(Text("No complaint records found.").fontWeight(.semibold)) That can mean missing records.")
                }
                if let testDrive = precheck.testDrive.first {
                    Text("\(Text("On the test drive:").fontWeight(.semibold)) \(testDrive)")
                }
                if let question = precheck.questions.first {
                    Text("\(Text("Ask the seller:").fontWeight(.semibold)) \(question)")
                }
            }
            .font(.system(size: 11.5))
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.top, 18)
    }

    private func pdfRow(_ label: String, _ value: String, last: Bool = false) -> some View {
        VStack(spacing: 0) {
            HStack {
                Text(label)
                Spacer()
                Text(value).fontWeight(.semibold).monospacedDigit()
            }
            .font(.system(size: 11.5))
            .padding(.vertical, 7)
            if !last { Rectangle().fill(Color(hex: 0xE2E2E8)).frame(height: 1) }
        }
    }

    private var footer: some View {
        VStack(spacing: 0) {
            Rectangle().fill(rule).frame(height: 1)
            HStack(alignment: .top) {
                Text("Prices from past sales. Complaints and recalls from NHTSA and Transport Canada. An estimate, not a mechanical inspection.")
                Spacer(minLength: 16)
                Text("Page 1 of 1")
            }
            .font(.system(size: 9))
            .foregroundStyle(Theme.textSecondary)
            .padding(.top, 10)
        }
    }

    private var meta: String {
        var parts: [String] = []
        if let kilometres = check.listing.kilometres { parts.append(Format.km(kilometres)) }
        if !check.listing.location.isEmpty { parts.append(check.listing.location) }
        parts.append("\(check.listing.seller) seller")
        if let vin = check.vin { parts.append("VIN \(vin.prefix(8))•••••••••") }
        return parts.joined(separator: " · ")
    }
}
