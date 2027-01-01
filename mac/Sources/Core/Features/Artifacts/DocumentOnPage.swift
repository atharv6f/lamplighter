// A document while its page is open: what is typed on the page, taken to the
// service, and what the page is told back.

import Foundation
import LinkRecords
import Words

/// A document while its page is open.
@MainActor public final class DocumentOnPage: ArtifactOnPage {
    /// The name of the page's script.
    public static let scriptName = DocumentScript.name
    /// The page's script.
    public static let script = DocumentScript.source

    private var shown: ShownArtifact
    /// What was typed and isn't on its way to the service yet.
    private var draft: DocumentSaid?
    /// The last save, and what came of it once it is known.
    private var last: (said: DocumentSaid, end: Task<End, Never>)?

    private let loader: ReadLoader
    private let acts: ActRunner
    /// Shows another tab of the artifact.
    private let openTab: @MainActor (PartId) -> Void
    /// Reads the document again and gives it as it is now.
    private let readAgain: @MainActor () async -> ShownArtifact?

    /// What came of a save.
    private enum End {
        case saved(DocumentSaved)
        case refused(DocumentRefused)
    }

    /// A document of a source that takes acts.
    public init(
        _ shown: ShownArtifact, loader: ReadLoader, acts: ActRunner,
        openTab: @escaping @MainActor (PartId) -> Void = { _ in },
        readAgain: @escaping @MainActor () async -> ShownArtifact?
    ) {
        self.shown = shown
        self.loader = loader
        self.acts = acts
        self.openTab = openTab
        self.readAgain = readAgain
    }

    /// The whole page for a version.
    public func page(of shown: ShownArtifact) -> String {
        DocumentPage.text(of: shown.parts, look: shown.look, version: shown.version)
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) { self.shown = shown }

    /// The style of its version's look.
    public var style: String? { DocumentStyle.text(shown.look) }

    /// Has the page say what its version says.
    public var filled: ToldPage {
        Self.told(
            "fill",
            DocumentFill(
                version: shown.version,
                text: DocumentPage.content(of: shown.parts, look: shown.look),
                clash: ArtifactWords.bothWereKept.text))
    }

    /// Keeps what was typed, and saves it once the page says so. The page
    /// waits for the answer before it asks for the next save.
    public func hear(_ text: String) async -> ToldPage? {
        if let tab = shown.tab(askedBy: text) {
            openTab(tab)
            return nil
        }
        if let pressed = try? JSONDecoder().decode(PressedNumber.self, from: Data(text.utf8)) {
            return Self.told("source", await source(of: pressed.number))
        }
        guard let said = DocumentSaid(text) else { return nil }
        guard said.done else {
            draft = said.typed.isEmpty ? nil : said
            return nil
        }
        draft = nil
        let end = Task { await save(said.typed, in: said.version) }
        last = (said, end)
        switch await end.value {
        case .saved(let saved):
            if saved.version != said.version { _ = await readAgain() }
            return Self.told("saved", saved)
        case .refused(let refused):
            return Self.told("refused", refused)
        }
    }

    /// Saves what was typed since the last save. The page is about to close
    /// and can't ask for it any more, so nobody sees a clash. The words are
    /// then put beside the ones that somebody else wrote.
    public func leaves() async {
        let end = await last?.end.value
        guard let draft else { return }
        self.draft = nil
        var typed = draft.typed
        var version = draft.version
        // It was typed while the last save was on its way.
        if draft.follows, let last {
            switch end {
            case .saved(let saved):
                typed = DocumentLeft.named(typed, last.said.names, saved.added)
                version = saved.version
            default: typed = DocumentLeft.together(last.said, then: typed)
            }
        }
        guard case .refused(let refused) = await save(typed, in: version), refused.changed,
            let now = await readAgain()
        else { return }
        let beside = DocumentLeft.beside(typed, in: Set(now.parts.map(\.id)))
        if !beside.isEmpty { _ = await save(beside, in: now.version) }
    }

    /// Where a number comes from that follows a sheet in another tab.
    private func source(of number: String) async -> NumberSource {
        let params = SheetBehindParams(
            artifact: shown.artifact.id, version: shown.version, part: number)
        guard case .answered(let found) = await loader.readOnce(Calls.sheetBehind, params),
            let tab = shown.tabs.first(where: { $0.id == found.tab })
        else {
            return NumberSource(number: number, title: SheetWords.couldNotWorkOut.text)
        }
        return NumberSource(
            number: number, title: TabWords.source(found.name, in: tab.name),
            line: TabWords.follows(tab.name), open: TabWords.open(tab.name), tab: tab.id.rawValue)
    }

    private func save(_ typed: [DocumentTyped], in version: Int) async -> End {
        let control = acts.control(for: Calls.documentType)
        await control.press(
            DocumentTypeParams(
                artifact: shown.artifact.id, version: version, tab: shown.tab, typed: typed))
        if case .done = control.state, let result = control.result {
            // A version in between holds what somebody else did.
            return .saved(
                DocumentSaved(
                    version: result.version, added: result.added,
                    holdsMore: result.version > version + 1))
        }
        if control.state.screenReadsAgain { _ = await readAgain() }
        return .refused(
            DocumentRefused(
                text: Self.notSaved(control.state), changed: control.state.foundItChanged))
    }

    private static func told(_ function: String, _ value: some Encodable) -> ToldPage {
        // These are texts and numbers, which can always be written.
        let data = (try? JSONEncoder().encode(value)) ?? Data()
        return ToldPage(function: function, text: String(decoding: data, as: UTF8.self))
    }

    /// Why the typing isn't saved. The service's own words say what was wrong.
    private static func notSaved(_ state: ActState) -> String {
        if state.foundItChanged { return ArtifactWords.changedWhileTyping.text }
        return switch state {
        case .refused(let refused):
            refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): ActWords.notRunning.text
        default: ActWords.notConfirmed.text + "."
        }
    }
}
