// The ask card for a question from the agent: its fields whole before a yes,
// its answers, and when each may be pressed. Threads plug in the bodies of
// the fields a question may carry; the frame, the answers and the rules are
// the base's.

import Foundation
import LinkRecords
import Observation
import Ports

/// A field a question may carry, whose body a thread plugs in.
public enum CardField: Sendable, Hashable, CaseIterable {
    /// `changed_files` or `change`: a change to push.
    case change
    /// `proposes_job`: a job and its check.
    case job
    /// `proposes_skill`: a skill's text.
    case skill
}

/// A body a thread plugs into the card for one field. It cannot change the
/// answers, the arming or the order of the card: it says only whether every
/// cut text it shows has been read to its end.
@MainActor public protocol CardPart: AnyObject {
    /// Whether every cut text the part shows is on the card whole.
    var isWhole: Bool { get }
}

/// The state of one question's card.
@MainActor @Observable public final class QuestionCard {
    /// The question as the card draws it.
    public private(set) var question: Question
    /// Its arguments, each replaced by its whole once read.
    public private(set) var arguments: [Argument]
    /// Whether a cut argument could not be read whole, so the question cannot
    /// be answered yes in the app. No and "I did not expect this" still work.
    public private(set) var cannotReadWhole = false
    /// Whether the card's answers take a press now.
    public let armed: Armed
    /// The act that sends the answer.
    public let answer: ActControl<QuestionAnswerParams, QuestionAnswerReturns>

    @ObservationIgnored private let client: LinkClient
    @ObservationIgnored private let parts: [CardField: any CardPart]

    /// Makes the card for the question, with the parts the threads plugged in.
    public init(
        question: Question, runner: ActRunner, clock: any Clock,
        parts: [CardField: any CardPart] = [:]
    ) {
        self.question = question
        arguments = question.arguments
        armed = Armed(clock: clock)
        answer = runner.control(for: Calls.questionAnswer)
        client = runner.client
        self.parts = parts
    }

    /// The fields the question carries that no part is plugged in for. The
    /// card says it cannot show all of the question, and the yes is disabled.
    public var fieldsNotShown: Set<CardField> {
        fieldsSet.subtracting(parts.keys)
    }

    /// Whether answers are offered at all: only for a question in the store's
    /// open questions, with no answer saved and waiting and no ending.
    public var isOpen: Bool {
        client.store.openQuestions[question.id] != nil && question.answerWaiting == nil
            && question.ending == nil
    }

    /// The stream brought the question again. A question whose mark of what
    /// was shown changed is drawn anew and armed again from zero, and a
    /// prompt for its proof is taken back.
    public func update(_ newer: Question) {
        guard newer.id == question.id else { return }
        if newer.shown != question.shown {
            arguments = newer.arguments
            cannotReadWhole = false
            armed.recordChanged()
            answer.recordChanged()
        }
        question = newer
    }

    /// Reads the whole of a cut argument and puts it in its place.
    public func showWhole(argument index: Int) async {
        guard arguments.indices.contains(index), arguments[index].value.cut else { return }
        let shown = question.shown
        guard let whole = await readWhole(arguments[index].value, client: client) else {
            cannotReadWhole = true
            return
        }
        guard question.shown == shown else { return }
        arguments[index] = Argument(name: arguments[index].name, value: whole)
        // The card grew, so it is armed again from zero.
        armed.moved()
    }

    /// What the answers do now, given whether the act may be sent, the proof
    /// the table picked for a strong question, and the time.
    public func controls(_ maySend: MaySend, pick: ProofPick?, now: Date) -> AnswerControls {
        if let closed = closedReason(maySend, now: now) {
            return AnswerControls(no: closed, yes: closed)
        }
        let no: AnswerControl = armed.isArmed ? .enabled : .notArmed
        return AnswerControls(no: no, yes: yesControl(pick) ?? no)
    }

    /// The owner pressed no.
    public func pressNo() async {
        await press(.no)
    }

    /// The owner pressed "I did not expect this".
    public func pressUnexpected() async {
        await press(.unexpected)
    }

    /// The owner pressed yes on a `press` question.
    public func pressYes() async {
        guard question.level == .press else { return }
        await press(.yes)
    }

    /// The owner pressed yes on a `strong` question: the proof first, then
    /// the answer with the proof in it.
    public func pressYes(proving ask: ProofAsk) async {
        guard question.level == .strong, armed.isArmed else { return }
        let drawn = question
        let withProof: @MainActor (Proof) -> QuestionAnswerParams = {
            QuestionAnswerParams(question: drawn.id, answer: .yes, shown: drawn.shown, proof: $0)
        }
        await answer.press(
            proving: ask, until: drawn.expiresAt, withProof, stillAsShown: stillAsShown)
    }

    private func press(_ given: Answer) async {
        guard armed.isArmed else { return }
        let params = QuestionAnswerParams(
            question: question.id, answer: given, shown: question.shown)
        await answer.press(params, stillAsShown: stillAsShown)
    }

    /// Whether the open question still has the mark the press was made on.
    private func stillAsShown() -> Bool {
        let shown = question.shown
        return client.store.openQuestions[question.id]?.shown == shown
    }

    private var fieldsSet: Set<CardField> {
        var set: Set<CardField> = []
        if question.changedFiles != nil || question.change != nil { set.insert(.change) }
        if question.proposesJob != nil { set.insert(.job) }
        if question.proposesSkill != nil { set.insert(.skill) }
        return set
    }

    /// Why no answer may be pressed, if none may.
    private func closedReason(_ maySend: MaySend, now: Date) -> AnswerControl? {
        if maySend == .leftOut { return .leftOut }
        guard isOpen else { return .notOpen }
        if now >= question.expiresAt.date { return .closed }
        if !maySend.sends { return .disabled(maySend) }
        return nil
    }

    /// Why the yes may not be pressed when the no may, if it may not.
    private func yesControl(_ pick: ProofPick?) -> AnswerControl? {
        if cannotReadWhole { return .cannotReadWhole }
        if arguments.contains(where: \.value.cut) { return .notWhole }
        if !fieldsNotShown.isEmpty { return .fieldNotShown }
        if parts.values.contains(where: { !$0.isWhole }) { return .notWhole }
        switch question.level {
        case .press:
            return nil
        case .strong:
            switch pick {
            case .signature, .presence: return nil
            case .needsThisMacsKey: return .needsThisMacsKey
            case .cannotConfirmHere, nil: return .cannotConfirmHere
            }
        default:
            return .needsNewerApp
        }
    }
}

/// What the card's answers do now. "I did not expect this" does what no does.
public struct AnswerControls: Sendable, Equatable {
    /// No, and "I did not expect this".
    public let no: AnswerControl
    /// Yes.
    public let yes: AnswerControl

    /// Makes the pair from its two controls.
    public init(no: AnswerControl, yes: AnswerControl) {
        self.no = no
        self.yes = yes
    }
}

/// What one answer does now.
public enum AnswerControl: Sendable, Equatable {
    /// It takes the press.
    case enabled
    /// Disabled until a second has passed since the card last appeared or
    /// changed.
    case notArmed
    /// No answer is offered: the question is not among the open ones, an
    /// answer is saved and waits, or it ended.
    case notOpen
    /// The question's time passed by the app's clock. The answers wait,
    /// disabled, until the stream says how it ended.
    case closed
    /// Disabled in this state, with its words: safe mode, reading, no link.
    case disabled(MaySend)
    /// Not drawn: on the reader.
    case leftOut
    /// A cut text on the card is not yet read to its end.
    case notWhole
    /// A cut text could not be read, so the question cannot be answered yes
    /// in the app.
    case cannotReadWhole
    /// A field the question carries has no part plugged in.
    case fieldNotShown
    /// A level this app does not know.
    case needsNewerApp
    /// Only this Mac's key is taken, and it holds none enrolled.
    case needsThisMacsKey
    /// The service takes no proof this app can give.
    case cannotConfirmHere
}
