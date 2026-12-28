// Lays an artifact out in a page no one sees, for the service: it checks a
// deck this way before a chat says that it is done, and makes a PowerPoint
// file from what is measured. The page has the same walls as every other. It
// also places a document's diagrams, for a Word file.

import Core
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
    let page = WalledPage(
        scripts: [SlidesScripts.charts, SlidesScripts.measure], timeLimit: limit)
    // A page that is still at work when its time is over stops here.
    defer { page.close() }
    await page.show(html)
    // WebKit slows a page nobody sees, unless told otherwise.
    page.view?.configuration.preferences.inactiveSchedulingPolicy = .none
    // The size of one slide: what lies under a word is only known for a place
    // that the page shows.
    page.view?.frame = CGRect(x: 0, y: 0, width: 1920, height: 1080)
    guard await page.opened(within: limit) else { return nil }
    _ = try? await page.call("draw", of: "charts")
    return try? await page.call("slides", of: "measure")
}
