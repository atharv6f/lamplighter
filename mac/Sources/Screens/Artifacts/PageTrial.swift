// Tries a page out of sight for the service, before a chat says it is done:
// whether its script stops, whether it shows anything, and whether it fits.

import Core
import Foundation
import LinkRecords
import WebKit

/// What goes wrong in a page as it opens, as JSON, or nil when it can't be
/// tried. It gets its rows and can't save any. Nothing on it is pressed.
@MainActor func tried(_ shown: ShownArtifact, loader: ReadLoader) async -> String? {
    guard let html = ArtifactPages.text(of: shown) else { return nil }
    let page = LoadedPage(
        html, of: shown.artifact.id, tab: shown.tab, version: shown.version, loader: loader,
        acts: nil, timeLimit: .seconds(2))
    // A page that is still at work when its time is over stops here.
    defer { page.walled.close() }
    let opened = await page.opensOutOfSight(size: CGSize(width: 900, height: 800))
    var found: [PageBreak]
    if opened {
        found = await page.looked()
    } else if page.walled.state == .opening {
        found = [PageBreak(kind: "stuck")]
    } else {
        return nil
    }
    if html.contains("lamplighter.rows("), !page.rows.wereAsked {
        found.append(PageBreak(kind: "rows_not_asked"))
    }
    if page.rows.savedByItself { found.append(PageBreak(kind: "saved_by_itself")) }
    found = page.breaks.found + found
    return (try? JSONEncoder().encode(found)).map { String(decoding: $0, as: UTF8.self) }
}

extension LoadedPage {
    /// What is wrong with what the page shows, in the width it opened with and
    /// in the narrowest place the app has for it.
    fileprivate func looked() async -> [PageBreak] {
        guard let look = try? await walled.call("look", of: PageScripting.watch),
            var found = try? JSONDecoder().decode([PageBreak].self, from: Data(look.utf8))
        else { return [PageBreak(kind: "stuck")] }
        walled.view?.frame.size.width = 480
        try? await Task.sleep(for: .milliseconds(200))
        if let wide = try? await walled.call("isWide", of: PageScripting.watch), !wide.isEmpty {
            found.append(PageBreak(kind: wide))
        }
        return found
    }
}
