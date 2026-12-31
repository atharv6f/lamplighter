// The page of everything Lamplighter made: what the owner looks for in it,
// and the list as its cards show it, the newest change first.

import Foundation
import LinkRecords
import Observation
import Words

/// What the page of all artifacts holds itself: the words typed, the type
/// picked, and whose earlier ones are shown.
@MainActor @Observable public final class AllArtifacts {
    /// What the owner typed in the page's search.
    public var search: String
    /// The type picked. Nil shows every type.
    public var type: ArtifactType?
    /// The jobs whose earlier artifacts are shown too.
    public private(set) var opened: Set<MadeEachRun> = []

    /// What the list on the page was asked with.
    public private(set) var read: ArtifactAllParams

    /// A page with these words in its search, or none.
    public init(search: String = "") {
        self.search = search
        read = ArtifactAllParams(words: searchParams(search)?.words)
    }

    /// What the list is to be asked with now.
    public var wanted: ArtifactAllParams {
        ArtifactAllParams(type: type, words: searchParams(search)?.words)
    }

    /// Asks with what is wanted. New words wait until the owner stops typing,
    /// so a word typed quickly is one search, and the list stays meanwhile.
    public func ask(after pause: Duration) async {
        if wanted.words != read.words {
            guard (try? await Task.sleep(for: pause)) != nil else { return }
        }
        read = wanted
    }

    /// The owner pressed "6 earlier" on a card, or "Hide earlier".
    public func turn(_ made: MadeEachRun) {
        if opened.remove(made) == nil { opened.insert(made) }
    }
}

/// The artifacts of one type that a job's runs made, a new one each time.
public struct MadeEachRun: Sendable, Hashable {
    let job: JobId
    let type: ArtifactType
}

/// An artifact's card on the page.
public struct ArtifactCardRow: Sendable, Equatable, Identifiable {
    /// The earlier ones of a job that makes a new one each run.
    public struct Earlier: Sendable, Equatable {
        /// Whose they are.
        public let made: MadeEachRun
        /// "6 earlier", or "Hide earlier" while they are shown.
        public let words: AppWords
    }

    /// Which artifact.
    public var id: ArtifactId { artifact.id }
    /// The artifact.
    public let artifact: Artifact
    /// Where it comes from: "Kept by a job" or "Today, from a chat".
    public let from: AppWords
    /// For a search, the words it found. Nil when they are in the title.
    public let line: MarkedText?
    /// Where a press on it goes: beside its chat, or on a page of its own
    /// once that chat is deleted.
    public let opens: Route
    /// Those that stand behind it.
    public let earlier: Earlier?
}

/// What the page draws.
public enum AllArtifactsState: Sendable, Equatable {
    /// The list is being read.
    case reading
    /// It couldn't be read.
    case couldNotRead
    /// There is nothing to show, and why.
    case nothing(AppWords)
    /// The cards. `isCut` when the rest of a long list couldn't be read.
    case cards([ArtifactCardRow], isCut: Bool)
}

/// The page from the list's read. `page` is what it was asked with.
@MainActor public func allArtifactsState(
    _ list: ReadState<PagedList<ArtifactAllReturns>>, _ page: AllArtifacts, now: Date,
    zone: DrawingZone
) -> AllArtifactsState {
    switch list {
    case .notAsked, .loading: return .reading
    case .failed: return .couldNotRead
    case .loaded(let held):
        let listed = held.pages.flatMap(\.artifacts)
        guard !listed.isEmpty else {
            let isWhole = page.read == ArtifactAllParams()
            return .nothing(isWhole ? AllArtifactsWords.none : AllArtifactsWords.nothingFound)
        }
        let isCut = if case .failed = held.more { true } else { false }
        // What a search finds stands for itself: an earlier one may be just
        // what the owner looks for.
        guard page.read.words == nil else {
            return .cards(listed.map { card($0, now: now, zone: zone) }, isCut: isCut)
        }
        return .cards(
            gathered(listed, opened: page.opened, now: now, zone: zone), isCut: isCut)
    }
}

/// The cards, with each job's earlier artifacts of one type behind its newest,
/// or right after it once they are shown.
private func gathered(
    _ listed: [ListedArtifact], opened: Set<MadeEachRun>, now: Date, zone: DrawingZone
) -> [ArtifactCardRow] {
    let groups = Dictionary(grouping: listed, by: madeEachRun)
    var done: Set<MadeEachRun> = []
    return listed.flatMap { each -> [ArtifactCardRow] in
        guard let made = madeEachRun(each), let group = groups[made], group.count > 1 else {
            return [card(each, now: now, zone: zone)]
        }
        guard done.insert(made).inserted else { return [] }
        let isOpened = opened.contains(made)
        let words =
            isOpened
            ? AllArtifactsWords.hideEarlier : AllArtifactsWords.earlier(group.count - 1)
        let first = card(
            each, earlier: ArtifactCardRow.Earlier(made: made, words: words), now: now, zone: zone)
        return [first]
            + (isOpened ? group.dropFirst().map { card($0, now: now, zone: zone) } : [])
    }
}

extension ListedArtifact {
    /// Where it opens: beside its chat, or on a page of its own once that chat
    /// is deleted.
    var opens: Route {
        session.map { .artifact($0, artifact.id) } ?? .artifactAlone(artifact.id)
    }
}

private func madeEachRun(_ listed: ListedArtifact) -> MadeEachRun? {
    guard let job = listed.job, !job.keeps else { return nil }
    return MadeEachRun(job: job.id, type: listed.artifact.type)
}

private func card(
    _ listed: ListedArtifact, earlier: ArtifactCardRow.Earlier? = nil, now: Date,
    zone: DrawingZone
) -> ArtifactCardRow {
    let artifact = listed.artifact
    return ArtifactCardRow(
        artifact: artifact, from: AllArtifactsWords.from(listed, now: now, in: zone),
        line: listed.line,
        opens: listed.opens,
        earlier: earlier)
}
