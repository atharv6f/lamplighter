// The list of skills over a composer, opened by "/": which skills it offers
// for what was typed after the "/", and the pick, which goes with the
// owner's next message. A chat's composer and the home page's, which starts
// a chat, both take a pick. The list sends nothing itself.

import LinkRecords
import Words

/// One skill the list offers.
public struct SkillPickRow: Sendable, Equatable {
    /// Its name.
    public let name: SkillName
    /// Its one line.
    public let description: MarkedText
}

/// A composer a skill can be picked in: what the owner typed, the skill
/// picked for the next message, and the pick from the list.
@MainActor public protocol SkillPicking: AnyObject {
    /// What the owner typed.
    var draft: String { get }
    /// The skill picked for the next message, or nil.
    var pickedSkill: SkillName? { get set }
    /// The owner picked a skill from the list: the "/" and what was typed
    /// after it leave the draft, and the skill waits for the next message.
    func pick(_ skill: SkillName)
}

/// The most rows the list draws, so it stays over the chat's newest rows.
let skillsPickMost = 6

/// What the owner typed after "/" while the whole draft is a "/" and one
/// word, which is when the list opens. Nil otherwise: once the owner types
/// a space, or anything before the "/", the draft is a message.
public func skillPickQuery(_ draft: String) -> String? {
    guard draft.first == "/" else { return nil }
    let typed = draft.dropFirst()
    return typed.contains(where: \.isWhitespace) ? nil : String(typed)
}

/// The skills the list offers for what was typed: only those in use and not
/// turned off, since only they can be loaded. Those whose name starts with it
/// come first, then those whose name holds it, each in the service's order.
public func skillsToPick(_ skills: [Skill], typed: String) -> [SkillPickRow] {
    let typed = typed.lowercased()
    let inUse = skills.filter { $0.state == .inUse && $0.on }
    let starting = inUse.filter { $0.name.rawValue.hasPrefix(typed) }
    let holding = inUse.filter {
        !$0.name.rawValue.hasPrefix(typed) && $0.name.rawValue.contains(typed)
    }
    return (starting + holding).prefix(skillsPickMost).map {
        SkillPickRow(name: $0.name, description: $0.description)
    }
}

/// What Return does while the list is open: it picks the highlighted skill, or
/// waits for the list while the skills are read. Nil when nothing fits: the key
/// then does what it does in the box.
@MainActor public func skillsReturn(
    _ read: SkillsRead<[SkillPickRow]>, highlighted: Int, picking: any SkillPicking
) -> (() -> Void)? {
    switch read {
    case .loading: {}
    case .failed: nil
    case .shown([]): nil
    case .shown(let rows):
        // The rows can get fewer under the highlight. The key then does
        // nothing, rather than send the word typed.
        { if rows.indices.contains(highlighted) { picking.pick(rows[highlighted].name) } }
    }
}

/// The list's rows once the skills are read, or why they are not shown yet.
public func skillsPickRead(_ skills: ReadState<SkillListReturns>, typed: String)
    -> SkillsRead<[SkillPickRow]>
{
    skillsRead(skills) { skillsToPick($0.skills, typed: typed) }
}
