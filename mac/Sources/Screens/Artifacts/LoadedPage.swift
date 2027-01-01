// One version of a page a model wrote, behind the walls: its view, its rows,
// and what goes wrong in it.

import AppKit
import Core
import LinkRecords
import WebKit

/// One version of a page a model wrote.
@MainActor final class LoadedPage {
    let html: String
    let version: Int
    /// The tab it is in. Nil in an artifact without tabs.
    let tab: PartId?
    /// The sheet the page names for its rows.
    let sheet: ArtifactId?
    let walled: WalledPage
    let rows: PageRows
    let numbers: PageNumbers
    let breaks = PageBreaks()

    /// A page with no `acts` can't save. `beside` is another script of the
    /// app's own for it, `timeLimit` is how long such a script may take to
    /// answer, `writes` puts words in the message box beside the page, and
    /// `proposes` asks the owner about what the page would do in an account.
    init(
        _ html: String, of artifact: ArtifactId, tab: PartId? = nil, version: Int,
        in sheet: ArtifactId? = nil,
        loader: ReadLoader, acts: ActRunner?, beside other: PageScript? = nil,
        timeLimit: Duration = .seconds(10),
        writes: (@MainActor (String) -> Void)? = nil, proposes: PageProposes? = nil
    ) {
        self.html = html
        self.version = version
        self.tab = tab
        self.sheet = sheet
        // A page that saves does it into the sheet the newest version names, so
        // it reads that one. One that only reads has the sheet it was made for.
        let rows = PageRows(
            artifact, tab: tab, version: acts == nil ? version : nil, in: sheet, loader: loader,
            acts: acts)
        rows.writes = writes
        rows.proposes = proposes
        self.rows = rows
        let numbers = PageNumbers(artifact, tab: tab, loader: loader)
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
        guard let made = try? await view.pdf(configuration: settings) else { return nil }
        return Self.onlyWhatIsDrawn(of: made)
    }

    /// The PDF drawn anew. In the app a pressed link opens nothing. In a PDF
    /// it would open an address the page made up, with whatever it wrote into
    /// it, and newer versions of macOS keep the address in a second place too.
    private static func onlyWhatIsDrawn(of made: Data) -> Data? {
        let drawn = NSMutableData()
        guard let source = CGDataProvider(data: made as CFData),
            let document = CGPDFDocument(source), document.numberOfPages > 0,
            let target = CGDataConsumer(data: drawn),
            let context = CGContext(consumer: target, mediaBox: nil, nil)
        else { return nil }
        for number in 1...document.numberOfPages {
            guard let page = document.page(at: number) else { return nil }
            var box = page.getBoxRect(.mediaBox)
            context.beginPage(mediaBox: &box)
            context.drawPDFPage(page)
            context.endPage()
        }
        context.closePDF()
        return drawn as Data
    }

    private func pause(_ time: Duration) async { try? await Task.sleep(for: time) }
}
