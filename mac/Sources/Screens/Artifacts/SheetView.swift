// A sheet in the app: its page, with the app's own script in it.

import Core
import SwiftUI

/// A sheet in the app.
struct SheetView: View {
    /// What the page has to say, and whether it can be told yet.
    private struct Moment: Equatable {
        let version: Int
        let isOpen: Bool
    }

    let shown: ShownArtifact
    @State private var page: SheetWebPage
    /// The page as it was loaded. A later version goes into the page that is
    /// there, so it stays where it was scrolled to.
    @State private var html: String

    init(shown: ShownArtifact, sheet: SheetOnPage) {
        self.shown = shown
        _page = State(initialValue: SheetWebPage(sheet))
        _html = State(initialValue: Self.text(of: shown, canWrite: sheet.canWrite))
    }

    private static func text(of shown: ShownArtifact, canWrite: Bool) -> String {
        SheetPage.text(of: shown.tables, look: shown.look, canWrite: canWrite)
    }

    var body: some View {
        WalledPageView(html: html, page: page.walled)
            // A look is written into the page's style, so a new one loads anew.
            .onChange(of: shown.look) {
                html = Self.text(of: shown, canWrite: page.canWrite)
            }
            .task(id: Moment(version: shown.version, isOpen: page.walled.state == .open)) {
                await page.show(shown)
            }
    }
}

/// A sheet's page behind the walls, and the sheet it is of.
@MainActor final class SheetWebPage {
    let walled: WalledPage
    private let sheet: SheetOnPage

    init(_ sheet: SheetOnPage) {
        self.sheet = sheet
        // The script lives as long as the page, and the page's keeper is not
        // made yet when the script is.
        let keeper = Keeper()
        walled = WalledPage(scripts: [
            PageScript(name: SheetScript.name, source: SheetScript.source) { text in
                keeper.page?.hear(text)
            }
        ])
        keeper.page = self
    }

    var canWrite: Bool { sheet.canWrite }

    /// Has the page say what this version says, once it is open.
    func show(_ shown: ShownArtifact) async {
        sheet.shows(shown)
        guard walled.state == .open else { return }
        await tell(sheet.filled)
    }

    private func hear(_ text: String) {
        Task {
            guard let told = await sheet.hear(text) else { return }
            await tell(told)
        }
    }

    private func tell(_ told: SheetOnPage.Told) async {
        // A page that closed meanwhile has nobody to tell. One that opens
        // again is given the sheet as it then is.
        _ = try? await walled.call(told.function, of: SheetScript.name, with: told.text)
    }

    private final class Keeper {
        weak var page: SheetWebPage?
    }
}
