// A sheet while its page is open: what the owner does on the page, taken to
// the service, and what the page is told back.

import LinkRecords
import Words

/// A sheet while its page is open.
@MainActor public final class SheetOnPage {
    /// A function of the page's script, and the text it takes.
    public struct Told: Sendable, Equatable {
        /// The function's name.
        public let function: String
        /// The text it takes.
        public let text: String
    }

    /// The version on the page.
    public var shown: ShownArtifact

    private let loader: ReadLoader

    /// A sheet of a source.
    public init(_ shown: ShownArtifact, loader: ReadLoader) {
        self.shown = shown
        self.loader = loader
    }

    /// Does what the page's script says the owner did. It gives what to tell
    /// the page, or nil when the page has no such thing.
    public func hear(_ text: String) async -> Told? {
        switch SheetSaid(text, in: shown.tables) {
        case .pressed(let part): await behind(part)
        case .wrote, nil: nil
        }
    }

    /// Reads what is behind a number, at the version on the page: the owner
    /// pressed the number that stands there.
    private func behind(_ part: String) async -> Told {
        let params = SheetBehindParams(
            artifact: shown.artifact.id, version: shown.version, part: part)
        let answer = await loader.client.read(Calls.sheetBehind, params) { _ in }
        guard case .answered(let found) = answer else {
            return Told(
                function: "refused",
                text: SheetScript.why(part, SheetWords.couldNotWorkOut.text))
        }
        return Told(function: "behind", text: SheetScript.card(part, found))
    }
}
