// The app's own words on a question's card: the two answers, how a question
// ended, and why an answer cannot be pressed. The record has no such words, so
// the app picks them from the question's fields; nothing the model wrote is in
// them.

import LinkRecords
import Words

/// The words of the two answers to a question.
public struct AskWords: Sendable, Equatable {
    /// The yes: the action itself, such as "Send". It never says how the owner
    /// confirms, since that is a setting and macOS asks for it after the press.
    public let yes: AppWords
    /// The no.
    public let no: AppWords
}

/// The answers of a question's card.
public func askWords(for question: Question) -> AskWords {
    let answers = AskKind(of: question).answers
    return AskWords(yes: answers.yes, no: answers.no)
}

/// What a question asks to do, as far as its words go. A field a part is
/// plugged in for wins over the class of the act.
private enum AskKind {
    case push, job, skill, skillChange, email, post, draft, event, copy, deletion, several
    case other
    /// A folder of the Mac, and what was asked for in it.
    case folder(FolderAccess)
    /// A check, new or changed, with the words of its yes.
    case check(yes: AppWords)
    /// A change to a job there is, with the words of its yes.
    case jobChange(yes: AppWords)

    init(of question: Question) {
        if question.deletes == true {
            self = .deletion
        } else if question.isEveryEmail {
            self = .email
        } else if question.isAboutSeveral {
            self = .several
        } else if question.changedFiles != nil || question.change != nil {
            self = .push
        } else if let draft = question.proposesJob, draft.watch != nil {
            self = .check(yes: checkYes(draft))
        } else if let draft = question.proposesJob {
            self = draft.before == nil ? .job : .jobChange(yes: jobsChangeYes(draft))
        } else if let opens = question.opens {
            self = .folder(opens.access)
        } else if question.label == newSkillLabel {
            self = .skill
        } else if question.label == changedSkillLabel {
            self = .skillChange
        } else if question.label == "saved_email_draft" {
            self = .draft
        } else if question.label == "added_event" {
            self = .event
        } else if question.label == "saved_drive_copy" {
            self = .copy
        } else if question.actionClass == .externalMessage {
            // What names who it is to is sent, by email or not. The rest is posted.
            self = question.arguments.contains { $0.name == "to" } ? .email : .post
        } else {
            self = .other
        }
    }

    var answers: (yes: AppWords, no: AppWords) {
        switch self {
        case .push: ("Push", "Don't push")
        case .job, .skill: ("Create", "Cancel")
        case .check(let yes): (yes, CheckWords.cancel)
        case .jobChange(let yes): (yes, "Cancel")
        case .skillChange: ("Update", "Don't update")
        case .email: ("Send", "Don't send")
        case .post: ("Post", "Don't post")
        case .draft: ("Save draft", "Don't save")
        case .event: ("Add", "Don't add")
        case .copy: ("Save", "Don't save")
        case .deletion: ("Delete", "Cancel")
        case .folder(.change): ("Read and write", "Don't allow")
        case .folder, .several, .other: ("Allow", "Don't allow")
        }
    }
}

/// The line for a yes that waits its few seconds before it is sent, for a yes
/// that sends something for good. Nil when the yes is not held: nothing leaves
/// this Mac, or an undo would put it back. `sent` are the changes that go.
func heldWords(for question: Question, sending sent: [AskedChange]) -> AppWords? {
    guard sent.contains(where: \.isSentForGood) else { return nil }
    return switch AskKind(of: question) {
    case .email where sent.count > 1: "Sending \(sent.count) emails"
    case .email: "Sending"
    case .post: "Posting"
    case .push: "Pushing"
    case .event: "Adding the event"
    case .deletion: "Deleting"
    default: "Sending"
    }
}

/// The questions' wording tables, and the card's lines for its states.
public enum QuestionWords {
    /// How a question ended, beside its title once it is closed.
    public static let ending = WordTable<QuestionEnding>([
        .yes: "Approved",
        .no: "Declined",
        .unexpected: "Declined and reported",
        .expired: "Expired",
        .setAside: "Skipped",
        .runEnded: "Stopped",
    ])

    /// An answer that is saved and waits.
    public static let answer = WordTable<Answer>([
        .yes: "Yes",
        .no: "No",
        .unexpected: "No, and reported as unexpected",
    ])

    /// The kind of act: it picks the card's answers.
    public static let actionClass = WordTable<ActionClass>(
        neverShown: "It picks the card's answers, never words of its own")
    /// The level: it picks whether a proof is asked for.
    public static let confirmLevel = WordTable<ConfirmLevel>(
        neverShown: "It picks whether a proof is asked for, never words of its own")
    /// Why a question is grave, for a channel that asks for a typed code.
    public static let strongReason = WordTable<StrongReason>(
        neverShown: "It is for a channel that asks for a typed code, which this app is not")

    /// Over an answer that is saved and waits, before the answer and its time.
    public static let answerWaits: AppWords = "Your answer:"
    /// A saved answer a worker turned down: the answers are offered again.
    public static let answerNotTaken: AppWords = "Your answer wasn't accepted. Answer again."
    /// The control that reads the rest of a cut argument.
    public static let showAll: AppWords = "Show all"
    /// Beside an argument that is cut.
    public static let restNotShown: AppWords = "More text"
    /// The line the Mac's prompt shows for a strong yes when the summary is
    /// not Lamplighter's own words. macOS puts it after "<app> is trying to".
    public static let promptReason: AppWords = "Confirm an action"
    /// Beside what is so before a change to one of Lamplighter's own pages.
    public static let now: AppWords = "Now"
    /// Under a channel's id: a wrong one looks just like the right one.
    public static let onlyChannelID: AppWords = "Channel name unknown"
    /// The yes to less than was asked: the folder is opened, and nothing in it changes.
    public static let onlyToRead: AppWords = "Read only"
    /// The line the Mac's prompt shows for it.
    public static let onlyToReadPromptReason: AppWords = "Open a folder only to read"
    /// The tick that makes the yes a rule as well. The program's name follows it.
    public static let alwaysAllow: AppWords = "Always allow"
    /// The line the Mac's prompt shows for "Always allow". The program's name is
    /// the model's word, so it stands on the card and not here.
    public static let alwaysPromptReason: AppWords = "Always allow a command"
    /// The tick that moves the chat from Ask to Auto with the yes.
    public static let stopAskingHere: AppWords = "Don't ask again in this chat"
    /// The name of the control with what is seldom needed.
    public static let more: AppWords = "More"
    /// Shows why the question is asked.
    public static let showReason: AppWords = "Show reason"
    /// Why it asks, for the rules a chat meets most. The service gives its own
    /// words for every rule, and they stand for the rest.
    public static func askedBecause(rule: String) -> AppWords? {
        switch rule {
        case "mode_ask": "This chat is set to Ask"
        case "others_see": "Other people will see it"
        case "standing_change": "It stays in effect after this chat"
        case "tainted_standing": "This chat read outside text, and this stays in effect after it"
        case "tainted_outward": "This chat read outside text, and other people can see this"
        case "no_rule": "No rule covers it"
        case "others_skill": "This chat uses a skill someone else wrote"
        default: nil
        }
    }
    /// The control that opens the fields for the owner's own words.
    public static let edit: AppWords = "Edit"
    /// What VoiceOver says for it, since the owner's own message has an "Edit" too.
    public static let editRequest: AppWords = "Edit request"
    /// The control that drops what the owner wrote.
    public static let discardChanges: AppWords = "Discard changes"
    /// Under a field that holds several values.
    public static let oneOnEachLine: AppWords = "One on each line"
    /// Beside the address an email comes from.
    public static let from: AppWords = "From"
    /// Beside the account anything else is made in.
    public static let account: AppWords = "Account"
    /// Before the account a change would be made in, in its menu.
    public static let otherAccount: AppWords = "Change account"
    /// The service would not take what the owner wrote.
    public static let changeDoesNotFit: AppWords =
        "This can't be sent as written. Check each field."
    /// The service did not answer when asked about what the owner wrote.
    public static let changeNotChecked: AppWords = "Your changes couldn't be checked. Try again."
    /// The control for the answer `unexpected`.
    public static let notExpected: AppWords = "Report as unexpected"

    /// Why an answer cannot be pressed, under the answers. Nil when the card
    /// says nothing: the control takes a press, it waits out its second, or
    /// no answer is drawn.
    public static func why(_ control: AnswerControl) -> AppWords? {
        switch control {
        case .enabled, .notArmed, .notOpen, .leftOut, .nothingTicked: nil
        case .closed: "Expired"
        case .disabled(.disabled(let state)): state.controlsOffWords
        // Only a state of the service turns an answer off this way.
        case .disabled: nil
        case .notWhole: "Scroll to the end first."
        case .cannotReadWhole:
            "Some of it couldn't be read, so it can't be approved here."
        case .fieldNotShown:
            "This app can't show all of it, so it can't be approved here."
        case .needsNewerApp: "This needs a newer Lamplighter."
        case .needsThisMacsKey: "This needs this Mac's key, which is set up in Settings."
        case .cannotConfirmHere: "This can't be approved in the app."
        }
    }
}
