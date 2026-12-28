// An artifact's page with the app's own script in it, such as a sheet or a
// document that can be typed in.

import Core
import SwiftUI

/// An artifact's page with the app's own script in it.
struct ScriptedPageView: View {
    /// What the page has to say, and whether it can be told yet.
    private struct Moment: Equatable {
        let version: Int
        let isOpen: Bool
    }

    let shown: ShownArtifact
    @State private var page: ScriptedPage
    /// The page as it was loaded. A later version goes into the page that is
    /// there, so it stays where it was scrolled to.
    @State private var html: String

    private let appears: (WalledPage) -> Void

    /// `beside` is another script of the app's own for the same page, and
    /// `appears` is told of the page, so that its functions can be called.
    init(
        shown: ShownArtifact, onPage: some ArtifactOnPage, beside other: PageScript? = nil,
        appears: @escaping (WalledPage) -> Void = { _ in }
    ) {
        self.shown = shown
        self.appears = appears
        _page = State(initialValue: ScriptedPage(onPage, beside: other))
        _html = State(initialValue: PageFonts.added(to: onPage.page(of: shown), look: shown.look))
    }

    var body: some View {
        WalledPageView(html: html, page: page.walled)
            // A look is written into the page's style, so a new one loads anew.
            // What was typed is saved before.
            .onChange(of: shown.look) {
                Task {
                    await page.artifact.leaves()
                    html = PageFonts.added(to: page.artifact.page(of: shown), look: shown.look)
                }
            }
            .task(id: Moment(version: shown.version, isOpen: page.walled.state == .open)) {
                await page.show(shown)
            }
            .onAppear { appears(page.walled) }
            .onDisappear { Task { [artifact = page.artifact] in await artifact.leaves() } }
    }
}

/// A page behind the walls, and the artifact it is of.
@MainActor final class ScriptedPage {
    let walled: WalledPage
    let artifact: any ArtifactOnPage
    private let script: String

    init<OnPage: ArtifactOnPage>(_ artifact: OnPage, beside other: PageScript? = nil) {
        self.artifact = artifact
        script = OnPage.scriptName
        // The script lives as long as the page, and the page's keeper is not
        // made yet when the script is.
        let keeper = Keeper()
        let own = PageScript(name: OnPage.scriptName, source: OnPage.script) { text in
            keeper.page?.hear(text)
        }
        walled = WalledPage(scripts: [own] + (other.map { [$0] } ?? []))
        keeper.page = self
    }

    /// Has the page say what this version says, once it is open.
    func show(_ shown: ShownArtifact) async {
        artifact.shows(shown)
        guard walled.state == .open else { return }
        await tell(artifact.filled)
    }

    private func hear(_ text: String) {
        Task {
            guard let told = await artifact.hear(text) else { return }
            await tell(told)
        }
    }

    private func tell(_ told: ToldPage) async {
        // A page that closed meanwhile has nobody to tell. One that opens
        // again is given the artifact as it then is.
        _ = try? await walled.call(told.function, of: script, with: told.text)
    }

    private final class Keeper {
        weak var page: ScriptedPage?
    }
}
