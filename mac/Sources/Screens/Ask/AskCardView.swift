// A question from the agent, drawn as the approval card from the core's card:
// its title with the menu of what is seldom needed, the action itself, and one
// row of buttons. The answers take a press only as the core's card allows, and
// the card tells it when it appears, moves or comes to the front or goes behind.
// Whether macOS then asks the owner to authenticate is a setting, so the card
// says nothing of it.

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
    /// The proof the table picked for the yes, if it needs one.
    let pick: ProofPick?
    /// The zone times are drawn in.
    let zone: DrawingZone
    /// The marks of the owner's accounts, by their ids.
    var stamps: [String: AccountStamp] = [:]
}

/// A question, in its card, or in one line once it ended.
struct AskCardView: View {
    let card: QuestionCard
    let facts: AskFacts
    /// The views of the bodies whose parts the card was made with, drawn
    /// under the action's values.
    var bodies: [CardField: AnyView] = [:]
    /// Puts the question off until tomorrow. Nil where it can't be.
    var remindTomorrow: (() -> Void)?
    /// Which answer was pressed last, so only its button shows the act on
    /// its way.
    @State private var pressed: PressedAnswer?
    @State private var menuIsOpen = false
    @State private var showsReason = false
    /// Whether the card's own window is in front.
    @Environment(\.appearsActive) private var appearsActive
    /// The chat the card stands in, which a changed word of a check goes to.
    @Environment(\.chatPart) private var chatPart

    var body: some View {
        if let ending = card.question.ending {
            AskedLine {
                QuestionHeadingView(heading: card.question.heading, role: .askedTitle, inRow: true)
            } how: {
                ShownValueView(QuestionWords.ending.shown(ending), role: .askedHow)
            }
        } else if !card.isHeld {
            openCard
                .simultaneousGesture(
                    TapGesture().onEnded { card.armed.pressedEarly() },
                    including: card.armed.isArmed ? .subviews : .all
                )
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
                // The next question in the same place is a new card, which must
                // appear, and this one must go.
                .id(card.question.id)
        }
    }

    private var question: Question { card.question }

    /// The owner wrote other words in the place of some on a check's card.
    private func ask(for change: String, _ sends: ChatSends) {
        Task { await sends.send(change) }
    }

    private var openCard: some View {
        let controls = card.controls(facts.maySend, pick: facts.pick)
        return ApprovalCard {
            QuestionHeadingView(heading: card.heading, role: .askTitle)
        } menu: {
            HStack(spacing: Space.related) {
                edit(controls)
                menu(controls)
            }
        } content: {
            if showsReason { reason }
            // Asked with other changes, a check stands among them with all it says.
            if card.changes.count == 1, let plan = question.proposesJob.flatMap(checkPlan) {
                checkBox(plan)
            } else {
                changesBox
            }
        } actions: {
            actions(controls)
        }
    }

    /// Opens the fields to write in, and then lets go of what was written. It
    /// stands beside the title, since it is no answer.
    @ViewBuilder private func edit(_ controls: AnswerControls) -> some View {
        if question.answerWaiting == nil, drawsAnswers(controls.no) {
            if card.edits.isOpen {
                Button {
                    card.cancelChanges()
                } label: {
                    PressWords(QuestionWords.discardChanges)
                }
                .buttonStyle(.press(.link))
                .disabled(!takesChanges)
            } else if card.canChangeWords, controls.yes != .cannotReadWhole {
                Button {
                    card.changeWords()
                } label: {
                    PressWords(QuestionWords.edit, icon: .edit)
                }
                .buttonStyle(.press(.link))
                .accessibilityLabel(Text(verbatim: QuestionWords.editRequest.text))
                .disabled(!takesChanges)
            }
        }
    }

    // What is seldom needed.

    private func menu(_ controls: AnswerControls) -> some View {
        Button {
            menuIsOpen.toggle()
        } label: {
            IconView(.more, size: .size18).foregroundStyle(Palette.ink3)
                .frame(width: 28, height: 28)
                .contentShape(Rectangle())
        }
        .buttonStyle(.press(.link))
        .accessibilityLabel(Text(verbatim: QuestionWords.more.text))
        .menuOverPage(isOpen: menuIsOpen) {
            PageMenu(close: { menuIsOpen = false }) {
                if let remindTomorrow {
                    MenuEntry(NeedsYouWords.later) {
                        menuIsOpen = false
                        remindTomorrow()
                    }
                }
                if question.answerWaiting == nil, controls.no == .enabled, answerIsAtAnEnd {
                    MenuEntry(QuestionWords.notExpected) {
                        menuIsOpen = false
                        pressed = .no
                        Task { await card.pressUnexpected() }
                    }
                }
                MenuEntry(QuestionWords.showReason, mark: showsReason ? .chosen : .none) {
                    menuIsOpen = false
                    showsReason.toggle()
                }
            }
        }
    }

    @ViewBuilder private var reason: some View {
        if let words = QuestionWords.askedBecause(rule: question.rule) {
            Phrase(words, .askWhy)
        } else {
            MarkedTextView(
                question.ruleReason, role: .askWhy, outsideLabel: ShellWords.fromOutside)
        }
    }

    // The action itself.

    /// Each change the question asks for, whole or to its cut. Of several, each has
    /// a box to tick, so the owner can leave some out. The bodies of the fields the
    /// question carries follow in the first: only a question about one change has any.
    private var changesBox: some View {
        TallBox(takesFreeRoom: card.edits.isOpen) {
            card.boxShows(to: $0, of: $1)
        } content: {
            VStack(alignment: .leading, spacing: Space.inCard) {
                if let notes = card.question.notes {
                    MarkedTextView(notes, role: .askWhy, outsideLabel: ShellWords.fromOutside)
                }
                ForEach(Array(card.changes.enumerated()), id: \.element.step) { place, change in
                    if place > 0 { Hairline() }
                    if card.changes.count > 1 {
                        severalRow(change, at: place)
                    } else if card.drawsByName(change) {
                        ChangeView(
                            card: card, change: change, place: place, stamps: facts.stamps,
                            takesChanges: takesChanges)
                    }
                }
                ForEach(CardField.allCases.filter { bodies[$0] != nil }, id: \.self) { field in
                    bodies[field]
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    /// A check in its sentence, whose words can be pressed.
    private func checkBox(_ plan: CheckPlan) -> some View {
        let sends = chatPart?.chat.sends
        let change = sends.map { sends in { (words: String) in ask(for: words, sends) } }
        return TallBox(takesFreeRoom: true) {
            card.boxShows(to: $0, of: $1)
        } content: {
            VStack(alignment: .leading, spacing: Space.blocks) {
                CheckPlanView(plan: plan, change: answerIsAtAnEnd ? change : nil)
                // Such as which words of it go to a paid model.
                bodies[.job]
            }
        }
    }

    private func severalRow(_ change: AskedChange, at place: Int) -> some View {
        let isIn = Binding {
            !card.edits.isLeftOut(change.step)
        } set: {
            card.include($0, change.step)
        }
        return VStack(alignment: .leading, spacing: Space.related) {
            TickRow(isOn: isIn) {
                QuestionHeadingView(heading: change.heading, role: .itemTitle, inRow: true)
            }
            .disabled(!card.canLeaveOut || !takesChanges)
            ChangeView(
                card: card, change: change, place: place, stamps: facts.stamps,
                takesChanges: takesChanges
            )
            .padding(.leading, TickBox.side + Space.blocks)
            .opacity(isIn.wrappedValue ? 1 : 0.5)
        }
    }

    // The answers.

    @ViewBuilder
    private func actions(_ controls: AnswerControls) -> some View {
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
                ticks
                answers(controls)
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

    /// What else the yes may do, each only once the owner ticks it.
    @ViewBuilder private var ticks: some View {
        if let program = card.alwaysAllows {
            TickRow(
                isOn: Binding {
                    card.isAlways
                } set: {
                    card.isAlways = $0
                }
            ) {
                FlowRow(spacing: Space.inControl) {
                    Phrase(QuestionWords.alwaysAllow, .askWhy)
                    RecordTextView(RecordText(program, look: .mono), role: .askWhy)
                }
            }
            .disabled(!takesChanges)
        }
        if card.canStopAskingHere {
            TickRow(
                isOn: Binding {
                    card.stopsAskingHere
                } set: {
                    card.stopsAskingHere = $0
                }
            ) {
                Phrase(QuestionWords.stopAskingHere, .askWhy)
            }
            .disabled(!takesChanges)
        }
    }

    private func answers(_ controls: AnswerControls) -> some View {
        let words = askWords(for: question)
        return ApprovalButtons {
            answer(words.no, .no, kind: .line, control: controls.no) { await card.pressNo() }
            if card.opensOnlyToRead {
                answer(QuestionWords.onlyToRead, .readOnly, kind: .line, control: controls.yes) {
                    await card.pressReadOnly(pick: facts.pick)
                }
            }
            answer(
                words.yes, .yes, kind: question.deletes == true ? .delete : .ink,
                control: controls.yes
            ) { await card.pressYes(pick: facts.pick) }
        }
    }

    private func answer(
        _ words: AppWords, _ which: PressedAnswer, kind: ButtonKind, control: AnswerControl,
        press: @escaping @MainActor () async -> Void
    ) -> some View {
        ActButton(
            words, kind: kind, state: answerIsAtAnEnd || pressed != which ? .ready : .sending
        ) {
            guard control == .enabled, answerIsAtAnEnd else { return }
            pressed = which
            Task { await press() }
        }
        .disabled(control != .enabled || !answerIsAtAnEnd)
    }

    /// Whether no answer is on its way. The reader's card has none to send.
    private var answerIsAtAnEnd: Bool {
        !card.isChecking && card.answer?.state.isAtAnEnd ?? true
    }

    /// Whether what the owner writes or ticks can still go with their answer.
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

/// The line between two parts of a card.
private struct Hairline: View {
    var body: some View { Rectangle().fill(Palette.line).frame(height: 1) }
}

/// The widest a value's name stands beside it.
private let nameWidth: CGFloat = 72
/// How far below a field's top its words begin.
private let wordsInField: CGFloat = 11

/// The arguments whose text a person reads rather than checks sign by sign.
private let proseArguments: Set<String> = ["body", "text", "message", "description", "content"]

/// One change: who it is for, the account it is made in, its short values with
/// their names beside them, then its long texts.
private struct ChangeView: View {
    let card: QuestionCard
    let change: AskedChange
    let place: Int
    let stamps: [String: AccountStamp]
    /// Whether what the owner writes can still go with their answer.
    let takesChanges: Bool

    var body: some View {
        let layout = card.layout(of: change)
        VStack(alignment: .leading, spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                // The app has no question of its own for it, so its title names nothing.
                if case .harness = change.heading { tool }
                if let was = change.was { now(was) }
                ForEach(layout.people) { row($0) }
                AskedAccountChoice(card: card, change: change, stamps: stamps)
                ForEach(layout.short) { row($0) }
            }
            ForEach(layout.long) { long($0) }
            if !change.edit.isEmpty { DiffLinesView(lines: change.edit) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private var tool: some View {
        switch ToolNames.name(change.tool) {
        case .words(let words): Phrase(words, .pairName)
        case .named(let name): RecordTextView(name, role: .pairName)
        }
    }

    /// What a setting or a page of Lamplighter's says before the change asked for.
    private func now(_ was: String) -> some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            Phrase(QuestionWords.now, .pairName)
                .frame(minWidth: nameWidth, alignment: .leading)
            RecordTextView(RecordText(was), role: .pairValue)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func row(_ laid: LaidArgument) -> some View {
        // By the top: a value that can be selected has no baseline to line up by.
        HStack(alignment: .top, spacing: Space.blocks) {
            RecordTextView(ToolNames.argument(laid.argument.name), role: .pairName)
                .frame(minWidth: nameWidth, alignment: .leading)
                .padding(.top, field(laid.argument.name) == nil ? 0 : wordsInField)
            VStack(alignment: .leading, spacing: 0) {
                if laid.argument.value.source == .outside, field(laid.argument.name) == nil {
                    // A channel's name: a box around one word would be the largest thing here.
                    MarkedTextView(
                        inRow: laid.argument.value, role: .pairValue,
                        outsideLabel: ShellWords.fromOutside)
                } else {
                    value(laid, role: .pairValue)
                }
                if let note = laid.note { Phrase(note, .note) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func long(_ laid: LaidArgument) -> some View {
        let isProse = proseArguments.contains(laid.argument.name)
        return VStack(alignment: .leading, spacing: Space.inControl) {
            Hairline().padding(.bottom, Space.related)
            // An email's text needs no name over it.
            if laid.argument.name != "body" {
                RecordTextView(ToolNames.argument(laid.argument.name), role: .pairName)
            }
            value(laid, role: isProse ? .pairValue : .exact)
            if laid.argument.value.cut {
                TextLink(QuestionWords.showAll) {
                    Task { await card.showWhole(argument: laid.id, ofChange: place) }
                }
            }
        }
    }

    @ViewBuilder private func value(_ laid: LaidArgument, role: TextRole) -> some View {
        if let field = field(laid.argument.name) {
            AskedField(field: field, step: change.step, edits: card.edits)
                .disabled(!takesChanges)
        } else {
            MarkedTextView(laid.argument.value, role: role, outsideLabel: ShellWords.fromOutside)
        }
    }

    /// The field to write a value in, while the owner writes.
    private func field(_ name: String) -> EditField? {
        guard card.edits.isOpen, !card.edits.isLeftOut(change.step) else { return nil }
        return card.fields(of: change).first { $0.name == name }
    }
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
            let opens = !others.isEmpty && card.isOpen && card.answer != nil
            let line = AskedAccountLine(
                head: AskedAccountHead(picked ?? asked, stamps: stamps), isEmail: change.isEmail,
                opens: opens)
            if !opens {
                line
            } else {
                Button {
                    isOpen.toggle()
                } label: {
                    line.contentShape(Rectangle())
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

/// The account a question's action would be made in, as a row of the card. For an
/// email it is the address the email comes from.
private struct AskedAccountLine: View {
    let head: AskedAccountHead
    let isEmail: Bool
    /// Whether a press on it opens the other accounts.
    let opens: Bool

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            Phrase(isEmail ? QuestionWords.from : QuestionWords.account, .pairName)
                .frame(minWidth: nameWidth, alignment: .leading)
            HStack(spacing: Space.related) {
                AccountStampView(head.stamp, size: .chip)
                if isEmail, let person = head.person {
                    RecordTextView(person, role: .pairValue)
                } else {
                    RecordTextView(head.line, role: .pairValue)
                    if let person = head.person { RecordTextView(person, role: .pairName) }
                }
                if opens { IconView(.down, size: .size12).foregroundStyle(Palette.ink3) }
            }
        }
    }
}
