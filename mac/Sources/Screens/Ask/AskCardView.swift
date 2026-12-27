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
}

/// A question, in its card, or in one line once it ended.
struct AskCardView: View {
    let card: QuestionCard
    let facts: AskFacts
    /// The views of the bodies whose parts the card was made with, drawn
    /// under the tool and its arguments.
    var bodies: [CardField: AnyView] = [:]
    /// Which answer was pressed last, so only its button shows the act on
    /// its way.
    @State private var pressedYes: Bool?
    /// Whether the card's own window is in front.
    @Environment(\.appearsActive) private var appearsActive

    var body: some View {
        if let ending = card.question.ending {
            AskedLine {
                QuestionHeadingView(heading: card.question.heading, role: .askedTitle, inRow: true)
            } how: {
                ShownValueView(QuestionWords.ending.shown(ending), role: .askedHow)
            }
        } else {
            openCard
                .onAppear { card.armed.appeared() }
                .onDisappear { card.armed.gone() }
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
        }
    }

    private var question: Question { card.question }

    private var openCard: some View {
        let controls = card.controls(facts.maySend, pick: facts.pick)
        let words = askWords(for: question, now: facts.now, in: facts.zone)
        let offersAnswers = card.question.answerWaiting == nil && drawsAnswers(controls.no)
        return AskCard {
            QuestionHeadingView(heading: question.heading, role: .askTitle)
        } exact: {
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
                    pressedYes = false
                    Task { await card.pressUnexpected() }
                }
            } else {
                ruleLine
            }
        }
    }

    /// Each change the question asks for, whole or to its cut, in a box of its
    /// own, under its own heading when there are several. The bodies of the
    /// fields the question carries follow in the first: only a question about
    /// one change has any.
    private var exactBox: some View {
        TallBox {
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
    /// argument's name and its value whole or to its cut, then an edit's lines. Names from the code are for
    /// Developer pages only.
    private func changeBox(_ change: AskedChange, at place: Int) -> some View {
        ExactBox {
            if card.changes.count > 1 {
                QuestionHeadingView(heading: change.heading, role: .askedTitle)
            }
            switch ToolNames.name(change.tool) {
            case .words(let words): Phrase(words, .exactName)
            case .named(let name): RecordTextView(name, role: .exactName)
            }
            AskedAccountChoice(card: card, change: change)
            let fields = card.edits.isOpen ? card.fields(of: change) : []
            ForEach(card.named(in: change), id: \.index) { index, argument in
                RecordTextView(ToolNames.argument(argument.name), role: .exactName)
                if let field = fields.first(where: { $0.name == argument.name }) {
                    AskedField(field: field, step: change.step, edits: card.edits)
                        .disabled(!takesChanges)
                } else {
                    MarkedTextView(
                        argument.value, role: .exact, outsideLabel: ShellWords.fromOutside)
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
                    yesButton(words.yes, control: controls.yes)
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
        ActButton(words, kind: .ink, height: .small, state: buttonState(yes: true)) {
            guard control == .enabled else { return }
            pressedYes = true
            if question.level == .strong, let pick = facts.pick {
                let ask = ProofAsk(
                    pick: pick, signing: question.sign,
                    reason: reasonLine(
                        question.title, otherwise: QuestionWords.promptReason,
                        source: facts.source))
                Task { await card.pressYes(proving: ask) }
            } else {
                Task { await card.pressYes() }
            }
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    private func noButton(_ words: AppWords, control: AnswerControl) -> some View {
        ActButton(words, kind: .line, height: .small, state: buttonState(yes: false)) {
            guard control == .enabled else { return }
            pressedYes = false
            Task { await card.pressNo() }
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    private func buttonState(yes: Bool) -> ActButtonState {
        answerIsAtAnEnd || pressedYes != yes ? .ready : .sending
    }

    /// Whether no answer is on its way. The reader's card has none to send.
    private var answerIsAtAnEnd: Bool {
        !card.isChecking && card.answer?.state.isAtAnEnd ?? true
    }

    /// Whether what the owner writes can still go with their answer.
    private var takesChanges: Bool { answerIsAtAnEnd && card.answer != nil }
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
    @State private var isOpen = false

    var body: some View {
        if let asked = change.account {
            let others = card.otherAccounts(for: change)
            let picked = card.edits.account(of: change.step)
            let line = AskedAccountLine(head: AskedAccountHead(picked ?? asked))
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
