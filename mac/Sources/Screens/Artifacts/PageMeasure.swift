// Lays an artifact out in a page no one sees, for the service: it checks a
// deck this way before a chat says that it is done, and makes a PowerPoint
// file from what is measured. The page has the same walls as every other. It
// also places a document's diagrams, for a Word file.

import Core
import PDFKit
import WebKit

/// Answers the service's asks for a layout, for the app's whole run.
@MainActor func layPagesOut(for app: OwnersApp) async {
    let loader = app.main.loader
    await PageLayoutDesk(
        loader: loader, acts: app.acts,
        measure: {
            $0.artifact.type == .page ? await tried($0, loader: loader) : await measured($0)
        }
    ).run()
}

/// Where everything on an artifact's page is, as JSON, or nil when it can't be
/// laid out or takes too long. A document needs no page: its diagrams are
/// placed by the code that draws them.
@MainActor func measured(
    _ shown: ShownArtifact, within limit: Duration = .seconds(5)
) async -> String? {
    if shown.artifact.type == .document {
        return await DocumentDiagram.places(in: shown, within: limit)
    }
    guard shown.artifact.type == .slides, let html = ArtifactPages.text(of: shown) else {
        return nil
    }
    let page = PageFonts.added(to: html, look: shown.look)
    return await withSlidesOutOfSight(page, within: limit) { page in
        try? await page.call("slides", of: "measure")
    }
}

/// The slides as a PDF, each on a page of its own, or nil when it can't be
/// made. `html` is the page that shows them.
@MainActor func slidesPdf(of html: String, within limit: Duration = .seconds(20)) async -> Data? {
    let end = ContinuousClock.now + limit
    return await withSlidesOutOfSight(html, within: limit) { page in
        guard let view = page.view, let text = try? await page.call("count", of: "measure"),
            let count = Int(text), count > 0
        else { return nil }
        let whole = PDFDocument()
        for number in 0..<count {
            guard ContinuousClock.now < end else { return nil }
            let settings = WKPDFConfiguration()
            settings.rect = slideRect.offsetBy(dx: 0, dy: slideRect.height * CGFloat(number))
            guard let made = try? await view.pdf(configuration: settings),
                let slide = PDFDocument(data: made)?.page(at: 0)
            else { return nil }
            whole.insert(slide, at: number)
        }
        return whole.dataRepresentation()
    }
}

/// One slide as large as it is drawn.
private let slideRect = CGRect(x: 0, y: 0, width: 1920, height: 1080)

/// Does something with all the slides, one under the other with their charts
/// drawn, in a page nobody sees. Nil when they can't be laid out in time.
@MainActor private func withSlidesOutOfSight<Found>(
    _ html: String, within limit: Duration, _ work: @MainActor (WalledPage) async -> Found?
) async -> Found? {
    let page = WalledPage(
        scripts: [SlidesScripts.charts, SlidesScripts.measure], timeLimit: limit)
    // A page that is still at work when its time is over stops here.
    defer { page.close() }
    await page.show(html)
    // WebKit slows a page nobody sees, unless told otherwise.
    page.view?.configuration.preferences.inactiveSchedulingPolicy = .none
    // The size of one slide: what lies under a word is only known for a place
    // that the page shows.
    page.view?.frame = slideRect
    guard await page.opened(within: limit) else { return nil }
    _ = try? await page.call("draw", of: "charts")
    return await work(page)
}
