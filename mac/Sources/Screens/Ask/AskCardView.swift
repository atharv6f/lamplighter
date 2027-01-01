// A question from the agent, drawn as the canvas's ask card from the core's
// card: its heading, the tool and every argument whole, the app's sentence,
// the two answers in the order of the level, and the rule with "I did not
// expect this". The answers take a press only as the core's card allows, and
// the card tells it when it appears, moves or comes to the front or goes
// behind.

import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import Words

/// What the card needs from the page that draws it.
struct AskFacts {
    /// Whether the act of answering may be sent in the source's state.
    let maySend: MaySend
    /// The proof the table picked for a strong question, if any.
    let pick: ProofPick?
    /// The app's now, which the closing time is told from.
    let now: Date
    /// The zone times are drawn in.
    let zone: DrawingZone
    /// The source the card is drawn from, for the line the Mac's prompt shows.
    let source: LinkRole
    /// The marks of the owner's accounts, by their ids.
    var stamps: [String: AccountStamp] = [:]
}

/// A question, in its card, or in one line once it ended.
struct AskCardView: View {
    let card: QuestionCard
    let facts: AskFacts
    /// The views of the bodies whose parts the card was made with, drawn
    /// under the tool and its arguments.
    var bodies: [CardField: AnyView] = [:]
    /// "Later", on a page where the question may be put off.
    var later: LaterPress?
    /// Which answer was pressed last, so only its button shows the act on
    /// its way.
    @State private var pressed: PressedAnswer?
    /// Whether the card's own window is in front.
    @Environment(\.appearsActive) private var appearsActive
    @Environment(\.isUnderASheet) private var isUnderASheet
    @State private var sight = CardSight()
    /// Whether all of the card could be seen when it was last armed. A card that
    /// moved is armed again, so this is looked up again too.
    @State private var isInSight = false
    /// The chat the card stands in, which a changed word of a check goes to.
    @Environment(\.chatPart) private var chatPart

    var body: some View {
        if let ending = card.question.ending {
            AskedLine {
                QuestionHeadingView(heading: card.question.heading, role: .askedTitle, inRow: true)
            } how: {
                ShownValueView(QuestionWords.ending.shown(ending), role: .askedHow)
            }
        } else {
            openCard
                .seen(by: sight)
                .onChange(of: card.armed.isArmed) { _, armed in
                    isInSight = armed && sight.isWhole
                }
                .onChange(of: isReadyForFinger, initial: true) { _, ready in
                    if ready {
                        card.finger?.isReady(question)
                    } else {
                        card.finger?.isNotReady(question.id)
                    }
                }
                .onAppear { card.armed.appeared() }
                .onDisappear {
                    card.armed.gone()
                    card.finger?.isNotReady(card.question.id)
                }
                .onGeometryChange(for: CGRect.self) {
                    $0.frame(in: .global)
                } action: { _ in
                    card.armed.moved()
                }
                // The card's own window: one behind another draws the card
                // off, and coming to the front arms it a second later.
                .onChange(of: appearsActive, initial: true) { _, inFront in
                    inFront ? card.armed.windowCameToFront() : card.armed.windowWentBehind()
                }
                .task(id: card.question.id) { await card.waitForItsTime() }
                // Touch ID comes and goes with the lid, which the app is not told of.
                .task(id: appearsActive) { await card.finger?.look() }
                // The next question in the same place is a new card, which must
                // appear, and this one must go.
                .id(card.question.id)
        }
    }

    private var question: Question { card.question }

    @ViewBuilder private var openCard: some View {
        // Asked with other changes, it stands among them with all it says.
        if card.changes.count == 1, let plan = question.proposesJob.flatMap(checkPlan) {
            checkCard(plan)
        } else {
            plainCard
        }
    }

    /// A check only reads and tells, so its card is its sentence and one press.
    private func checkCard(_ plan: CheckPlan) -> some View {
        let sends = chatPart?.chat.sends
        let change = sends.map { sends in { (words: String) in ask(for: words, sends) } }
        return VStack(alignment: .leading, spacing: Space.inCard) {
            if let title = plan.title { JobsLineView(title, role: .askTitle) }
            TallBox(takesFreeRoom: true) {
                card.boxShows(to: $0, of: $1)
            } content: {
                VStack(alignment: .leading, spacing: Space.blocks) {
                    CheckPlanView(plan: plan, change: answerIsAtAnEnd ? change : nil)
                    // Such as which words of it go to a paid model.
                    bodies[.job]
                }
            }
            actions(
                card.controls(facts.maySend, pick: facts.pick),
                words: askWords(for: question, now: facts.now, in: facts.zone))
        }
        .askCardFace()
    }

    /// The owner wrote other words in the place of some on a check's card.
    private func ask(for change: String, _ sends: ChatSends) {
        Task { await sends.send(change) }
    }

    private var plainCard: some View {
        let controls = card.controls(facts.maySend, pick: facts.pick)
        let words = askWords(for: question, now: facts.now, in: facts.zone)
        let offersAnswers = card.question.answerWaiting == nil && drawsAnswers(controls.no)
        return AskCard(NeedsYouWords.needsYou) {
            QuestionHeadingView(heading: question.heading, role: .askTitle)
        } exact: {
            if let who = card.whoGetsIt { goesTo(who) }
            exactBox
        } why: {
            Phrase(words.sentence, .askWhy)
        } actions: {
            actions(controls, words: words)
        } foot: {
            if offersAnswers {
                AskFoot(control: QuestionWords.notExpected) {
                    ruleLine
                } notExpected: {
                    guard controls.no == .enabled else { return }
                    pressed = .no
                    Task { await card.pressUnexpected() }
                }
            } else {
                ruleLine
            }
        }
    }

    /// Who gets it, in the size of a page's title: larger than anything else on
    /// the card, since a touch is quicker than reading all of it.
    private func goesTo(_ who: WhoGetsIt) -> some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            if !who.names.isEmpty { Phrase(QuestionWords.goesTo, .note) }
            ForEach(Array(who.names.enumerated()), id: \.offset) { _, name in
                MarkedTextView(name.text, role: .pageTitle, outsideLabel: ShellWords.fromOutside)
                if let note = name.note { Phrase(note, .note) }
            }
            if who.more > 0 { Phrase(QuestionWords.andMore(who.more), .pageTitle) }
            if who.leavesSomeOut {
                Phrase(
                    who.names.isEmpty
                        ? QuestionWords.othersWillSee : QuestionWords.othersWillSeeMore,
                    .itemTitle)
            }
        }
    }

    /// Each change the question asks for, whole or to its cut, in a box of its
    /// own, under its own heading when there are several. The bodies of the
    /// fields the question carries follow in the first: only a question about
    /// one change has any.
    private var exactBox: some View {
        TallBox(takesFreeRoom: card.edits.isOpen) {
            card.boxShows(to: $0, of: $1)
        } content: {
            VStack(alignment: .leading, spacing: Space.related) {
                ForEach(Array(card.changes.enumerated()), id: \.element.step) { place, change in
                    changeBox(change, at: place)
                }
            }
        }
    }

    /// The tool by its plain name and the account it would use, then each
    /// argument's name and its value whole or to its cut, then an edit's lines.
    /// Names from the code are for Developer pages only.
    private func changeBox(_ change: AskedChange, at place: Int) -> some View {
        ExactBox {
            if card.changes.count > 1 {
                QuestionHeadingView(heading: change.heading, role: .askedTitle)
            }
            switch ToolNames.name(change.tool) {
            case .words(let words): Phrase(words, .exactName)
            case .named(let name): RecordTextView(name, role: .exactName)
            }
            AskedAccountChoice(card: card, change: change, stamps: facts.stamps)
            let fields = card.edits.isOpen ? card.fields(of: change) : []
            ForEach(card.named(in: change), id: \.index) { index, argument in
                RecordTextView(ToolNames.argument(argument.name), role: .exactName)
                if let field = fields.first(where: { $0.name == argument.name }) {
                    AskedField(field: field, step: change.step, edits: card.edits)
                        .disabled(!takesChanges)
                } else {
                    MarkedTextView(
                        card.shown(argument, in: change), role: .exact,
                        outsideLabel: ShellWords.fromOutside)
                }
                if argument.value.cut {
                    FlowRow(spacing: Space.inCard) {
                        Phrase(QuestionWords.restNotShown, .note)
                        TextLink(QuestionWords.showAll) {
                            Task { await card.showWhole(argument: index, ofChange: place) }
                        }
                    }
                }
            }
            if !change.edit.isEmpty { DiffLinesView(lines: change.edit) }
            ForEach(CardField.allCases.filter { place == 0 && bodies[$0] != nil }, id: \.self) {
                field in
                bodies[field]
            }
        }
    }

    @ViewBuilder private var ruleLine: some View {
        if let words = QuestionWords.askedBecause(rule: question.rule) {
            Phrase(words, .askRule)
        } else {
            MarkedTextView(
                question.ruleReason, role: .askRule, outsideLabel: ShellWords.fromOutside)
        }
    }

    @ViewBuilder
    private func actions(_ controls: AnswerControls, words: AskWords) -> some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let waiting = question.answerWaiting {
                FlowRow(spacing: Space.related) {
                    Phrase(QuestionWords.answerWaits, .note)
                    ShownValueView(QuestionWords.answer.shown(waiting.answer), role: .note)
                    Phrase(clockTime(waiting.at.date, in: facts.zone), .note)
                }
            } else if drawsAnswers(controls.no) {
                if card.answerNotTaken {
                    Phrase(QuestionWords.answerNotTaken, .note)
                }
                // Why an answer cannot be pressed is read before the
                // answers, not found under them after a press did nothing.
                if let why = QuestionWords.why(
                    controls.yes == controls.no ? controls.no : controls.yes)
                {
                    Phrase(why, .note)
                }
                if let trouble = card.changesTrouble { Phrase(trouble, .note) }
                // At the card's bottom right with the yes last, on every
                // card, so the main act always stands in the same place.
                FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                    later
                    if card.canChangeWords, controls.yes != .cannotReadWhole {
                        TextLink(QuestionWords.changeFirst, icon: .edit) { card.changeWords() }
                            .disabled(!takesChanges)
                    }
                    if card.edits.isOpen {
                        // In place of the no: the question then stands as it
                        // was asked, with its no.
                        Button(QuestionWords.cancelChange.text) { card.cancelChanges() }
                            .buttonStyle(.canvas(.line, height: .small))
                            .disabled(!takesChanges)
                    } else {
                        noButton(words.no, control: controls.no)
                    }
                    if card.opensOnlyToRead { readOnlyButton(control: controls.yes) }
                    if card.waitsForFinger(facts.pick) {
                        fingerYes(words.yes, control: controls.yes)
                    } else {
                        yesButton(words.yes, control: controls.yes)
                    }
                }
                if let program = card.alwaysAllows {
                    alwaysRow(program, control: controls.yes)
                }
            }
            if let answer = card.answer,
                let after = actAfter(
                    answer.state, canTryAgain: answer.canTryAgain,
                    proofNotPossible: answer.proofNotPossible)
            {
                // A refusal's "Try again" is a new press of an answer, and the
                // answers stand above it. The chat at work is the question's own.
                ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                    switch offer {
                    case .tryAgain: Task { await answer.tryAgain() }
                    case .seeWhatWasSaved: answer.seeWhatWasSaved()
                    case .pressAgain, .openWorkingChat: break
                    }
                }
            }
        }
    }

    private func yesButton(_ words: AppWords, control: AnswerControl) -> some View {
        ActButton(words, kind: .ink, height: .small, state: buttonState(.yes)) {
            guard control == .enabled else { return }
            askThroughThePrompt()
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    private func askThroughThePrompt() {
        pressed = .yes
        if let ask = yesAsk {
            Task { await card.pressYes(proving: ask) }
        } else {
            Task { await card.pressYes() }
        }
    }

    /// What the proof of a strong yes is asked for.
    private var yesAsk: ProofAsk? {
        guard question.level == .strong, let pick = facts.pick else { return nil }
        return ProofAsk(
            pick: pick, signing: question.sign,
            reason: reasonLine(
                question.title, otherwise: QuestionWords.promptReason, source: facts.source))
    }

    /// The yes the card waits for by itself, and the way to give it with the
    /// password. The card has the turn to wait only while the yes would take a
    /// press, so it waits for no finger while it moves or is behind.
    private func fingerYes(_ words: AppWords, control: AnswerControl) -> some View {
        let takesPress = control == .enabled && answerIsAtAnEnd
        let state = fingerMarkState(takesPress: takesPress)
        return FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            TextLink(QuestionWords.usePassword) {
                guard takesPress else { return }
                askThroughThePrompt()
            }
            .disabled(!takesPress)
            FingerMarkView(yes: words, state: state) {
                card.finger?.clicked(question.id)
            }
        }
        .task(id: state == .waits) {
            guard state == .waits, let ask = yesAsk else { return }
            pressed = .yes
            await card.waitForTouch(proving: ask, facts.maySend) { sight.isWhole }
        }
    }

    private func fingerMarkState(takesPress: Bool) -> FingerMarkState {
        guard takesPress else { return .off }
        guard isReadyForFinger else { return .notInSight }
        return card.finger?.holder == question.id ? .waits : .needsClick
    }

    /// Whether a touch could be this card's yes now: it would take a press, and
    /// the owner can see all of it.
    private var isReadyForFinger: Bool {
        card.waitsForFinger(facts.pick) && answerIsAtAnEnd && isInSight && !isUnderASheet
            && card.controls(facts.maySend, pick: facts.pick).yes == .enabled
    }

    /// Beside the whole yes, since it is the same yes with less in it.
    private func readOnlyButton(control: AnswerControl) -> some View {
        ActButton(
            QuestionWords.onlyToRead, kind: .line, height: .small,
            state: buttonState(.readOnly)
        ) {
            guard control == .enabled, answerIsAtAnEnd, let pick = facts.pick else { return }
            pressed = .readOnly
            let reason = reasonLine(
                nil, otherwise: QuestionWords.onlyToReadPromptReason, source: facts.source)
            Task { await card.pressReadOnly(proving: pick, reason: reason) }
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    /// Under the answers and not among them, since it says yes to more than this.
    private func alwaysRow(_ program: String, control: AnswerControl) -> some View {
        FlowRow(spacing: Space.related, packedTo: .trailing) {
            TextLink(QuestionWords.alwaysAllow) {
                guard control == .enabled, answerIsAtAnEnd, let pick = facts.pick else { return }
                pressed = .yes
                let reason = reasonLine(
                    nil, otherwise: QuestionWords.alwaysPromptReason, source: facts.source)
                Task { await card.pressAlways(proving: pick, reason: reason) }
            }
            .accessibilityHint(Text(verbatim: program))
            .disabled(control != .enabled || !answerIsAtAnEnd)
            RecordTextView(RecordText(program), role: .exactName)
            Phrase(QuestionWords.alwaysAllowsHow, .note)
        }
    }

    private func noButton(_ words: AppWords, control: AnswerControl) -> some View {
        ActButton(words, kind: .line, height: .small, state: buttonState(.no)) {
            guard control == .enabled else { return }
            pressed = .no
            Task { await card.pressNo() }
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    private func buttonState(_ answer: PressedAnswer) -> ActButtonState {
        answerIsAtAnEnd || pressed != answer ? .ready : .sending
    }

    /// Whether no answer is on its way. The reader's card has none to send.
    private var answerIsAtAnEnd: Bool {
        !card.isChecking && card.answer?.state.isAtAnEnd ?? true
    }

    /// Whether what the owner writes can still go with their answer.
    private var takesChanges: Bool { answerIsAtAnEnd && card.answer != nil }
}

/// The answers with a button of their own, so only the pressed one shows that it
/// is on its way.
private enum PressedAnswer {
    case yes
    case readOnly
    case no
}

/// Whether the answers are drawn at all: not for a question that is not open
/// or was refused as not open, and not on the reader.
private func drawsAnswers(_ control: AnswerControl) -> Bool {
    control != .notOpen && control != .leftOut
}

/// The account a change would be made in, with the others it could be made in
/// behind it when there are some.
private struct AskedAccountChoice: View {
    let card: QuestionCard
    let change: AskedChange
    let stamps: [String: AccountStamp]
    @State private var isOpen = false

    var body: some View {
        if let asked = change.account {
            let others = card.otherAccounts(for: change)
            let picked = card.edits.account(of: change.step)
            let line = AskedAccountLine(head: AskedAccountHead(picked ?? asked, stamps: stamps))
            if others.isEmpty || !card.isOpen || card.answer == nil {
                line
            } else {
                Button {
                    isOpen.toggle()
                } label: {
                    HStack(spacing: Space.related) {
                        line
                        IconView(.down, size: .size12).foregroundStyle(Palette.ink3)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.press(.link))
                .accessibilityHint(Text(verbatim: QuestionWords.otherAccount.text))
                .disabled(card.isChecking || card.answer?.state.isAtAnEnd == false)
                .menuOverPage(isOpen: isOpen) {
                    PageMenu(close: { isOpen = false }) {
                        entry(asked, picked: picked == nil) { card.pick(nil, for: change.step) }
                        ForEach(others, id: \.id) { other in
                            entry(other, picked: picked?.id == other.id) {
                                card.pick(other, for: change.step)
                            }
                        }
                    }
                }
            }
        }
    }

    private func entry(
        _ account: AskedAccount, picked: Bool, pick: @escaping () -> Void
    ) -> some View {
        MenuEntry(
            label: Text(RecordTextView.drawn(AskedAccountHead(account).line)),
            mark: picked ? .chosen : .none
        ) {
            isOpen = false
            pick()
        }
    }
}

/// The field for the owner's own words in place of one argument's.
private struct AskedField: View {
    let field: EditField
    let step: ItemId
    let edits: QuestionEdits

    var body: some View {
        let name = Text(RecordTextView.drawn(ToolNames.argument(field.name)))
        Group {
            if field.form == .yesNo {
                Toggle(isOn: isOn) { name }
                    .toggleStyle(.canvasSwitch)
                    .labelsHidden()
            } else if field.isTall {
                TextEditor(text: text).textAreaLook(lines: field.name == "body" ? 6 : 2)
                if field.form == .lines { Phrase(QuestionWords.oneOnEachLine, .groupNote) }
            } else {
                TextField(text: text, prompt: Text(verbatim: "")) { name }
                    .fieldLook()
            }
        }
        .accessibilityLabel(name)
    }

    private var text: Binding<String> {
        Binding {
            edits.value(of: field, in: step)
        } set: {
            edits.write($0, in: field, of: step)
        }
    }

    private var isOn: Binding<Bool> {
        Binding {
            text.wrappedValue == "true"
        } set: {
            text.wrappedValue = $0 ? "true" : "false"
        }
    }
}

/// The account a question's action would be made in, and why that one.
private struct AskedAccountLine: View {
    let head: AskedAccountHead

    var body: some View {
        HStack(spacing: Space.related) {
            AccountStampView(head.stamp, size: .chip)
            VStack(alignment: .leading, spacing: 0) {
                RecordTextView(head.line, role: .itemTitle)
                if let person = head.person {
                    RecordTextView(person, role: .itemDetail).lineLimit(1)
                }
                if let why = head.why { ShownValueView(why, role: .itemDetail) }
            }
        }
    }
}
