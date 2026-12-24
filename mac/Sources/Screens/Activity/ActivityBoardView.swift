// The board's five columns side by side, each a soft column of cards with its
// count at its head and a link at its foot to the page behind it. A card is
// a press that opens what it is about; it is never dragged, since its column
// is what the record says.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The five columns, or Needs you alone while the service offers no jobs,
/// or the board's loading and failed states.
struct ActivityBoardView: View {
    let state: ActivityBoardState
    /// The drawer open over the board, whose card is drawn picked.
    let opened: ActivityOpened?
    let context: ScreenContext
    let open: @MainActor (ActivityBoardCard) -> Void
    let tryAgain: @MainActor () -> Void

    var body: some View {
        switch state {
        case .loading:
            Phrase(ActivityWords.readingBoard, .note)
        case .failed:
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(ReadWords.couldNotRead, .note)
                TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
            }
        case .columns(let columns):
            // The columns share the page's width; when the window is too
            // narrow for five readable columns, the board scrolls sideways.
            ViewThatFits(in: .horizontal) {
                row(columns)
                ScrollView(.horizontal) { row(columns) }
            }
        }
    }

    private func row(_ columns: [ActivityColumn]) -> some View {
        ActivityColumnsLayout {
            ForEach(columns, id: \.kind) { column in
                ActivityColumnView(column: column, opened: opened, context: context, open: open)
            }
        }
    }
}

/// The board's columns side by side, each a fifth of the width with the gaps
/// left out, so a board with fewer columns keeps them as wide, and never
/// narrower than a column may be. Asked its own width, it gives the least
/// that holds five columns, which is how the board knows to scroll.
private struct ActivityColumnsLayout: Layout {
    /// The space between columns.
    private let gap: CGFloat = 12
    /// The narrowest a column may be before its words break mid-word, as
    /// "release-watch" did at the window's least width.
    private let least: CGFloat = 190
    private let count = CGFloat(ActivityColumnKind.allCases.count)

    private var leastRow: CGFloat { least * count + gap * (count - 1) }

    private func column(in width: CGFloat?) -> CGFloat {
        guard let width, width.isFinite else { return least }
        return max(least, (width - gap * (count - 1)) / count)
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = column(in: proposal.width)
        let height =
            subviews.map {
                $0.sizeThatFits(ProposedViewSize(width: width, height: nil)).height
            }.max() ?? 0
        guard let offered = proposal.width, offered.isFinite else {
            return CGSize(width: leastRow, height: height)
        }
        return CGSize(width: max(offered, leastRow), height: height)
    }

    func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        let width = column(in: bounds.width)
        for (index, subview) in subviews.enumerated() {
            subview.place(
                at: CGPoint(x: bounds.minX + CGFloat(index) * (width + gap), y: bounds.minY),
                anchor: .topLeading, proposal: ProposedViewSize(width: width, height: nil))
        }
    }
}

/// One column: its head, its cards, the link at its foot.
private struct ActivityColumnView: View {
    let column: ActivityColumn
    let opened: ActivityOpened?
    let context: ScreenContext
    let open: @MainActor (ActivityBoardCard) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            head
            ForEach(column.cards) { card in
                ActivityCardView(
                    card: card, picked: activityIsOpen(card, opened), context: context,
                    open: opens(card) ? { open(card) } : nil)
            }
            if let foot = foot, context.opens(foot.route) {
                Button {
                    context.navigation.open(foot.route)
                } label: {
                    Text(verbatim: foot.words.text)
                        .textStyle(.small)
                        .foregroundStyle(Palette.ink3)
                }
                .buttonStyle(.press(.link))
                .accessibilityAddTraits(.isLink)
                .padding(.top, Space.inControl)
                .padding(.horizontal, Space.related)
            }
        }
        .padding(.top, Space.blocks)
        .padding(.horizontal, Space.related)
        .padding(.bottom, Space.blocks)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: name.text))
    }

    private var name: AppWords {
        ActivityWords.column[column.kind] ?? ""
    }

    /// The name and the count, with the amber dot on the column that waits
    /// for the owner.
    private var head: some View {
        HStack(spacing: Space.related) {
            if column.kind == .needsYou {
                Dot(.needs, size: .size8).accessibilityHidden(true)
            }
            Text(verbatim: name.text)
                .textStyle(.body.semibold)
                .foregroundStyle(Palette.ink)
                .accessibilityAddTraits(.isHeader)
            Text(verbatim: countWords(column.cards.count).text)
                .textStyle(.body)
                .foregroundStyle(Palette.ink3)
        }
        .padding(.top, Space.inControl)
        .padding(.horizontal, Space.related)
        .padding(.bottom, Space.inControl)
    }

    /// The page behind the column, opened from its foot.
    private var foot: (words: AppWords, route: Route)? {
        switch column.kind {
        case .upNext: (ActivityWords.upNextFoot, .jobsDay)
        case .running: nil
        case .needsYou: (ActivityWords.needsYouFoot, .questionHistory)
        case .done: (ActivityWords.doneFoot, .audit)
        case .didNotRun: (ActivityWords.didNotRunFoot, .activityMissed)
        }
    }

    /// Whether a card is a press: it opens a drawer or a page this service
    /// and this build can show.
    private func opens(_ card: ActivityBoardCard) -> Bool {
        switch card.opens {
        case .route(let route): context.opens(route)
        case .dueTime, .unchecked, .running, .question: true
        case .nothing: false
        }
    }
}

/// One card: its title, its line with its dot, a flag with why, and its foot.
private struct ActivityCardView: View {
    let card: ActivityBoardCard
    /// Whether its drawer is open: it is drawn with a ring and raised.
    let picked: Bool
    let context: ScreenContext
    /// What pressing it does; nil when it opens nothing.
    let open: (() -> Void)?

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        let face = VStack(alignment: .leading, spacing: Space.related) {
            ActivityNameView(name: card.title, role: .boardCardTitle)
            line
            if let flag = card.flag {
                Text(verbatim: flag.words.text)
                    .textStyle(.small.semibold)
                    .foregroundStyle(Palette.amberInk)
                    .padding(.vertical, Space.inControl)
                    .padding(.horizontal, Space.related)
                    .background(Capsule().fill(Palette.amberBg))
                ActivityLineView(line: .said(flag.why), role: .boardCardFlagWhy)
            }
            if let stops = card.stops, let acts = context.acts {
                ActivityStopFoot(foot: card.foot, stops: stops, acts: acts)
                    .padding(.top, Space.inControl)
            } else {
                ActivityFootView(foot: card.foot)
                    .padding(.top, Space.inControl)
            }
        }
        .padding(.top, Space.blocks)
        .padding(.horizontal, Space.inCard)
        .padding(.bottom, Space.blocks)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background { ActivityCardGround(shape: shape, picked: picked) }
        .overlay(shape.strokeBorder(picked ? Palette.ink3 : Palette.line))
        .contentShape(shape)

        if let open {
            Button(action: open) { face }
                .buttonStyle(.press(.card(radius: Radius.card)))
                .accessibilityAddTraits(picked ? .isSelected : [])
        } else {
            face
        }
    }

    /// The line, after its dot when it has one. The dot sits on the line's
    /// first row.
    private var line: some View {
        HStack(alignment: .top, spacing: Space.related) {
            if let mark = card.mark {
                Dot(activityDot(mark), size: .size7)
                    .padding(.top, Space.related)
                    .accessibilityHidden(true)
            }
            ActivityLineView(line: card.line, role: .boardCardLine)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// A card's white, raised by the picked card's shadow when its drawer is
/// open.
private struct ActivityCardGround: View {
    let shape: RoundedRectangle
    let picked: Bool

    var body: some View {
        if picked {
            shape.fill(Palette.bg).dropShadow(.picked)
        } else {
            shape.fill(Palette.bg)
        }
    }
}

/// A card's foot: what it is, then when, in the quiet small type.
private struct ActivityFootView: View {
    let foot: ActivityFoot

    /// ", 14:02" after what the card is, or nothing.
    private var when: String { foot.when.text.isEmpty ? "" : ", " + foot.when.text }

    var body: some View {
        Group {
            switch foot.kind {
            case .words(let words):
                // One text, so a foot too long for its line wraps as a
                // sentence does rather than in two columns.
                Text(verbatim: words.text + when)
            case .notKnown(let text):
                HStack(spacing: 0) {
                    RecordTextView(text, role: .boardCardFoot)
                    Text(verbatim: when)
                }
            }
        }
        .role(.boardCardFoot)
    }
}

/// A running card's foot with the round control that stops its run at its
/// right, and under them what came of a press that did not stop it. It stops
/// the run the owner saw working; a run that ended meanwhile is not stopped
/// in its place.
private struct ActivityStopFoot: View {
    let foot: ActivityFoot
    let stops: ActivityStop
    @State private var control: ActControl<SessionStopParams, SessionStopReturns>

    init(foot: ActivityFoot, stops: ActivityStop, acts: ActRunner) {
        self.foot = foot
        self.stops = stops
        // Made here, as the home page makes its composer's: a control made
        // when the card appears would miss the first frame.
        _control = State(initialValue: acts.control(for: Calls.sessionStop))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.related) {
                ActivityFootView(foot: foot)
                    .frame(maxWidth: .infinity, alignment: .leading)
                stopButton
            }
            if let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) {
                    offer in
                    switch offer {
                    case .pressAgain: stop()
                    case .tryAgain: Task { await control.tryAgain() }
                    case .seeWhatWasSaved: control.seeWhatWasSaved()
                    case .openWorkingChat: break
                    }
                }
            }
        }
        // Nothing is sent again from a board the owner left.
        .onDisappear { control.leave() }
    }

    private var stopButton: some View {
        Button(action: stop) {
            RoundedRectangle(cornerRadius: Radius.mark)
                .fill(Palette.ink)
                .frame(width: 8, height: 8)
                .frame(width: 26, height: 26)
                .background(Circle().fill(Palette.bg))
                .overlay(Circle().strokeBorder(Palette.line))
                .contentShape(Circle())
        }
        .buttonStyle(.press(.mark(radius: 14)))
        .disabled(!control.state.isAtAnEnd)
        .accessibilityLabel(Text(verbatim: ActivityWords.stop.text))
        .help(Text(verbatim: ActivityWords.stop.text))
    }

    private func stop() {
        Task {
            await control.press(SessionStopParams(session: stops.session, run: stops.run))
        }
    }
}

/// What a card or a row is about, in a role.
struct ActivityNameView: View {
    let name: ActivityName
    let role: TextRole

    var body: some View {
        switch name {
        case .record(let text): RecordTextView(text, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .words(let words): Phrase(words, role)
        }
    }
}

/// A line the app says, with any value it does not know in mono, a line the
/// service wrote, or a question as its card asks it.
struct ActivityLineView: View {
    let line: ActivityLine
    let role: TextRole

    var body: some View {
        switch line {
        case .marked(let text):
            MarkedTextView(inRow: text, role: role, outsideLabel: ShellWords.fromOutside)
        case .question(let heading):
            QuestionHeadingView(heading: heading, role: role, inRow: true)
        case .said(let pieces):
            if pieces.count == 1, case .words(let words) = pieces[0] {
                Phrase(words, role)
            } else {
                // A value in mono cannot sit inside one text in a role, so
                // the line is laid word by word and wraps between words.
                FlowRow(spacing: Space.inControl, lineSpacing: 0) {
                    ForEach(Array(activityLineParts(pieces).enumerated()), id: \.offset) {
                        _, part in
                        switch part {
                        case .word(let word): Text(verbatim: word).role(role)
                        case .value(let text): RecordTextView(text, role: role)
                        case .valueThen(let text, let word):
                            HStack(spacing: 0) {
                                RecordTextView(text, role: role)
                                Text(verbatim: word).role(role)
                            }
                        }
                    }
                }
            }
        }
    }
}

/// One part of a line laid word by word.
private enum ActivityLinePart {
    case word(String)
    case value(RecordText)
    /// A value with the word that follows it with no space, such as a comma.
    case valueThen(RecordText, String)
}

/// The pieces of a line, its app words split into single words. Words that
/// follow a value with no space between, such as ", which", keep their
/// first word on the value, so no gap opens before the comma.
private func activityLineParts(_ pieces: [ActivityPiece]) -> [ActivityLinePart] {
    var parts: [ActivityLinePart] = []
    for piece in pieces {
        switch piece {
        case .value(let text):
            parts.append(.value(text))
        case .words(let words):
            var split = words.text.split(separator: " ").map { String($0) }
            if case .value(let text) = parts.last, !words.text.hasPrefix(" "), !split.isEmpty {
                parts[parts.count - 1] = .valueThen(text, split.removeFirst())
            }
            parts += split.map { .word($0) }
        }
    }
    return parts
}

/// The dot that says the same as a mark's words.
func activityDot(_ mark: ActivityMark) -> DotKind {
    switch mark {
    case .pass: .pass
    case .light: .light
    case .fail: .fail
    case .unknown: .unknown
    case .needs: .needs
    case .work: .work
    case .idle: .idle
    }
}
