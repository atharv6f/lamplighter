// Adding a skill someone else wrote. The owner pastes a link or picks a file,
// the service reads what is there and runs nothing of it, and the owner sees
// what it can reach and what it says. Only a press on "Add" adds it, by the
// mark of exactly what was shown.

import LinkRecords
import Observation
import Words

/// Where the owner is while adding a skill.
public enum SkillAddingPlace: Sendable, Equatable {
    /// The three ways.
    case ways
    /// The field for a link.
    case link
    /// A skill that was read and can be added.
    case read(FoundSkill)
    /// A skill that asks for something no skill may.
    case refused(RefusedSkill)
}

/// Why a look came to nothing.
public enum SkillLookProblem: Sendable, Equatable {
    /// The service said why, in its own words.
    case said(MarkedText)
    /// No answer came.
    case noAnswer
    /// This Mac could not read the file.
    case fileNotRead

    /// The app's words for it, or nil when the service has its own.
    public var words: AppWords? {
        switch self {
        case .said: nil
        case .noAnswer: SkillsWords.lookNotAnswered
        case .fileNotRead: SkillsWords.fileNotRead
        }
    }
}

/// The page that adds a skill.
@MainActor @Observable public final class SkillAdding {
    /// The link the owner typed.
    public var link = ""
    /// Where the owner is.
    public private(set) var place: SkillAddingPlace
    /// Whether the service is reading a link or a file now.
    public private(set) var isLooking = false
    /// Why the last look came to nothing, until the next one.
    public private(set) var problem: SkillLookProblem?
    /// The act that adds the skill shown. None on the reader.
    public let add: ActControl<SkillAddParams, SkillAddReturns>?
    @ObservationIgnored private let acts: ActRunner?
    /// Counts the looks, so an answer to one the owner left is dropped.
    @ObservationIgnored private var looks = 0

    /// The page, at the three ways unless a picture starts it elsewhere.
    public init(acts: ActRunner?, at place: SkillAddingPlace = .ways) {
        self.acts = acts
        self.place = place
        add = acts?.control(for: Calls.skillAdd)
    }

    /// Whether "Look" takes a press.
    public var mayLook: Bool {
        acts != nil && !isLooking && link.contains { !$0.isWhitespace }
    }

    /// Opens the field for a link.
    public func pasteALink() {
        leaveTheLook()
        place = .link
    }

    /// Goes back to the three ways. What was read is not added.
    public func startOver() {
        leaveTheLook()
        add?.leave()
        place = .ways
    }

    /// Reads what the link leads to.
    public func lookAtLink() async {
        guard mayLook, let acts else { return }
        let look = begin()
        let answer = await acts.client.read(
            Calls.skillLookLink, SkillLookLinkParams(link: link), apply: { _ in })
        guard look == looks else { return }
        end(answer, skill: \.skill, refused: \.refused)
    }

    /// Reads the skill in a file the owner picked. The pieces go in order,
    /// and the answer to the last says what is in it.
    public func look(at file: PickedFile) async {
        guard let acts else { return }
        let look = begin()
        guard let data = file.data else {
            isLooking = false
            problem = .fileNotRead
            return
        }
        let upload = acts.newRequest().rawValue
        var offset = 0
        while true {
            let piece = data.dropFirst(offset).prefix(Limits.attachmentPieceBytes)
            let answer = await acts.client.read(
                Calls.skillLookFile,
                SkillLookFileParams(
                    upload: upload, name: file.name ?? "", size: data.count, offset: offset,
                    base64: piece.base64EncodedString()),
                apply: { _ in })
            guard look == looks else { return }
            // A piece the service holds with more to come: on to the next.
            // One that does not move on would be sent for ever.
            if case .answered(let held) = answer, held.received < data.count,
                held.received > offset
            {
                offset = held.received
                continue
            }
            end(answer, skill: \.skill, refused: \.refused)
            return
        }
    }

    /// Adds the skill shown.
    public func pressAdd() async {
        guard case .read(let skill) = place else { return }
        await add?.press(SkillAddParams(found: skill.found))
    }

    private func begin() -> Int {
        looks += 1
        isLooking = true
        problem = nil
        return looks
    }

    /// Forgets a look on its way, and what the last one came to.
    private func leaveTheLook() {
        looks += 1
        isLooking = false
        problem = nil
    }

    private func end<Returns>(
        _ answer: CallAnswer<Returns>, skill: (Returns) -> FoundSkill?,
        refused: (Returns) -> RefusedSkill?
    ) {
        isLooking = false
        switch answer {
        case .answered(let answer):
            if let found = skill(answer) {
                place = .read(found)
            } else if let refused = refused(answer) {
                place = .refused(refused)
            } else {
                problem = .noAnswer
            }
        case .refused(let refusal): problem = .said(refusal.message)
        case .noAnswer, .notDecoded, .notLinked: problem = .noAnswer
        }
    }
}

/// How much of a skill's instructions is shown before "Read all of it": this
/// many lines, and no more than this many characters.
private let skillStartLines = 12
private let skillStartCharacters = 1_200

/// A skill someone else wrote as it is shown before it is added.
public struct SkillReadShown: Sendable, Equatable {
    /// The name it will have, in words.
    public let name: RecordText
    /// Where it came from and what it can reach.
    public let outside: SkillFromOutside
    /// Its instructions, whole.
    public let text: MarkedText
    /// The start of its instructions, or all of them when they are short.
    public let start: MarkedText
    /// Its other texts.
    public let files: [SkillFile]

    /// Whether only the start of its instructions is shown.
    public var isStart: Bool { start != text }
    /// Whether there is more to read than what is shown.
    public var hasMore: Bool { isStart || !files.isEmpty }

    /// The skill as it was read.
    public init(_ found: FoundSkill) {
        name = skillName(found.name)
        outside = SkillFromOutside(found)
        text = found.text
        start = skillsStart(
            of: found.text, lines: skillStartLines, characters: skillStartCharacters)
        files = found.files
    }
}
