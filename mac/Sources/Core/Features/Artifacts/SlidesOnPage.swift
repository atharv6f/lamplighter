// Slides while their page is open: what you drag, color, type or add on the
// page, taken to the service, and what the page is told back.

import Foundation
import LinkRecords
import Words

/// Slides while their page is open.
@MainActor public final class SlidesOnPage: ArtifactOnPage {
    /// The name of the page's script.
    public static let scriptName = SlidesScript.name
    /// The page's script.
    public static let script = SlidesScript.source

    /// A version is filled in with its whole style.
    public let style: String? = nil

    private var shown: ShownArtifact
    /// The words that are being typed, until the page says they are done.
    private var draft: SlidesSaid?
    /// The version each box was saved in from here with the words that the
    /// page has.
    private var savedIn: [String: Int] = [:]
    /// The version up to which nobody but the page changed anything since the
    /// one it shows.
    private var ownUpTo = 0
    /// The newest version saved from here.
    private var newest = 0
    /// The last change, which the next one waits for.
    private var last: Task<SlidesAnswer, Never>?

    private let acts: ActRunner?
    private let hasChat: Bool
    /// Reads the slides again and gives them as they are now.
    private let readAgain: @MainActor () async -> ShownArtifact?

    /// Slides of a source. One that only reads has no `acts`, and its slides
    /// can't be changed. With no chat beside them, nobody is there to ask for a
    /// change.
    public init(
        _ shown: ShownArtifact, acts: ActRunner?, hasChat: Bool = true,
        readAgain: @escaping @MainActor () async -> ShownArtifact?
    ) {
        self.shown = shown
        self.acts = acts
        self.hasChat = hasChat
        self.readAgain = readAgain
    }

    /// The whole page for a version.
    public func page(of shown: ShownArtifact) -> String { ArtifactPages.text(of: shown) ?? "" }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) { self.shown = shown }

    /// Has the page say what its version says. The page keeps it until all
    /// that was changed there is saved.
    public var filled: ToldPage {
        Self.told(
            "fill",
            SlidesFill(
                version: shown.version, text: page(of: shown),
                words: acts == nil
                    ? nil : SlidesWords.onPage.filter { hasChat || $0.key != "say" }))
    }

    /// Saves what the page's script says was changed, one change after the
    /// other in the order they were made.
    public func hear(_ text: String) async -> ToldPage? {
        guard let said = SlidesSaid(text), let acts else { return nil }
        if said.change == .draft {
            draft = said.html == nil ? nil : said
            return nil
        }
        // A box may still be typed in while its last move is saved.
        if said.change != .arrange, said.part == draft?.part { draft = nil }
        var answer = await saved(said, by: acts)
        answer.id = said.id
        return Self.told("answered", answer)
    }

    /// Saves what is still typed when the page closes. Nobody is there to
    /// read a note any more.
    public func leaves() async {
        _ = await last?.value
        guard let draft, let acts else { return }
        self.draft = nil
        _ = await saved(draft, by: acts)
    }

    private func saved(_ said: SlidesSaid, by acts: ActRunner) async -> SlidesAnswer {
        let before = last
        let saving = Task {
            _ = await before?.value
            return await save(said, by: acts)
        }
        last = saving
        return await saving.value
    }

    private func save(_ said: SlidesSaid, by acts: ActRunner) async -> SlidesAnswer {
        guard let asked = said.asked else { return SlidesAnswer(undo: true) }
        var madeOn = version(for: said)
        var state = await press(asked, on: madeOn, by: acts)
        var note: String?
        if Self.isChanged(state), said.change != .remove, let now = await readAgain() {
            if said.hasWords {
                guard now.parts.contains(where: { $0.id == said.part }) else {
                    return SlidesAnswer(
                        note: SlidesWords.gone.text + said.typedWords, undo: true)
                }
                note = SlidesWords.bothChanged.text
            }
            madeOn = now.version
            state = await press(asked, on: madeOn, by: acts)
        }
        guard case .saved(let version) = state else {
            if case .refused(let state) = state, state.screenReadsAgain { _ = await readAgain() }
            return SlidesAnswer(note: Self.why(state) + said.typedWords, undo: true)
        }
        newest = max(newest, version)
        let isOwn = version == madeOn + 1 && madeOn == max(ownUpTo, said.version)
        if isOwn { ownUpTo = version }
        // A move goes on whatever words are there by now, which may be ones
        // that the page doesn't show yet.
        if let part = said.part, isOwn || said.hasWords { savedIn[part] = version }
        if version > shown.version { _ = await readAgain() }
        return SlidesAnswer(version: version, note: note)
    }

    /// The version to make a change on. New words go on the version they were
    /// typed in, so that nobody else's are lost without a word. A place or a
    /// color goes with whatever the words are by now.
    private func version(for said: SlidesSaid) -> Int {
        if said.hasWords || said.change == .remove {
            return max(said.version, ownUpTo, said.part.flatMap { savedIn[$0] } ?? 0)
        }
        return max(shown.version, newest)
    }

    private enum End {
        case saved(Int)
        case refused(ActState)
    }

    private func press(_ asked: ArtifactChangeAsked, on version: Int, by acts: ActRunner) async
        -> End
    {
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: version, changes: [asked]))
        if case .done = control.state, let result = control.result {
            return .saved(result.version)
        }
        return .refused(control.state)
    }

    private static func isChanged(_ end: End) -> Bool {
        guard case .refused(.refused(let refused)) = end else { return false }
        return refused.refusal?.reason == "changed_since_shown"
    }

    private static func why(_ end: End) -> String {
        guard case .refused(let state) = end else { return "" }
        switch state {
        case .refused(let refused):
            return refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): return ActWords.notRunning.text
        default: return ActWords.notConfirmed.text + "."
        }
    }

    private static func told(_ function: String, _ value: some Encodable) -> ToldPage {
        // These are texts and numbers, which can always be written.
        let data = (try? JSONEncoder().encode(value)) ?? Data()
        return ToldPage(function: function, text: String(decoding: data, as: UTF8.self))
    }
}

extension SlidesSaid {
    /// Whether it holds words that were typed.
    fileprivate var hasWords: Bool { change == .write || change == .draft }

    /// The typed words, to show beside why they aren't saved. They would be
    /// lost otherwise.
    fileprivate var typedWords: String {
        guard hasWords, let html else { return "" }
        let words = html.replacing(/<[^>]*>/, with: " ")
            .replacing("&lt;", with: "<").replacing("&gt;", with: ">").replacing("&amp;", with: "&")
            .split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return " You typed: “\(words)”"
    }
}
