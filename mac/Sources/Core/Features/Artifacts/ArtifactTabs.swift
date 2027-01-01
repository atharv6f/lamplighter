// The tabs of an artifact while it is open: which one is shown, and what the
// owner does to them. An artifact without tabs is one here too, shown whole.

import LinkRecords
import Observation
import Words

/// The tabs of one open artifact.
@MainActor @Observable public final class ArtifactTabs {
    /// A tab that was just deleted, for as long as that can be taken back here.
    public struct Deleted: Sendable, Equatable {
        /// What stood on it.
        public let name: String
        let tab: PartId
        /// The version without it.
        let version: Int
    }

    /// The tab that is shown, or the whole of an artifact without tabs.
    public private(set) var open: OpenArtifact
    /// Why the last change to the tabs wasn't saved.
    public private(set) var problem: RecordText?
    /// The tab whose name is a field now.
    public private(set) var naming: PartId?
    /// The tab deleted last, until something else is done to them.
    public private(set) var deleted: Deleted?

    /// The artifact.
    @ObservationIgnored public let artifact: ArtifactId
    @ObservationIgnored private let version: Int?
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?
    /// The tabs that were shown before. One that comes back is there at once.
    @ObservationIgnored private var before: [PartId: OpenArtifact] = [:]
    /// The newest of what was shown so far, while the next tab is still read.
    private var last: ShownArtifact?
    /// One change is saved at a time.
    @ObservationIgnored private var isSaving = false

    /// The tabs of an artifact, at a version or as it is now, starting with
    /// `tab` or the first. A source that only reads has no `acts`.
    public init(
        _ artifact: ArtifactId, version: Int? = nil, tab: PartId? = nil, loader: ReadLoader,
        acts: ActRunner?
    ) {
        self.artifact = artifact
        self.version = version
        self.loader = loader
        self.acts = acts
        open = OpenArtifact(artifact, version: version, tab: tab, loader: loader)
    }

    /// Whether the owner can change them.
    public var canChange: Bool { acts != nil }

    /// The newest that is known of the artifact, from the open tab or from the
    /// one shown before it.
    public var newest: ShownArtifact? {
        guard case .shown(let now) = open.state else { return last }
        return now.version >= last?.version ?? 0 ? now : last
    }

    /// The tabs in their order. None when the artifact has none.
    public var tabs: [ArtifactTab] { newest?.tabs ?? [] }

    /// Whether it has this tab now.
    func has(_ tab: PartId) -> Bool { tabs.contains { $0.id == tab } }

    /// Whether a copy that was sent is of the tab shown. One from before there were
    /// tabs belongs with the first, which holds what the artifact held then.
    public func isShown(_ copy: ArtifactSend) -> Bool {
        copy.tab == nil ? chosen == tabs.first?.id : copy.tab == chosen
    }

    /// The tab that is shown, or is being read.
    public var chosen: PartId? {
        if case .shown(let now) = open.state { return now.tab }
        return open.read.tab
    }

    /// The owner pressed a tab, or a button that leads to it.
    public func show(_ tab: PartId) {
        guard tab != chosen else { return }
        last = newest
        if let chosen { before[chosen] = open }
        open =
            before[tab]
            ?? OpenArtifact(artifact, version: version, tab: tab, loader: loader)
        problem = nil
    }

    /// Reads every tab at the version of the one shown. Nil when one can't be
    /// read.
    public func all() async -> [ShownArtifact]? {
        guard case .shown(let now) = open.state else { return nil }
        guard !now.tabs.isEmpty else { return [now] }
        var found: [ShownArtifact] = []
        for tab in now.tabs {
            if tab.id == now.tab {
                found.append(now)
                continue
            }
            let params = ArtifactGetParams(artifact: artifact, version: now.version, tab: tab.id)
            guard case .answered(let first) = await loader.readOnce(Calls.artifactGet, params),
                case .joined(let shown) = await ArtifactPieces.all(
                    startingWith: first, loader: loader)
            else { return nil }
            found.append(shown)
        }
        return found
    }

    // What the owner does to them. Each is saved as the artifact's next
    // version, and the tabs are read again.

    /// Adds an empty tab at the end and shows it, with its name to be typed.
    public func add(_ type: ArtifactType) async {
        let kind = (ArtifactWords.kind(type) ?? TabWords.tab).text
        let name = Self.free(kind, among: tabs.map(\.name))
        guard await save(ArtifactChangeAsked(kind: .addTab, type: type, name: name)) != nil,
            let new = tabs.last
        else { return }
        show(new.id)
        naming = new.id
    }

    /// Adds the same tab once more, right after it, and shows that one.
    public func duplicate(_ tab: PartId) async {
        let old = Set(tabs.map(\.id))
        guard await save(ArtifactChangeAsked(kind: .copyTab, part: tab.rawValue)) != nil,
            let new = tabs.first(where: { !old.contains($0.id) })
        else { return }
        show(new.id)
    }

    /// Turns a tab's name into a field.
    public func beginNaming(_ tab: PartId) {
        guard canChange else { return }
        naming = tab
    }

    /// Gives the tab another name. An empty one, or the same, changes nothing.
    /// One that wasn't saved stays in its field.
    public func name(_ tab: PartId, _ typed: String) async {
        let name = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard naming == tab, let now = tabs.first(where: { $0.id == tab }), !name.isEmpty,
            name != now.name
        else { return stopNaming() }
        let asked = ArtifactChangeAsked(kind: .nameTab, part: tab.rawValue, name: name)
        if await save(asked) != nil, naming == tab { naming = nil }
    }

    /// The owner pressed Escape in the field.
    public func stopNaming() {
        naming = nil
        problem = nil
    }

    /// Moves a tab to a place among them, from 0.
    public func move(_ tab: PartId, to place: Int) async {
        guard let from = tabs.firstIndex(where: { $0.id == tab }), from != place,
            tabs.indices.contains(place)
        else { return }
        let beside = tabs[place].id.rawValue
        _ = await save(
            ArtifactChangeAsked(
                kind: .move, part: tab.rawValue, after: from < place ? beside : nil,
                before: from < place ? nil : beside))
    }

    /// Deletes a tab with all in it. The one before it is shown then.
    public func delete(_ tab: PartId) async {
        guard tabs.count > 1, let at = tabs.firstIndex(where: { $0.id == tab }) else { return }
        let name = tabs[at].name, wasShown = chosen == tab
        // Gone from the screen first: of a tab that isn't there any more the
        // service gives another one.
        if wasShown { show(tabs[at == 0 ? 1 : at - 1].id) }
        guard
            let version = await save(ArtifactChangeAsked(kind: .remove, part: tab.rawValue))
        else {
            let why = problem
            if wasShown { show(tab) }
            problem = why
            return
        }
        before[tab] = nil
        deleted = Deleted(name: name, tab: tab, version: version)
    }

    /// Brings the deleted tab back, unless something was changed since.
    public func undoDelete() async {
        guard let deleted, let acts else { return }
        let control = acts.control(for: Calls.artifactGoBack)
        await saving {
            await control.press(
                ArtifactGoBackParams(
                    artifact: artifact, to: deleted.version - 1, version: deleted.version))
            await came(to: control.state)
        }
        if case .done = control.state { show(deleted.tab) }
    }

    /// The owner closed the line that says a tab was deleted.
    public func forgetDeleted() { deleted = nil }

    /// The owner closed the line that says why a change wasn't saved.
    public func forgetProblem() { problem = nil }

    /// Saves a change, and gives the version that has it. Nil when it wasn't.
    private func save(_ asked: ArtifactChangeAsked) async -> Int? {
        guard let acts, let newest, !isSaving else { return nil }
        let control = acts.control(for: Calls.artifactChange)
        await saving {
            await control.press(
                ArtifactChangeParams(
                    artifact: artifact, version: newest.version, changes: [asked]))
            await came(to: control.state)
        }
        guard case .done = control.state else { return nil }
        return control.result?.version
    }

    private func saving(_ press: () async -> Void) async {
        guard !isSaving else { return }
        isSaving = true
        defer { isSaving = false }
        problem = nil
        deleted = nil
        await press()
    }

    private func came(to state: ActState) async {
        if case .done = state { return await open.tryAgain() }
        problem = RecordText(ArtifactWords.whyNotSaved(state))
        if state.screenReadsAgain { await open.tryAgain() }
    }

    /// The name, or the name with the first number that makes it another one.
    private static func free(_ name: String, among names: [String]) -> String {
        let taken = Set(names.map { $0.lowercased() })
        if !taken.contains(name.lowercased()) { return name }
        var number = 2
        while taken.contains("\(name) \(number)".lowercased()) { number += 1 }
        return "\(name) \(number)"
    }
}
