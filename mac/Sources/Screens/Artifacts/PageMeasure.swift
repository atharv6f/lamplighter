// Lays an artifact out in a page no one sees, for the service: it checks a
// deck this way before a chat says that it is done, and makes a PowerPoint
// file from what is measured. The page has the same walls as every other.

import Core
import WebKit

/// Answers the service's asks for a layout, for the app's whole run.
@MainActor func layPagesOut(for app: OwnersApp) async {
    await PageLayoutDesk(
        loader: app.main.loader, acts: app.acts, measure: { await measured($0) }
    ).run()
}

/// Where everything on an artifact's page is, as JSON, or nil when it can't be
/// laid out or takes too long. Only slides are measured so far.
@MainActor func measured(
    _ shown: ShownArtifact, within limit: Duration = .seconds(12)
) async -> String? {
    guard shown.artifact.type == .slides, let html = ArtifactPages.text(of: shown) else {
        return nil
    }
    let page = WalledPage(scripts: [SlidesScripts.charts, SlidesScripts.measure])
    return await within(
        limit,
        {
            await page.show(html)
            // The size of one slide: what lies under a word is only known for
            // a place that the page shows. WebKit slows a page nobody sees,
            // unless told otherwise.
            page.view?.configuration.preferences.inactiveSchedulingPolicy = .none
            page.view?.frame = CGRect(x: 0, y: 0, width: 1920, height: 1080)
            while page.state == .opening {
                guard (try? await Task.sleep(for: .milliseconds(20))) != nil else { return nil }
            }
            _ = try? await page.call("draw", of: "charts")
            return try? await page.call("slides", of: "measure")
        },
        late: { page.close() })
}
