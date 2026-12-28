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

    private let acts: ActRunner
    /// Reads the document again and gives it as it is now.
    private let readAgain: @MainActor () async -> ShownArtifact?

    /// What came of a save.
    private enum End {
        case saved(DocumentSaved)
        case refused(DocumentRefused)
    }

    /// A document of a source that takes acts.
    public init(
        _ shown: ShownArtifact, acts: ActRunner,
        readAgain: @escaping @MainActor () async -> ShownArtifact?
    ) {
        self.shown = shown
        self.acts = acts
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

    private func save(_ typed: [DocumentTyped], in version: Int) async -> End {
        let control = acts.control(for: Calls.documentType)
        await control.press(
            DocumentTypeParams(artifact: shown.artifact.id, version: version, typed: typed))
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
                text: Self.notSaved(control.state), changed: Self.isChanged(control.state)))
    }

    private static func told(_ function: String, _ value: some Encodable) -> ToldPage {
        // These are texts and numbers, which can always be written.
        let data = (try? JSONEncoder().encode(value)) ?? Data()
        return ToldPage(function: function, text: String(decoding: data, as: UTF8.self))
    }

    /// Why the typing isn't saved. The service's own words say what was wrong.
    private static func notSaved(_ state: ActState) -> String {
        if isChanged(state) { return ArtifactWords.changedWhileTyping.text }
        return switch state {
        case .refused(let refused):
            refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): ActWords.notRunning.text
        default: ActWords.notConfirmed.text + "."
        }
    }

    private static func isChanged(_ state: ActState) -> Bool {
        guard case .refused(let refused) = state else { return false }
        return refused.refusal?.reason == "changed_since_shown"
    }
}
