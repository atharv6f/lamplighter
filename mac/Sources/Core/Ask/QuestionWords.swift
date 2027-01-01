// The app's own words on a question's card: the sentence under the box of
// arguments, the two answers, how a question ended, and why an answer cannot
// be pressed. The record has no such sentence, so the app picks it from the
// question's fields; nothing the model wrote is in it.

import Foundation
import LinkRecords
import Words

/// The words of one question's card.
public struct AskWords: Sendable, Equatable {
    /// The sentence under the box: what kind of act it is, why one press is
    /// enough or why the stronger confirmation is needed, and when it closes.
    public let sentence: AppWords
    /// The yes.
    public let yes: AppWords
    /// The no.
    public let no: AppWords
}

/// The words for the question's card, with its closing time as it stands from
/// now in the zone given: a question may stay open for days.
public func askWords(for question: Question, now: Date, in zone: DrawingZone) -> AskWords {
    let kind = AskKind(of: question)
    let strong = question.level == .strong
    let answers = kind.answers(strong: strong)
    let middle = strong ? strongWords(question, kind: kind) : pressWords(question, kind: kind)
    let closes: AppWords =
        "No answer by " + nearMoment(question.expiresAt.date, now: now, in: zone)
        + " means no."
    return AskWords(
        sentence: .joined(
            [whatItIs(question, kind: kind), middle, closes].filter { !$0.text.isEmpty },
            separator: " "),
        yes: strong ? answers.yes + ", with Touch ID" : answers.yes,
        no: answers.no)
}

/// What a question asks to do, as far as its words go. A field a part is
/// plugged in for wins over the class of the act.
private enum AskKind {
    case push, job, skill, skillChange, email, post, draft, event, copy, read, several, other
    /// A folder of the Mac, and what was asked for in it.
    case folder(FolderAccess)
    /// A check, new or changed, with the words of its yes.
    case check(yes: AppWords)
    /// A change to a job there is, with the words of its yes.
    case jobChange(yes: AppWords)

    init(of question: Question) {
        if question.also?.isEmpty == false {
            self = .several
        } else if question.changedFiles != nil || question.change != nil {
            self = .push
        } else if let draft = question.proposesJob, draft.watch != nil {
            self = .check(yes: checkYes(draft))
        } else if let draft = question.proposesJob {
            self = draft.before == nil ? .job : .jobChange(yes: jobsChangeYes(draft))
        } else if let opens = question.opens {
            self = .folder(opens.access)
        } else if question.proposesSkill != nil {
            self = .skill
        } else if question.label == changedSkillLabel {
            self = .skillChange
        } else if question.label == "sent_email" {
            self = .email
        } else if question.label == "saved_email_draft" {
            self = .draft
        } else if question.label == "added_event" {
            self = .event
        } else if question.label == "saved_drive_copy" {
            self = .copy
        } else if question.actionClass == .externalMessage {
            self = .post
        } else if question.actionClass == .read {
            self = .read
        } else {
            self = .other
        }
    }

    func answers(strong: Bool) -> (yes: AppWords, no: AppWords) {
        switch self {
        case .push: ("Push", "Don't push")
        case .job: ("Keep it going", "Don't")
        case .check(let yes): (yes, CheckWords.dont)
        case .jobChange(let yes): (yes, "Don't")
        case .skill: ("Keep it", "Don't")
        case .skillChange: ("Change", "Don't")
        case .email: ("Send", "Don't send")
        case .post: ("Post", "Don't post")
        case .draft: ("Save draft", "Don't save")
        case .event: ("Add", "Don't add")
        case .copy: ("Make a copy", "Don't")
        case .folder(.change): ("Read and change", "Not now")
        case .folder: ("Read only", "Not now")
        case .several: ("Do them all", "Do none")
        // "once" says a press is for this act alone. The strong yes says how
        // it is given instead.
        case .read, .other: (strong ? "Allow" : "Allow once", "Don't allow")
        }
    }
}

/// What a yes to the question sends for good, while it waits its few seconds.
/// Nil when the yes is not held: nothing leaves this Mac, or an undo would put
/// it back.
func heldWords(for question: Question) -> AppWords? {
    let first = question.outward && !question.canUndo && question.actionClass != .read
    let more = (question.also ?? []).contains {
        $0.outward && !$0.canUndo && $0.actionClass != .read
    }
    guard question.level == .strong, first || more else { return nil }
    let what: AppWords =
        switch AskKind(of: question) {
        case .email: "Your email goes out"
        case .post: "Your message goes out"
        case .push: "Your change is pushed"
        case .event: "The event is added"
        case .several: "Your changes go out"
        default: "This goes out"
        }
    return what + " in a few seconds."
}

/// Whether the act stays on this Mac. A read that leaves it says what the
/// other side sees; any other act that leaves it says so in a few words. A
/// push, a post, a job and a skill say what they are in their own words.
private func whatItIs(_ question: Question, kind: AskKind) -> AppWords {
    let leaves = question.outward || (question.also ?? []).contains(where: \.outward)
    return switch (kind, leaves) {
    case (.read, true):
        "A read that sends something off this Mac: the other side sees what is asked for."
    case (.read, false): "A read that stays on this Mac."
    case (.other, true): "It sends something off this Mac."
    case (.several, true): "At least one of them sends something off this Mac."
    default: ""
    }
}

/// Why one press is enough.
private func pressWords(_ question: Question, kind: AskKind) -> AppWords {
    if case .skillChange = kind {
        // The tool has no undo of its own. The skill's page lists each
        // earlier text, with the way back to it.
        return "The skill's page keeps the old text, so one press is enough."
    }
    if case .check = kind {
        return "It only reads and tells you here. You can pause or delete it at any time."
    }
    if question.actionClass == .read {
        return "Nothing on your Mac changes, so one press is enough."
    }
    if case .several = kind {
        return question.canUndo && (question.also ?? []).allSatisfy(\.canUndo)
            ? "An undo can put them all back, so one press is enough."
            : "Not all of them can be undone. One press is enough for them."
    }
    if question.canUndo {
        return "An undo can put it back, so one press is enough."
    }
    return "It cannot be undone. One press is enough for it."
}

/// Why the stronger confirmation is needed, from the service's reason.
private func strongWords(_ question: Question, kind: AskKind) -> AppWords {
    let needs: AppWords = "so this yes needs the stronger confirmation."
    switch question.whyStrong {
    case .cannotUndo?:
        let what: AppWords =
            switch kind {
            case .push: "A push cannot be undone,"
            case .email: "An email cannot be unsent,"
            case .post: "A post cannot be unsent,"
            case .several: "Not all of these can be undone,"
            default: "This cannot be undone,"
            }
        return what + " " + needs
    case .outsideText?:
        let read: AppWords = "Lamplighter read text from outside before it asked, " + needs
        guard case .folder = kind else { return read }
        return read + " The folder stays open in later chats and jobs."
    case .othersSee?: return "Someone else will see this, " + needs
    case .standingChange?:
        switch kind {
        case .job:
            return "A job runs without you, so setting one up needs the stronger confirmation."
                + " You can pause or delete it at any time."
        case .jobChange:
            return "A job runs without you, so changing one needs the stronger confirmation."
        case .folder:
            return "It stays open in later chats and jobs, so this yes needs the stronger"
                + " confirmation. Hidden files in it stay closed."
                + " You can close it again in Settings."
        case .skill: return "A skill Lamplighter wrote outlasts this chat, " + needs
        default: return "This outlasts this chat, " + needs
        }
    case .addsPower?:
        return ChallengeWords.addsPower + needs
    default:
        return "This yes needs the stronger confirmation."
    }
}

/// The questions' wording tables, and the card's lines for its states.
public enum QuestionWords {
    /// How a question ended, beside its title once it is closed.
    public static let ending = WordTable<QuestionEnding>([
        .yes: "You said yes.",
        .no: "You said no.",
        .unexpected: "You said no, and that you did not expect it.",
        .expired: "No answer came in time, so it was a no.",
        .setAside: "You sent a message instead, so it did not run.",
        .runEnded: "Its run ended first.",
    ])

    /// An answer that is saved and waits.
    public static let answer = WordTable<Answer>([
        .yes: "Yes",
        .no: "No",
        .unexpected: "No, and you did not expect it",
    ])

    /// The kind of act: it picks the card's sentence and answers.
    public static let actionClass = WordTable<ActionClass>(
        neverShown: "It picks the card's sentence and answers, never words of its own")
    /// The level: it picks the order of the answers and the proof.
    public static let confirmLevel = WordTable<ConfirmLevel>(
        neverShown: "It picks the order of the answers and the proof, never words of its own")
    /// Why a question is strong: it picks a part of the card's sentence.
    public static let strongReason = WordTable<StrongReason>(
        neverShown: "It picks a part of the card's sentence, never words of its own")

    /// Over an answer that is saved and waits, before the answer and its time.
    public static let answerWaits: AppWords = "Your answer is saved and waits:"
    /// A saved answer a worker turned down: the answers are offered again.
    public static let answerNotTaken: AppWords = "Your answer was not taken. You can answer again."
    /// The control that reads the rest of a cut argument.
    public static let showAll: AppWords = "Show all of it"
    /// Beside an argument that is cut.
    public static let restNotShown: AppWords = "The rest is not shown yet"
    /// The line the Mac's prompt shows for a strong yes when the summary is
    /// not Lamplighter's own words. macOS puts it after "<app> is trying to".
    public static let promptReason: AppWords = "Confirm an action"
    /// Beside the mark on a card that waits for the owner's finger.
    public static let touchTheKey: AppWords = "Touch the key"
    /// Over the names of who gets what the yes would send.
    public static let goesTo: AppWords = "Goes to"
    /// Under the first names, as large as they are, when there are more.
    public static func andMore(_ count: Int) -> AppWords {
        "and \(count) more, in the box below"
    }
    /// Under a channel's id: a wrong one looks just like the right one.
    public static let onlyChannelID: AppWords =
        "This is a channel's id. Lamplighter doesn't know the channel's name."
    /// Under a channel's id whose name was asked for and did not come.
    public static let channelNameNotRead: AppWords =
        "This is only an id. The channel's name couldn't be read."
    /// In place of the names, when the change does not say them in a field for it.
    public static let othersWillSee: AppWords =
        "Others will see this. Read the box below for where it goes."
    /// Under the names, when others would see something else as well.
    public static let othersWillSeeMore: AppWords =
        "Others will see more than this. Read the box below for where it goes."
    /// In its place on a card that waits only after a click, as after a touch
    /// for the card before.
    public static let clickFirst: AppWords = "Click here first"
    /// In its place on a card that is not all in sight, or lies under a sheet.
    public static let showAllFirst: AppWords = "Scroll to see it all"
    /// The control that asks through the Mac's prompt, which takes the password too.
    public static let usePassword: AppWords = "Use your password"
    /// The yes to less than was asked: the folder is opened, and nothing in it changes.
    public static let onlyToRead: AppWords = "Read only, with Touch ID"
    /// The line the Mac's prompt shows for it.
    public static let onlyToReadPromptReason: AppWords = "Open a folder only to read"
    /// The control that says yes and adds a rule. The program's name follows it,
    /// then `alwaysAllowsHow`, and the three read as one sentence.
    public static let alwaysAllow: AppWords = "Always allow"
    /// After the program's name that "Always allow" is for.
    public static let alwaysAllowsHow: AppWords =
        "without asking, in every chat and job. You can take this back in Settings."
    /// The line the Mac's prompt shows for "Always allow". The program's name is
    /// the model's word, so it stands on the card and not here.
    public static let alwaysPromptReason: AppWords = "Always allow a command"
    /// Why it asks, for the rules a chat meets most. The service gives its own
    /// words for every rule, and they stand for the rest.
    public static func askedBecause(rule: String) -> AppWords? {
        switch rule {
        case "mode_ask": "Asked because this chat's mode is Ask"
        case "others_see": "Asked because someone else will see it"
        case "standing_change": "Asked because a job, skill or open folder outlasts this chat"
        case "tainted_standing":
            "Asked because this chat has read text from outside and this outlasts it"
        case "tainted_outward":
            "Asked because this chat has read text from outside and others can see this"
        case "no_rule": "Asked because no rule of yours covers it"
        case "others_skill": "Asked because this chat uses a skill someone else wrote"
        default: nil
        }
    }
    /// The control that opens the fields for the owner's own words.
    public static let changeFirst: AppWords = "Change the words first"
    /// The control that drops what the owner wrote.
    public static let cancelChange: AppWords = "Cancel"
    /// Under a field that holds several values.
    public static let oneOnEachLine: AppWords = "One on each line"
    /// Before the account a change would be made in, in its menu.
    public static let otherAccount: AppWords = "Use another account"
    /// The service would not take what the owner wrote.
    public static let changeDoesNotFit: AppWords =
        "This can't be sent as you wrote it. Check each field."
    /// The service did not answer when asked about what the owner wrote.
    public static let changeNotChecked: AppWords = "What you wrote could not be checked. Try again."
    /// The control for the answer `unexpected`.
    public static let notExpected: AppWords = "I did not expect this"

    /// Why an answer cannot be pressed, under the answers. Nil when the card
    /// says nothing: the control takes a press, it waits out its second, or
    /// no answer is drawn.
    public static func why(_ control: AnswerControl) -> AppWords? {
        switch control {
        case .enabled, .notArmed, .notOpen, .leftOut: nil
        case .closed: "The time to answer has passed. Lamplighter closes it soon."
        case .disabled(.disabled(let state)): state.controlsOffWords
        // Only a state of the service turns an answer off this way.
        case .disabled: nil
        case .notWhole: "Read all of it before you say yes."
        case .cannotReadWhole:
            "The rest could not be read, so this cannot be answered yes in the app."
        case .fieldNotShown:
            "This app cannot show all of this question, so it cannot be answered yes here."
        case .needsNewerApp: "This needs a newer Lamplighter."
        case .needsThisMacsKey: "This needs this Mac's key, which is set up in Settings."
        case .cannotConfirmHere: "Lamplighter takes no confirmation this app can give."
        }
    }
}
