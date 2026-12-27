// A document while its page is open: what is typed on the page, taken to the
// service, and what the page is told back.

import LinkRecords
import Words

/// A document while its page is open.
@MainActor public final class DocumentOnPage: ArtifactOnPage {
    /// The name of the page's script.
    public static let scriptName = DocumentScript.name
    /// The page's script.
    public static let script = DocumentScript.source

    private var shown: ShownArtifact
    /// The version the next typing is worked out on: the one shown, or a later
    /// one that differs from it only by what was typed here.
    private var known: Int
    /// What was typed and isn't on its way to the service yet.
    private var draft: [DocumentTyped] = []

    private let acts: ActRunner
    /// Reads the document again.
    private let readAgain: @MainActor () async -> Void

    /// A document of a source that takes acts.
    public init(
        _ shown: ShownArtifact, acts: ActRunner,
        readAgain: @escaping @MainActor () async -> Void
    ) {
        self.shown = shown
        self.acts = acts
        self.readAgain = readAgain
        known = shown.version
    }

    /// The whole page for a version.
    public func page(of shown: ShownArtifact) -> String {
        DocumentPage.text(of: shown.parts, look: shown.look)
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) {
        self.shown = shown
        known = max(known, shown.version)
    }

    /// Has the page say what its version says.
    public var filled: ToldPage {
        ToldPage(function: "fill", text: DocumentPage.content(of: shown.parts))
    }

    /// Keeps what was typed, and saves it once the page says so. The page
    /// waits for the answer before it asks for the next save.
    public func hear(_ text: String) async -> ToldPage? {
        guard let said = DocumentSaid(text) else { return nil }
        draft = said.done ? [] : said.typed
        guard said.done else { return nil }
        return await save(said.typed)
    }

    /// Saves what was typed since the last save. The page is about to close
    /// and can't ask for it any more.
    public func leaves() async {
        let typed = draft
        draft = []
        if !typed.isEmpty { _ = await save(typed) }
    }

    private func save(_ typed: [DocumentTyped]) async -> ToldPage? {
        let control = acts.control(for: Calls.documentType)
        await control.press(
            DocumentTypeParams(artifact: shown.artifact.id, version: known, typed: typed))
        guard case .done = control.state, let version = control.result?.version else {
            if control.state.screenReadsAgain { await readAgain() }
            return ToldPage(function: "refused", text: Self.notSaved(control.state))
        }
        // The words were there already, written in another way.
        if version <= shown.version { return filled }
        // A version in between holds what somebody else did, which is not on
        // the page. The next typing must still be compared with it.
        if version == known + 1 { known = version }
        await readAgain()
        return nil
    }

    /// Why the typing isn't saved. The service's own words say what was wrong.
    private static func notSaved(_ state: ActState) -> String {
        switch state {
        case .refused(let refused) where refused.refusal?.reason == changed:
            ArtifactWords.changedWhileTyping.text
        case .refused(let refused):
            refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): ActWords.notRunning.text
        default: ActWords.notConfirmed.text + "."
        }
    }

    private static let changed = "changed_since_shown"
}
