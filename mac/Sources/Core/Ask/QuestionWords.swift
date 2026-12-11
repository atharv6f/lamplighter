// The app's own words on a question's card: the sentence under the box of
// arguments, the two answers, how a question ended, and why an answer cannot
// be pressed. The record has no such sentence, so the app picks it from the
// question's fields; nothing the model wrote is in it.

import Foundation
import LinkRecords
import Words

/// The words of one question's card, and the order of its answers.
public struct AskWords: Sendable, Equatable {
    /// The sentence under the box: what kind of act it is, why one press is
    /// enough or why the stronger confirmation is needed, and when it closes.
    public let sentence: AppWords
    /// The yes.
    public let yes: AppWords
    /// The no.
    public let no: AppWords
    /// Whether the yes is drawn before the no: on a `press` card it is, on a
    /// `strong` card the no comes first.
    public let yesFirst: Bool
}

/// The words for the question's card, with its closing time in the zone given.
public func askWords(for question: Question, in zone: DrawingZone) -> AskWords {
    let kind = AskKind(of: question)
    let strong = question.level == .strong
    let answers = kind.answers(strong: strong)
    let middle = strong ? strongWords(question, kind: kind) : pressWords(question)
    let closes: AppWords =
        "No answer by " + clockTime(question.expiresAt.date, in: zone)
        + " means no."
    return AskWords(
        sentence: .joined(
            [whatItIs(question, kind: kind), middle, closes].filter { !$0.text.isEmpty },
            separator: " "),
        yes: strong ? answers.yes + ", with Touch ID" : answers.yes,
        no: answers.no, yesFirst: !strong)
}

/// What a question asks to do, as far as its words go. A field a part is
/// plugged in for wins over the class of the act.
private enum AskKind {
    case push, job, skill, post, read, other

    init(of question: Question) {
        if question.changedFiles != nil || question.change != nil {
            self = .push
        } else if question.proposesJob != nil {
            self = .job
        } else if question.proposesSkill != nil {
            self = .skill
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
        case .job: ("Set up", "Don't")
        case .skill: ("Keep and try it", "Don't")
        case .post: ("Post", "Don't post")
        // "once" says a press is for this act alone. The strong yes says how
        // it is given instead.
        case .read, .other: (strong ? "Allow" : "Allow once", "Don't allow")
        }
    }
}

/// Whether the act stays on this Mac. A read that leaves it says what the
/// other side sees; any other act that leaves it says so in a few words. A
/// push, a post, a job and a skill say what they are in their own words.
private func whatItIs(_ question: Question, kind: AskKind) -> AppWords {
    switch (kind, question.outward) {
    case (.read, true):
        "A read that sends something off this Mac: the other side sees what is asked for."
    case (.read, false): "A read that stays on this Mac."
    case (.other, true): "It sends something off this Mac."
    default: ""
    }
}

/// Why one press is enough.
private func pressWords(_ question: Question) -> AppWords {
    if question.actionClass == .read {
        return "Nothing on your Mac changes, so one press is enough."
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
            case .post: "A post cannot be unsent,"
            default: "This cannot be undone,"
            }
        return what + " " + needs
    case .outsideText?:
        return "Lamplighter read text from outside before it asked, " + needs
    case .standingChange?:
        switch kind {
        case .job:
            return "A job runs without you, so setting one up needs the stronger confirmation."
                + " You can pause or remove it at any time."
        case .skill: return "A skill Lamplighter wrote outlasts this chat, " + needs
        default: return "This outlasts this chat, " + needs
        }
    case .addsPower?:
        return "This lets Lamplighter do more than it could, " + needs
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
    /// not Lamplighter's own words.
    public static let promptReason: AppWords = "Lamplighter asks you to confirm an action."
    /// The control for the answer `unexpected`.
    public static let notExpected: AppWords = "I did not expect this"

    /// Why an answer cannot be pressed, under the answers. Nil when the card
    /// says nothing: the control takes a press, it waits out its second, or
    /// no answer is drawn.
    public static func why(_ control: AnswerControl) -> AppWords? {
        switch control {
        case .enabled, .notArmed, .notOpen, .leftOut: nil
        case .closed: "The time to answer has passed. Lamplighter closes it soon."
        case .disabled(.disabled(let state)): state.answersOff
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

extension WatcherState {
    /// Why a control that sends an act is off in this state, in the words
    /// the lamp and the composer use for it.
    fileprivate var answersOff: AppWords {
        switch self {
        case .starting: "Waiting for Lamplighter to start"
        case .connecting: "Connecting"
        case .reconnecting: "Reconnecting"
        case .catchingUp: "Catching up"
        case .reading: "Lamplighter is checking runs that were cut off. Answer after that."
        case .safeMode: "Safe mode. Lamplighter takes your messages but does no work."
        case .notRunning: "Lamplighter is not running"
        case .notSetUp: "Lamplighter is not set up yet"
        case .cannotTalk: "Cannot talk to this Lamplighter"
        // Serving never turns a control off; a state this app does not know
        // does, and says so as the lamp does.
        case .serving, .notKnown: "In a state this app does not know"
        }
    }
}
