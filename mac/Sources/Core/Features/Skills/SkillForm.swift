// The form for a skill written or edited by hand: its name, its one line and
// its instructions, the rules each must keep before "Save" takes a press,
// and the acts that save it or remove it. Saving is a press: the owner's own
// words are not outside text, and the earlier text is kept.

import LinkRecords
import Observation
import Words

/// A skill's form, for writing a new one or editing one in use.
@MainActor @Observable public final class SkillForm {
    /// The name the owner typed. An edit keeps the skill's name.
    public var name: String
    /// The one line the owner typed.
    public var description: String
    /// The instructions the owner typed.
    public var instructions: String
    /// Whether the name is the skill's own and cannot be changed.
    public let nameIsFixed: Bool
    /// The act that saves the skill. None on the reader.
    public let save: ActControl<SkillSaveParams, SkillSaveReturns>?
    /// The act that removes it, for an edit. None for a new skill.
    public let remove: ActControl<SkillRemoveParams, SkillRemoveReturns>?
    /// Whether the page asks if the skill should go, since a job would stop.
    public var isAskingToRemove = false
    @ObservationIgnored private let skillRev: Rev?

    /// An empty form for a new skill.
    public init(writingWith acts: ActRunner?) {
        name = ""
        description = ""
        instructions = ""
        nameIsFixed = false
        save = acts?.control(for: Calls.skillSave)
        remove = nil
        skillRev = nil
    }

    /// The form for an edit of the skill as its page showed it. It starts
    /// from the skill's own words, and the edit carries the mark of the text
    /// shown, so a text that changed meanwhile is refused.
    public init(editing skill: SkillShown, with acts: ActRunner?) {
        name = skill.id.rawValue
        // The owner edits the words as they are. A character the owner
        // cannot see is counted under the field, and can be taken out.
        description = skill.description.text
        instructions = skill.text.text
        nameIsFixed = true
        save = acts?.control(for: Calls.skillSave)
        remove = acts?.control(for: Calls.skillRemove)
        skillRev = skill.skillRev
    }

    /// What is wrong with the name, or nil when it may be saved.
    public var nameProblem: AppWords? {
        skillNameProblem(name)
    }

    /// What is wrong with the one line, or nil when it may be saved.
    public var descriptionProblem: AppWords? {
        skillDescriptionProblem(description)
    }

    /// What stands under the name: its rule, or what is wrong with it once
    /// something is typed.
    public var nameNote: SkillFieldNote {
        skillFieldNote(name.isEmpty ? nil : nameProblem, rule: SkillsWords.nameRule)
    }

    /// What stands under the one line: its rule, or what is wrong with it
    /// once something is typed.
    public var descriptionNote: SkillFieldNote {
        skillFieldNote(
            description.isEmpty ? nil : descriptionProblem, rule: SkillsWords.descriptionRule)
    }

    /// Why "Save" takes no press: the first field, from the top, that is
    /// empty or breaks its rule. Nil when it may be saved.
    public var saveIsOffBecause: AppWords? {
        if let problem = nameProblem ?? descriptionProblem { return problem }
        return maySave ? nil : SkillsWords.needsInstructions
    }

    /// How many characters the owner cannot see are in the one line and the
    /// instructions together, by the app's own table.
    public var unseenCount: Int {
        skillsUnseenCount(description) + skillsUnseenCount(instructions)
    }

    /// Whether "Save" takes a press: every field keeps its rule, and the
    /// instructions say something.
    public var maySave: Bool {
        nameProblem == nil && descriptionProblem == nil
            && instructions.contains { !$0.isWhitespace }
    }

    /// Why "Save" takes no press, said in its tooltip, or nil when it
    /// does: Lamplighter is not running, or the first field that stops it.
    public var whySaveIsOff: AppWords? {
        save == nil ? ActWords.notRunning : saveIsOffBecause
    }

    /// Why "Remove" takes no press, or nil when it does.
    public var whyRemoveIsOff: AppWords? {
        remove == nil ? ActWords.notRunning : nil
    }

    /// Takes every character the owner cannot see out of both texts.
    public func removeUnseen() {
        description = skillsWithoutUnseen(description)
        instructions = skillsWithoutUnseen(instructions)
    }

    /// Sends the save. Returns once the act has its answer, or none.
    public func pressSave() async {
        guard maySave, let save else { return }
        await save.press(
            SkillSaveParams(
                name: SkillName(rawValue: name), description: description, text: instructions,
                skillRev: skillRev))
    }

    /// The press on "Remove this skill". `stops` is what to say of the jobs
    /// that would stop with it, and the page asks first when there is any.
    /// Otherwise the skill goes at once: its text is kept and can be put back.
    public func askToRemove(stops: JobsLine?) async {
        if stops == nil { await removeIt() } else { isAskingToRemove = true }
    }

    /// Sends the removal of the skill. Returns once the act has its answer.
    public func removeIt() async {
        isAskingToRemove = false
        await remove?.press(SkillRemoveParams(name: SkillName(rawValue: name)))
    }
}

/// What stands under a field of the form.
public struct SkillFieldNote: Sendable, Equatable {
    /// The words.
    public let words: AppWords
    /// Whether they say what is wrong, so the field is marked.
    public let isWrong: Bool
}

/// The field's problem when it has one, else its rule.
private func skillFieldNote(_ problem: AppWords?, rule: AppWords) -> SkillFieldNote {
    if let problem {
        SkillFieldNote(words: problem, isWrong: true)
    } else {
        SkillFieldNote(words: rule, isWrong: false)
    }
}

/// What is wrong with a skill's name: 1 to 64 small letters, digits and
/// hyphens, as the contract's skill name is.
func skillNameProblem(_ name: String) -> AppWords? {
    let allowed = Set("abcdefghijklmnopqrstuvwxyz0123456789-")
    if name.isEmpty { return "A skill needs a name." }
    if name.count > 64 { return "A name is at most 64 characters." }
    if !name.allSatisfy(allowed.contains) {
        return "Use only small letters, digits and hyphens, such as trip-plans-2026."
    }
    return nil
}

/// What is wrong with a skill's one line: it says something, on one line, in
/// at most 1,024 characters.
func skillDescriptionProblem(_ line: String) -> AppWords? {
    if !line.contains(where: { !$0.isWhitespace }) { return "A skill needs its one line." }
    if line.contains(where: \.isNewline) { return "One line only." }
    if line.count > 1_024 { return "One line is at most 1,024 characters." }
    return nil
}

/// Whether a typed character is one the owner cannot see: one the app's own
/// table spells out, but for a line break and a tab, which the owner typed
/// and sees as such.
private func skillsIsUnseen(_ scalar: Unicode.Scalar) -> Bool {
    scalar != "\n" && scalar != "\t" && isUnseen(scalar)
}

/// How many characters of a typed text the owner cannot see.
private func skillsUnseenCount(_ text: String) -> Int {
    text.unicodeScalars.filter(skillsIsUnseen).count
}

/// The text without the characters the owner cannot see.
private func skillsWithoutUnseen(_ text: String) -> String {
    var kept = String.UnicodeScalarView()
    kept.append(contentsOf: text.unicodeScalars.filter { !skillsIsUnseen($0) })
    return String(kept)
}
