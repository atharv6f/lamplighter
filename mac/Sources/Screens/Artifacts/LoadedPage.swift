// One version of a page a model wrote, behind the walls: its view, its rows,
// and what goes wrong in it.

import AppKit
import Core
import LinkRecords
import PDFKit
import WebKit

/// One version of a page a model wrote.
@MainActor final class LoadedPage {
    let html: String
    let version: Int
    let walled: WalledPage
    let rows: PageRows
    let numbers: PageNumbers
    let breaks = PageBreaks()

    /// A page with no `acts` can't save. `beside` is another script of the
    /// app's own for it, `timeLimit` is how long such a script may take to
    /// answer, and `writes` puts words in the message box beside the page.
    init(
        _ html: String, of artifact: ArtifactId, version: Int, loader: ReadLoader,
        acts: ActRunner?, beside other: PageScript? = nil, timeLimit: Duration = .seconds(10),
        writes: (@MainActor (String) -> Void)? = nil
    ) {
        self.html = html
        self.version = version
        // A page that saves does it into the sheet the newest version names, so
        // it reads that one. One that only reads has the sheet it was made for.
        let rows = PageRows(
            artifact, version: acts == nil ? version : nil, loader: loader, acts: acts)
        rows.writes = writes
        self.rows = rows
        let numbers = PageNumbers(artifact, loader: loader)
        self.numbers = numbers
        let door = PageDoor()
        let watch = PageScript(
            name: PageScripting.watch, source: PageScripting.inTheAppsWorld
        ) { [weak rows, weak numbers] said in
            if said == PageScripting.pressed { return rows?.pressed() ?? () }
            if said == PageScripting.pressBegan { return rows?.pressBegan() ?? () }
            Task { await numbers?.hear(said) }
        }
        walled = WalledPage(
            scripts: [watch] + (other.map { [$0] } ?? []), door: door, timeLimit: timeLimit)
        door.heard = { [weak breaks, weak rows] text in
            guard let breaks, let rows else { return .refused("") }
            return breaks.hear(text) ? .done("null") : await rows.answer(text)
        }
        rows.changed = { [weak walled] in walled?.tellRowsChanged() }
    }

    /// Opens the page where nobody sees it, and says whether it opened in
    /// time and has drawn its first rows.
    func opensOutOfSight(size: CGSize, within limit: Duration = .seconds(8)) async -> Bool {
        await walled.open(html)
        // WebKit slows a page nobody sees, unless told otherwise.
        walled.view?.configuration.preferences.inactiveSchedulingPolicy = .none
        walled.view?.frame = CGRect(origin: .zero, size: size)
        guard await walled.opened(within: limit) else { return false }
        await pause(.milliseconds(300))
        for _ in 0..<40 where rows.waiting > 0 { await pause(.milliseconds(50)) }
        await pause(.milliseconds(200))
        return walled.state == .open
    }

    /// The whole page as one long PDF page, or nil when it can't be made.
    func pdf() async -> Data? {
        guard let view = walled.view,
            let height = try? await walled.call("height", of: PageScripting.watch),
            let points = Double(height), points > 0
        else { return nil }
        let settings = WKPDFConfiguration()
        settings.rect = CGRect(x: 0, y: 0, width: view.bounds.width, height: points)
        guard let made = try? await view.pdf(configuration: settings),
            let document = PDFDocument(data: made)
        else { return nil }
        for index in 0..<document.pageCount {
            guard let page = document.page(at: index) else { continue }
            // In the app a pressed link opens nothing. In a PDF it would open
            // an address the page made up, with whatever it wrote into it.
            for each in page.annotations { page.removeAnnotation(each) }
        }
        return document.dataRepresentation()
    }

    private func pause(_ time: Duration) async { try? await Task.sleep(for: time) }
}
