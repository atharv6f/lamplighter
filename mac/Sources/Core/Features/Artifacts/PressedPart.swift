// The part of an artifact the owner pressed, from what the app's script in
// the page says. The page may be one a model wrote, so nothing the script
// passes on is taken as it is: the part must be one of the artifact's own,
// and the words are only ever shown, and sent as the words of a comment.

import Foundation
import LinkRecords

/// The part a comment will be on.
public struct PressedPart: Sendable, Equatable {
    /// The artifact.
    public let artifact: ArtifactId
    /// The tab it is in. Nil in an artifact without tabs.
    let tab: PartId?
    /// The version the owner saw.
    public let version: Int
    /// The part.
    public let part: PartId
    /// What the page calls the element pressed: the part's id, or a cell's,
    /// which is no part of its own.
    let element: String
    /// A few words that name it to the owner.
    public let label: RecordText
    /// The words in it the owner marked, or nil for the whole part.
    public let marked: MarkedWords?
    /// Whether the owner marked words, and not only pressed something.
    let hasMarkedWords: Bool
    /// The same words as the owner sees them before the comment goes, or nil
    /// when the label says it all. A page can choose other words than those
    /// the owner marked.
    public let shownMarked: RecordText?

    /// What of the page goes along, as the owner sees it at the part itself.
    /// Nil when only the part does.
    public var goesAlong: RecordText? { shownMarked ?? (marked == nil ? nil : label) }

    /// What is marked in the page: the words the owner marked, or all of the
    /// element pressed, also when what it says goes along.
    var mark: PageMark {
        PageMark(
            key: PageMark.pressed, part: element,
            marked: hasMarkedWords || marked?.at != nil ? marked : nil)
    }

    /// The most characters of a name.
    static let mostInLabel = 60
    /// The most characters of the words marked.
    static let mostMarked = 2_000

    init?(_ said: SaidPress, in shown: ShownArtifact) {
        if shown.type == .sheet {
            guard let cell = PressedInSheet(said, in: shown.tables) else { return nil }
            self.init(said, on: cell.part, named: cell.name, about: cell.about, in: shown)
            return
        }
        if shown.type == .page {
            // It is one part, so the comment names the thing in it that was
            // pressed, or the words marked.
            guard let part = shown.parts.first, said.at != nil || !said.words.isEmpty else {
                return nil
            }
            // Only what the label shows goes along, since a page can hold words
            // nobody sees.
            let name = Self.oneLine(said.label)
            self.init(
                said, on: part.id, named: name.isEmpty ? CommentWords.unnamed.text : name,
                about: String(name.prefix(Self.mostInLabel - 1)), in: shown)
            return
        }
        guard let part = shown.parts.first(where: { $0.id == said.part }) else { return nil }
        self.init(said, on: part.id, named: said.label, about: nil, in: shown)
    }

    /// `about` are the words that go along when none are marked, or nil when
    /// the part alone says what the comment is about.
    private init(
        _ said: SaidPress, on part: String, named name: String, about: String?,
        in shown: ShownArtifact
    ) {
        artifact = shown.artifact.id
        tab = shown.tab
        version = shown.version
        self.part = PartId(rawValue: part)
        element = said.part ?? part
        hasMarkedWords = !said.words.isEmpty
        let name = Self.oneLine(name)
        label = RecordText(
            name.count <= Self.mostInLabel
                ? name : String(name.prefix(Self.mostInLabel - 1)) + "…")
        if !said.words.isEmpty {
            let words = String(said.words.prefix(Self.mostMarked))
            marked = MarkedWords(before: said.before, words: words, after: said.after)
            shownMarked = RecordText(words)
        } else {
            marked = about.map {
                MarkedWords(
                    before: "", words: String($0.prefix(Self.mostMarked)), after: "", at: said.at)
            }
            shownMarked = about.flatMap { name.hasPrefix($0) ? nil : RecordText($0) }
        }
    }

    private static func oneLine(_ text: String) -> String {
        text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
    }
}

/// A press as the script tells of it.
struct SaidPress: Decodable, Equatable {
    /// The id the page gives the nearest part, or nil when none is marked.
    let part: String?
    /// Where the thing pressed stands in a page that marks no parts, as a CSS
    /// selector. Nil in any other page.
    var at: String?
    /// The first words of what was pressed.
    let label: String
    /// The words marked, with a few on each side. Empty when none are.
    let words: String
    let before: String
    let after: String
}

/// What is under the pointer in the page.
struct PartUnderPointer: Equatable {
    let press: SaidPress
    let place: PlaceInPage

    init(_ press: SaidPress, at place: PlaceInPage) {
        self.press = press
        self.place = place
    }
}

/// What the app's script in the page says.
enum SaidByPage: Equatable {
    /// The owner pressed something.
    case pressed(SaidPress)
    /// The owner pressed Escape.
    case letGo
    /// What is under the pointer now, and where. Nil when it is on nothing a
    /// comment can be on.
    case over(PartUnderPointer?)
    /// Where the marks are now, by their keys. One that isn't in the page is
    /// left out.
    case places([String: PlaceInPage])
    /// Where the page is scrolled to, for the app to give back later.
    case scrolled(String)
    /// The script began, so nothing is marked: the page is new, or wrote
    /// itself anew.
    case began

    /// Reads what the script said, or nil for what it never says.
    init?(_ text: String) {
        guard let said = try? JSONDecoder().decode(Lines.self, from: Data(text.utf8)) else {
            return nil
        }
        switch said.say {
        case "pressed":
            guard let press = said.press else { return nil }
            self = .pressed(press)
        case "let_go": self = .letGo
        case "began": self = .began
        case "over":
            self = .over(said.press.flatMap { press in said.box.map { .init(press, at: $0) } })
        case "places": self = .places(said.places ?? [:])
        case "scrolled":
            guard let to = said.to else { return nil }
            self = .scrolled(to)
        default: return nil
        }
    }

    private struct Lines: Decodable {
        let say: String
        let press: SaidPress?
        let box: PlaceInPage?
        let places: [String: PlaceInPage]?
        let to: String?
    }
}
