// Where the parts of a job's page stand, and what moving one does. The owner
// sees only the parts that say something now, so a move counts among those, and
// a part that is silent keeps its place. A part this app doesn't know is never
// drawn, and keeps its place too.

import LinkRecords
import Words

/// A place on the page where parts stand one under another.
public enum JobPageSide: Sendable, Hashable, CaseIterable {
    /// Over the two columns, as wide as both.
    case top
    case left, right
}

/// Where a part goes: before another, or last on that side.
public struct JobPartPlace: Sendable, Equatable {
    /// The side.
    public let side: JobPageSide
    /// The part it comes before. Nil for the last place.
    public let before: JobPart?

    /// The place before a part, or the last one of the side.
    public init(_ side: JobPageSide, before: JobPart?) {
        self.side = side
        self.before = before
    }
}

/// The parts the owner may take off the page.
private let partsThatGo: Set<JobPart> = [
    .page, .result, .doneLately, .comingUp, .whatItMayDo,
]
/// The parts with a heading the owner may change.
private let partsWithAName: Set<JobPart> = [.doneLately, .comingUp]

/// The page as it stands now: as the owner laid it out, or else as every job's
/// page starts. There, what needs the owner takes the first place, with the
/// result beside it. `shown` are the parts that say something now, or nil while
/// that is still being read.
public func jobPageLayout(
    _ saved: JobLayout?, waitsForYou: Bool, shown: Set<JobPart>?
) -> JobLayout {
    if let saved { return saved }
    let start =
        waitsForYou
        ? JobLayout(
            top: [.headline], left: [.needsYou, .doneLately, .whatItMayDo],
            right: [.page, .result, .comingUp], off: [], names: [])
        : JobLayout(
            top: [.headline], left: [.needsYou, .page, .result],
            right: [.doneLately, .comingUp, .whatItMayDo], off: [], names: [])
    // A job that hasn't run yet has nothing for the left column, which would stand
    // empty beside the other.
    guard let shown, shown.isDisjoint(with: start.left),
        let first = start.right.first(where: shown.contains)
    else { return start }
    return start.moving(first, to: JobPartPlace(.left, before: nil))
}

extension JobLayout {
    /// The parts of a side, from the top down.
    public subscript(side: JobPageSide) -> [JobPart] {
        switch side {
        case .top: top
        case .left: left
        case .right: right
        }
    }

    /// What the owner calls the part. Nil while it has its first name.
    public func givenName(of part: JobPart) -> String? {
        names.first { $0.part == part }?.name
    }

    /// What the field of the part's name opens with.
    public func nameToChange(of part: JobPart) -> String {
        givenName(of: part) ?? JobPartWords.first(part).text
    }

    /// The part's name, as the page says it.
    public func name(of part: JobPart) -> JobsLine {
        givenName(of: part).map { JobsLine([.record(RecordText($0))]) }
            ?? JobsLine(JobPartWords.first(part))
    }

    /// The side the part stands on. Nil for one off the page.
    public func side(of part: JobPart) -> JobPageSide? {
        JobPageSide.allCases.first { self[$0].contains(part) }
    }

    /// The layout with the part somewhere else. The same one when it stands
    /// there already.
    public func moving(_ part: JobPart, to place: JobPartPlace) -> JobLayout {
        guard part != place.before else { return self }
        return without(part).changing(place.side) { parts in
            let at = place.before.flatMap(parts.firstIndex) ?? parts.endIndex
            parts.insert(part, at: at)
        }
    }

    /// The layout without the part on the page.
    public func takingOff(_ part: JobPart) -> JobLayout {
        let left = without(part)
        return JobLayout(
            top: left.top, left: left.left, right: left.right, off: left.off + [part],
            names: names)
    }

    /// The layout with the part back on the page, last in the right column.
    public func puttingBack(_ part: JobPart) -> JobLayout {
        moving(part, to: JobPartPlace(.right, before: nil))
    }

    /// The layout with the part called `name`, or with its own name again when
    /// that is empty.
    public func naming(_ part: JobPart, _ name: String) -> JobLayout {
        let others = names.filter { $0.part != part }
        let typed = String(name.trimmedOfSpaces.prefix(mostPartNameCharacters))
        // The field opens with the name the part has, so its first one can come
        // back unchanged. Saved as the owner's, it would be a name they never gave.
        let isItsFirst = typed.isEmpty || typed == JobPartWords.first(part).text
        let named = isItsFirst ? others : others + [JobPartName(part: part, name: typed)]
        // In the service's order, so the same names again are the same layout.
        return JobLayout(
            top: top, left: left, right: right, off: off,
            names: named.sorted { $0.part.rawValue < $1.part.rawValue })
    }

    private func without(_ part: JobPart) -> JobLayout {
        let rest = { (parts: [JobPart]) in parts.filter { $0 != part } }
        return JobLayout(
            top: rest(top), left: rest(left), right: rest(right), off: rest(off), names: names)
    }

    private func changing(
        _ side: JobPageSide, _ change: (inout [JobPart]) -> Void
    ) -> JobLayout {
        var parts = self[side]
        change(&parts)
        return JobLayout(
            top: side == .top ? parts : top, left: side == .left ? parts : left,
            right: side == .right ? parts : right, off: off, names: names)
    }
}

/// How long a name of the owner's may be. The service takes no longer one.
public let mostPartNameCharacters = 40

extension String {
    /// The text without the spaces around it.
    fileprivate var trimmedOfSpaces: String {
        let start = drop(while: \.isWhitespace)
        guard let last = start.lastIndex(where: { !$0.isWhitespace }) else { return "" }
        return String(start[...last])
    }
}

/// What the menu of a part's handle offers.
public struct JobPartMenu: Sendable, Equatable {
    /// One move, with the words that say where to.
    public struct Move: Sendable, Equatable {
        /// "Move up".
        public let words: AppWords
        /// Where the part then stands.
        public let to: JobPartPlace
    }
    /// Where it can go by a press. Dragging reaches every place.
    public let moves: [Move]
    /// Whether it has a heading the owner may change.
    public let mayBeNamed: Bool
    /// Whether it can be taken off the page.
    public let mayGo: Bool
}

/// The menu of a part that is on the page. `shown` are the parts that say
/// something now.
public func jobPartMenu(
    _ part: JobPart, in layout: JobLayout, shown: Set<JobPart>
) -> JobPartMenu {
    JobPartMenu(
        moves: moves(of: part, in: layout, shown: shown),
        mayBeNamed: partsWithAName.contains(part), mayGo: partsThatGo.contains(part))
}

private func moves(
    of part: JobPart, in layout: JobLayout, shown: Set<JobPart>
) -> [JobPartMenu.Move] {
    guard let side = layout.side(of: part) else { return [] }
    let seen = layout[side].filter(shown.contains)
    guard let at = seen.firstIndex(of: part) else { return [] }
    var moves: [JobPartMenu.Move] = []
    if at > 0 {
        moves.append(.init(words: JobPartWords.up, to: JobPartPlace(side, before: seen[at - 1])))
    } else if side != .top {
        // Over the columns comes next, above the first of one.
        moves.append(.init(words: JobPartWords.up, to: JobPartPlace(.top, before: nil)))
    }
    if at + 1 < seen.count {
        let after = at + 2 < seen.count ? seen[at + 2] : nil
        moves.append(.init(words: JobPartWords.down, to: JobPartPlace(side, before: after)))
    } else if side == .top {
        let first = layout.left.first { shown.contains($0) }
        moves.append(.init(words: JobPartWords.down, to: JobPartPlace(.left, before: first)))
    }
    switch side {
    case .left:
        moves.append(
            .init(words: JobPartWords.toTheRight, to: JobPartPlace(.right, before: nil)))
    case .right:
        moves.append(.init(words: JobPartWords.toTheLeft, to: JobPartPlace(.left, before: nil)))
    case .top: break
    }
    return moves
}

/// The words of the parts and of what can be done with one.
public enum JobPartWords {
    /// On the handle beside a part, for VoiceOver.
    public static let moveOrChange: AppWords = "Move or change"
    static let up: AppWords = "Move up"
    static let down: AppWords = "Move down"
    static let toTheLeft: AppWords = "Move to the left"
    static let toTheRight: AppWords = "Move to the right"
    /// Changes the heading.
    public static let rename: AppWords = "Rename"
    /// Takes the part off.
    public static let takeOff: AppWords = "Take off the page"
    /// The field of a new heading.
    public static let name: AppWords = "Name of this part"
    /// Under that field.
    public static let nameHint: AppWords =
        "Return saves. Leave it empty for its first name. Esc cancels."

    /// What the app calls a part: its heading, or for one with none what it is.
    public static func first(_ part: JobPart) -> AppWords {
        switch part {
        case .headline: "Headline"
        case .needsYou: "Needs you"
        case .page: "Its page"
        case .result: "Newest result"
        case .doneLately: JobsWords.doneLately
        case .comingUp: JobsWords.comingUp
        case .whatItMayDo: "What it may do"
        default: "This part"
        }
    }
}

/// The parts of the page that say something now. One that is silent has no handle
/// and takes no room.
public func jobPartsShown(
    _ facts: JobFacts, results: JobResultsList, needsYou: NeedsYouHere?
) -> Set<JobPart> {
    var shown: Set<JobPart> = [.whatItMayDo]
    if facts.headline != nil || facts.lead != nil { shown.insert(.headline) }
    if needsYou != nil { shown.insert(.needsYou) }
    if facts.keeps != nil { shown.insert(.page) }
    if !facts.coming.isEmpty { shown.insert(.comingUp) }
    switch results {
    case .loading: break
    case .failed: shown.insert(.result)
    case .loaded(let results, let quietSince, let more):
        if !results.isEmpty { shown.insert(.result) }
        if !results.isEmpty || quietSince != nil || more != .end { shown.insert(.doneLately) }
    }
    return shown
}
