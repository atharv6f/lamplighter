// The ask card for a question from the agent: its fields whole before a yes,
// its answers, and when each may be pressed. Threads plug in the bodies of
// the fields a question may carry; the frame, the answers and the rules are
// the base's.

import Foundation
import LinkRecords
import Observation
import Ports
import Words

/// A field a question may carry, whose body a thread plugs in.
public enum CardField: Sendable, Hashable, CaseIterable {
    /// `changed_files` or `change`: a change to push.
    case change
    /// `proposes_job`: a job and its check.
    case job
    /// A new skill: the line that says when it is used, and its text.
    case skill
}

/// A body a thread plugs into the card for one field. It cannot change the
/// answers, the arming or the order of the card: it says only whether every
/// cut text it shows has been read to its end, and it is told when the
/// question it draws is replaced.
@MainActor public protocol CardPart: AnyObject {
    /// Whether every cut text the part shows is on the card whole.
    var isWhole: Bool { get }
    /// Whether a cut text the part shows could not be read whole, so the
    /// question cannot be answered yes in the app.
    var cannotReadWhole: Bool { get }
    /// The names of the call's arguments that the part shows in words of its
    /// own, so the card does not list them a second time.
    var argumentsItShows: Set<String> { get }
    /// The stream brought the question with a new mark of what was shown.
    /// The part draws the new record from its start: a text it read whole for
    /// the old one no longer counts, and `cannotReadWhole` is false again, so
    /// a failed read never refuses the yes on the record that replaced it.
    func recordChanged(to question: Question)
}

extension CardPart {
    /// Most parts show what the call's arguments do not say.
    public var argumentsItShows: Set<String> { [] }
}

/// One change a question asks for. Most ask for one; a question for several
/// changes of one reply has one of these for each, in the order they would run.
public struct AskedChange: Sendable, Equatable {
    /// The step that asks.
    public let step: ItemId
    /// The tool.
    public let tool: String
    /// What would be done, and to what: "Change this file?" and its name.
    public let heading: QuestionHeading
    /// The account it would be made in. Nil for a change in no account.
    public let account: AskedAccount?
    /// Whether somebody else would see it once it is done.
    let isSeenByOthers: Bool
    /// Whether it leaves this Mac and no undo brings it back.
    let isSentForGood: Bool
    /// The channel or the person it is sent to, for a call that has only the id.
    var goesTo: GoesTo?
    /// The fixed name for what the call would do.
    let label: String?
    /// What it is now, for a change to one of Lamplighter's own pages.
    public var was: String?
    /// Every argument, each replaced by its whole once read.
    public internal(set) var arguments: [Argument]

    /// For an edit of a file or a skill, the lines it takes out and puts in, all of them.
    /// Empty for any other call, and while a text of it is cut: the texts then
    /// stand among the arguments, each with the way to the rest of it.
    public var edit: [DiffLine] {
        guard !arguments.contains(where: \.value.cut) else { return [] }
        return editedLines(label: label, arguments: arguments)
    }

    /// Whether it is an email, sent or drafted.
    public var isEmail: Bool { [sentEmailLabel, "saved_email_draft"].contains(label) }

    /// The arguments drawn by name: all but those in `shown`, which a part of
    /// the card draws, those the lines of `edit` stand for, and an edit's
    /// "replace all" when it is off, as it is unless the call says so.
    func named(besides shown: Set<String>) -> [(index: Int, argument: Argument)] {
        let isEdit = !edit.isEmpty
        let inEdit = isEdit ? argumentsInEdit(label: label) : nil
        let drawn = shown.union(inEdit ?? [])
        return arguments.enumerated().filter { _, argument in
            let isOff = argument.name == "replace_all" && argument.value.text == "false"
            return !drawn.contains(argument.name) && !(isEdit && isOff)
        }
        .map { (index: $0.offset, argument: $0.element) }
    }
}

/// The state of one question's card.
@MainActor @Observable public final class QuestionCard {
    /// The question as the card draws it.
    public private(set) var question: Question
    /// The changes it asks for, in the order they would run. There is always one.
    public private(set) var changes: [AskedChange]
    /// Whether a cut argument could not be read whole, so the question cannot
    /// be answered yes in the app. No and "Report as unexpected" still work.
    public private(set) var cannotReadWhole = false
    /// Whether a saved answer was turned down by a worker: the stream brought
    /// the question open again with no answer waiting. The answers are
    /// offered again, with a line that says so.
    public private(set) var answerNotTaken = false
    /// Whether the service refused the last answer as `not_open`. No answer
    /// is offered until the stream brings the question's next state: no call
    /// reads one question, and it may still be open with an answer waiting.
    public private(set) var refusedAsNotOpen = false
    /// Whether part of what it asks for is still below the box it scrolls in,
    /// never brought into sight.
    public private(set) var hasMoreBelow = false
    /// What the owner wrote in place of the question's words.
    public let edits = QuestionEdits()
    /// Why the service would not take what the owner wrote. Nil until it says so.
    public private(set) var changesTrouble: AppWords?
    /// Whether what the owner wrote is being checked, before the yes to it.
    public private(set) var isChecking = false
    /// Whether the card's answers take a press now.
    public let armed: Armed
    /// The act that sends the answer. None on the reader, which takes no
    /// act, so its card offers no answer.
    public let answer: ActControl<QuestionAnswerParams, QuestionAnswerReturns>?
    /// The act that moves the chat to Auto. None on the reader.
    private let modeSet: ActControl<SessionSetModeParams, SessionSetModeReturns>?
    /// The owner ticked "Always allow": the yes adds the rule too.
    public var isAlways = false
    /// The owner ticked "Don't ask again in this chat".
    public var stopsAskingHere = false

    /// Whether the question's time passed by the card's clock. A view that
    /// asks for the controls is drawn again when it turns.
    public private(set) var timeIsUp = false

    /// How far down the box shows, and how tall what it holds is.
    @ObservationIgnored private var inBox: (bottom: Double, height: Double)?
    @ObservationIgnored private let client: LinkClient
    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private let parts: [CardField: any CardPart]
    /// Where a yes that can't be taken back waits before it is sent.
    @ObservationIgnored private let held: HeldSends?

    /// Makes the card for the question, with the parts the threads plugged in.
    public convenience init(
        question: Question, runner: ActRunner, clock: any Clock,
        parts: [CardField: any CardPart] = [:]
    ) {
        self.init(
            question: question, client: runner.client,
            answer: runner.control(for: Calls.questionAnswer),
            modeSet: runner.control(for: Calls.sessionSetMode),
            held: runner.held, clock: clock, parts: parts)
    }

    /// Makes the card for a question the reader draws: it shows the question
    /// whole, reading a cut text through the reader's client, and offers no
    /// answer.
    public convenience init(
        question: Question, readingThrough client: LinkClient, clock: any Clock,
        parts: [CardField: any CardPart] = [:]
    ) {
        self.init(
            question: question, client: client, answer: nil, modeSet: nil, held: nil,
            clock: clock, parts: parts)
    }

    private init(
        question: Question, client: LinkClient,
        answer: ActControl<QuestionAnswerParams, QuestionAnswerReturns>?,
        modeSet: ActControl<SessionSetModeParams, SessionSetModeReturns>?,
        held: HeldSends?, clock: any Clock,
        parts: [CardField: any CardPart]
    ) {
        self.question = question
        changes = question.changes
        armed = Armed(clock: clock)
        self.answer = answer
        self.held = held
        self.modeSet = modeSet
        self.client = client
        self.clock = clock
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

    /// The program every command of which "Always allow" would let run, or nil when
    /// the question does not offer it. A rule of another shape than this app knows
    /// is not offered, since the card could not say what it allows. Nor is one beside
    /// the owner's own words: the rule was made for the command as it was asked.
    public var alwaysAllows: String? {
        guard !edits.isTouched, let command = question.always,
            command.count == 2, command[1] == "*"
        else { return nil }
        return command[0]
    }

    /// The title of the card.
    public var heading: QuestionHeading { question.cardHeading(count: changesToMake.count) }

    /// The changes the yes would be to: all but those the owner left out.
    var changesToMake: [AskedChange] { changes.filter { !edits.isLeftOut($0.step) } }

    /// Whether a change can be left out of the yes: it is one of several.
    public var canLeaveOut: Bool { changes.count > 1 && answer != nil && isOpen }

    /// The owner ticked a change of several, or took its tick away.
    public func include(_ isIn: Bool, _ step: ItemId) {
        guard canLeaveOut else { return }
        edits.leaveOut(!isIn, step)
        changesTrouble = nil
        // The title and the yes say something else now.
        armed.moved()
    }

    /// Whether the yes can also end the asking in this chat: the chat asks only
    /// because its mode is Ask. Not once it read outside text, since the service
    /// then takes a confirmation of its own for the looser mode.
    public var canStopAskingHere: Bool {
        guard question.rule == "mode_ask", modeSet != nil,
            let session = client.store.sessions[question.session]
        else { return false }
        return session.mode == .ask && !session.readOutside
    }

    /// Whether the yes waits its few seconds, or the no of something that would
    /// have been sent. The card gives its place to the line with Undo.
    public var isHeld: Bool { answer?.state == .held }

    /// The proofs the service takes for the yes as it stands. Empty when a press
    /// is enough.
    public var accepts: [ProofKind] {
        if isAlways, alwaysAllows != nil { return question.acceptsAlways ?? [] }
        return question.level == .strong ? question.accepts : []
    }

    private var needsProof: Bool {
        question.level == .strong || !accepts.isEmpty
    }

    /// The arguments of one change that are drawn by name. A part draws only
    /// for a question about one change, which is then the first.
    public func named(in change: AskedChange) -> [(index: Int, argument: Argument)] {
        change.named(besides: shownByParts)
    }

    private var shownByParts: Set<String> {
        parts.values.reduce(into: []) { $0.formUnion($1.argumentsItShows) }
    }

    /// The stream brought the question again. A question whose mark of what
    /// was shown changed is drawn anew and armed again from zero, and a
    /// prompt for its proof is taken back.
    public func update(_ newer: Question) {
        guard newer.id == question.id else { return }
        refusedAsNotOpen = false
        if newer.answerWaiting != nil || newer.ending != nil {
            answerNotTaken = false
        } else if question.answerWaiting != nil {
            answerNotTaken = true
        }
        if newer.shown != question.shown {
            changes = newer.changes
            cannotReadWhole = false
            // What was written was written over words that are gone.
            edits.drop()
            changesTrouble = nil
            isAlways = false
            for part in parts.values { part.recordChanged(to: newer) }
            // The new record may be as tall as the old, and the box then tells nothing.
            inBox.map { startReading($0) }
            armed.recordChanged()
            answer?.recordChanged()
        }
        question = newer
    }

    /// The box of what is asked for shows down to `bottom` of `height`. Once its
    /// end was in sight it counts as read, until it holds something else.
    public func boxShows(to bottom: Double, of height: Double) {
        let now = (bottom: bottom, height: height)
        if abs((inBox?.height ?? .infinity) - height) > 1 {
            startReading(now)
        } else if isAtItsEnd(now) {
            hasMoreBelow = false
        }
        inBox = now
    }

    private func startReading(_ box: (bottom: Double, height: Double)) {
        hasMoreBelow = !isAtItsEnd(box)
    }

    /// Within a point, since sizes are rounded to pixels.
    private func isAtItsEnd(_ box: (bottom: Double, height: Double)) -> Bool {
        box.bottom >= box.height - 1
    }

    /// Reads the whole of a cut argument of a change and puts it in its place.
    public func showWhole(argument index: Int, ofChange place: Int = 0) async {
        guard changes.indices.contains(place),
            changes[place].arguments.indices.contains(index)
        else { return }
        let cut = changes[place].arguments[index]
        guard cut.value.cut else { return }
        let shown = question.shown
        guard let whole = await readWhole(cut.value, client: client) else {
            cannotReadWhole = true
            return
        }
        guard question.shown == shown else { return }
        changes[place].arguments[index] = Argument(name: cut.name, value: whole)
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

    /// What the answers do now by the card's clock.
    public func controls(_ maySend: MaySend, pick: ProofPick?) -> AnswerControls {
        controls(maySend, pick: pick, now: timeIsUp ? question.expiresAt.date : clock.now())
    }

    /// Waits on the card's clock until the question's time passes, then
    /// says so, so the answers close while the card is drawn. The view runs
    /// it while the card is on screen.
    public func waitForItsTime() async {
        let left = question.expiresAt.date.timeIntervalSince(clock.now())
        if left > 0 {
            guard await clock.wait(seconds: left), !Task.isCancelled else { return }
        }
        timeIsUp = true
    }

    /// The owner pressed no. The no of something that would have been sent waits
    /// too, so a slip can be taken back.
    public func pressNo() async {
        let wait = heldWords(for: question, sending: changes) == nil ? nil : holdingNo(question)
        await give(.no, holding: wait)
    }

    /// The owner pressed "Report as unexpected".
    public func pressUnexpected() async {
        await give(.unexpected, holding: nil)
    }

    /// The owner pressed yes. When the yes needs a proof, macOS asks for it
    /// first, by the pick made for `accepts`. What can't be taken back then waits
    /// a few seconds, with Undo in view.
    public func pressYes(pick: ProofPick?) async {
        guard armed.isArmed, let answer, !changesToMake.isEmpty else { return }
        let always = isAlways && alwaysAllows != nil
        let stops = stopsAskingHere && canStopAskingHere
        guard let version = await version() else { return }
        let drawn = question
        let params: @MainActor (Proof?) -> QuestionAnswerParams = {
            QuestionAnswerParams(
                question: drawn.id, answer: .yes, shown: version.shown, changes: version.changes,
                proof: $0, always: always ? true : nil)
        }
        if needsProof {
            guard let pick else { return }
            let reason =
                always
                ? reasonLine(
                    nil, otherwise: QuestionWords.alwaysPromptReason, source: client.role)
                : reasonLine(
                    drawn.title, otherwise: QuestionWords.promptReason, source: client.role)
            await answer.press(
                proving: ProofAsk(
                    pick: pick, signing: always ? drawn.signAlways : version.sign, reason: reason),
                until: drawn.expiresAt, holding: holding(drawn), params,
                stillAsShown: stillAsShown)
        } else {
            await answer.press(
                params(nil), until: drawn.expiresAt, holding: holding(drawn),
                stillAsShown: stillAsShown)
        }
        held?.ended(drawn.id, answer.state)
        noteNotOpen()
        if stops, answer.state == .done { await stopAsking(in: drawn.session) }
    }

    /// Moves the chat to Auto. If it read outside text meanwhile, the service asks
    /// for a confirmation, and the chat then stays as it is.
    private func stopAsking(in session: SessionId) async {
        await modeSet?.press(SessionSetModeParams(session: session, mode: .auto))
        modeSet?.cancel()
    }

    /// The wait of a yes that can't be taken back, with Undo in view. Nil when it
    /// goes at once.
    private func holding(_ drawn: Question) -> (@MainActor () async -> Bool)? {
        let sent = changesAsWritten.filter { !edits.isLeftOut($0.step) }
        guard let held, let words = heldWords(for: drawn, sending: sent) else { return nil }
        let to = sent.count == 1 ? WhoGetsIt(sent)?.onlyName : nil
        return { await held.wait(for: drawn.id, words: words, to: to) }
    }

    private func holdingNo(_ drawn: Question) -> (@MainActor () async -> Bool)? {
        guard let held else { return nil }
        return { await held.wait(for: drawn.id, words: HeldWords.notSent, to: nil) }
    }

    /// Whether the yes can be to less: a folder that was asked for to change can
    /// be opened only to read.
    public var opensOnlyToRead: Bool { question.opens?.access == .change }

    /// The owner pressed the yes that opens the folder only to read. It signs a text
    /// of its own, so it can never become the yes to change what is in it.
    public func pressReadOnly(pick: ProofPick?) async {
        guard opensOnlyToRead, armed.isArmed, let answer else { return }
        let drawn = question
        let params: @MainActor (Proof?) -> QuestionAnswerParams = {
            QuestionAnswerParams(
                question: drawn.id, answer: .yes, shown: drawn.shown, proof: $0, readOnly: true)
        }
        if needsProof {
            guard let pick else { return }
            let reason = reasonLine(
                nil, otherwise: QuestionWords.onlyToReadPromptReason, source: client.role)
            await answer.press(
                proving: ProofAsk(pick: pick, signing: drawn.signReadOnly, reason: reason),
                until: drawn.expiresAt, params, stillAsShown: stillAsShown)
        } else {
            await answer.press(params(nil), stillAsShown: stillAsShown)
        }
        noteNotOpen()
    }

    private func give(_ given: Answer, holding: (@MainActor () async -> Bool)?) async {
        guard armed.isArmed, let answer else { return }
        let drawn = question
        await answer.press(
            QuestionAnswerParams(question: drawn.id, answer: given, shown: drawn.shown),
            until: drawn.expiresAt, holding: holding, stillAsShown: stillAsShown)
        held?.forget(drawn.id)
        noteNotOpen()
    }

    /// The changes with what the owner wrote in the place of what was asked.
    var changesAsWritten: [AskedChange] {
        changes.map { change in
            var written = change
            // The name was read in the question's own account. In another, the same
            // id may be another channel.
            if edits.account(of: change.step) != nil { written.goesTo = nil }
            for field in fields(of: change) {
                guard let at = change.arguments.firstIndex(where: { $0.name == field.name }),
                    let text = edits.written(in: field, of: change.step)
                else { continue }
                written.arguments[at] = Argument(name: field.name, value: text)
            }
            return written
        }
    }

    /// The fields the owner may write in for one change.
    public func fields(of change: AskedChange) -> [EditField] {
        change.fields(question.changeable(change.step))
    }

    /// The other accounts a change could be made in.
    public func otherAccounts(for change: AskedChange) -> [AskedAccount] {
        question.changeable(change.step)?.accounts ?? []
    }

    /// Whether the owner can open fields to write in: some change has one, and
    /// all of it is on the card.
    public var canChangeWords: Bool {
        answer != nil && isOpen && !edits.isOpen && changes.contains { !fields(of: $0).isEmpty }
    }

    /// Opens the fields for the owner's own words.
    public func changeWords() {
        guard canChangeWords else { return }
        edits.open()
        armed.moved()
    }

    /// The owner picked an account for a change. Nil goes back to the one asked
    /// about. The card says something else now, so it is armed again from zero.
    public func pick(_ account: AskedAccount?, for step: ItemId) {
        edits.pick(account, for: step)
        changesTrouble = nil
        armed.moved()
    }

    /// Drops what the owner wrote and picked: the question stands as it was asked.
    public func cancelChanges() {
        edits.cancel()
        changesTrouble = nil
        armed.moved()
    }

    /// What a yes now is a yes to: the question as asked, or what the owner
    /// made of it, which the service checks first and gives a mark of its
    /// own. Nil when it would not take it, or the question changed meanwhile.
    private func version() async -> AskedVersion? {
        let asked = question
        let changes = edits.changes(of: self.changes.map(\.step))
        guard !changes.isEmpty else {
            return AskedVersion(shown: asked.shown, sign: asked.sign, changes: nil)
        }
        guard !isChecking else { return nil }
        isChecking = true
        changesTrouble = nil
        defer { isChecking = false }
        let answer = await client.read(
            Calls.questionWithChanges,
            QuestionWithChangesParams(question: asked.id, shown: asked.shown, changes: changes)
        ) { _ in }
        guard question.shown == asked.shown,
            edits.changes(of: self.changes.map(\.step)) == changes
        else { return nil }
        switch answer {
        case .answered(let made):
            return AskedVersion(shown: made.shown, sign: made.sign, changes: changes)
        case .refused:
            changesTrouble = QuestionWords.changeDoesNotFit
        default:
            changesTrouble = QuestionWords.changeNotChecked
        }
        return nil
    }

    private func noteNotOpen() {
        if case .refused(let refusal) = answer?.state, refusal.refusal?.reason == "not_open" {
            refusedAsNotOpen = true
        }
    }

    /// Whether the open question still has the mark the press was made on.
    private func stillAsShown() -> Bool {
        let shown = question.shown
        return client.store.openQuestions[question.id]?.shown == shown
    }

    private var fieldsSet: Set<CardField> { question.cardFields }

    /// Why no answer may be pressed, if none may.
    private func closedReason(_ maySend: MaySend, now: Date) -> AnswerControl? {
        if maySend == .leftOut || answer == nil { return .leftOut }
        guard isOpen, !refusedAsNotOpen else { return .notOpen }
        if now >= question.expiresAt.date { return .closed }
        if !maySend.sends { return .disabled(maySend) }
        return nil
    }

    /// Why the yes may not be pressed when the no may, if it may not.
    private func yesControl(_ pick: ProofPick?) -> AnswerControl? {
        if cannotReadWhole || parts.values.contains(where: \.cannotReadWhole) {
            return .cannotReadWhole
        }
        // A part answers below for the texts it shows.
        if changes.contains(where: { named(in: $0).contains(where: \.argument.value.cut) }) {
            return .notWhole
        }
        if hasMoreBelow { return .notWhole }
        if changesToMake.isEmpty { return .nothingTicked }
        if !fieldsNotShown.isEmpty { return .fieldNotShown }
        if parts.values.contains(where: { !$0.isWhole }) { return .notWhole }
        guard [.press, .strong].contains(question.level) else { return .needsNewerApp }
        guard needsProof else { return nil }
        return switch pick {
        case .signature, .presence: nil
        case .needsThisMacsKey: .needsThisMacsKey
        case .cannotConfirmHere, nil: .cannotConfirmHere
        }
    }
}

/// What a yes is a yes to: its mark, the text a signature of it signs, and
/// what the owner changed.
private struct AskedVersion {
    let shown: Hash
    let sign: String?
    let changes: [CallChanges]?
}

extension Question {
    /// The fields the question carries that a part draws on its card.
    public var cardFields: Set<CardField> {
        var set: Set<CardField> = []
        if changedFiles != nil || change != nil { set.insert(.change) }
        if proposesJob != nil { set.insert(.job) }
        if label == newSkillLabel, also?.isEmpty != false { set.insert(.skill) }
        return set
    }
}

/// What the card's answers do now. "Report as unexpected" does what no does.
public struct AnswerControls: Sendable, Equatable {
    /// No, and "Report as unexpected".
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
    /// A cut text on the card is not yet read to its end, or part of the card
    /// was never scrolled into sight.
    case notWhole
    /// Every change of several was left out, so there is nothing to say yes to.
    case nothingTicked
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
