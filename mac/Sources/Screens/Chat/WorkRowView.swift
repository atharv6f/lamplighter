// The steps of a run's work in a chat: one short line for each step, or for
// several of one kind, with an icon for the kind of work, and the app's dot
// beside the one at work. The lines of work that is over fold to how many were
// completed, which opens them. A line of
// several steps opens to them, and a step opens under its line. What the model
// thought or wrote before a step stands on a line above it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The sizes of a step's line, the same for every line of a run's work.
enum StepLayout {
    /// The room an icon stands in, so the words of every line start level.
    static let iconWidth: CGFloat = 16
    /// The least height of a line that can be pressed.
    static let lineHeight: CGFloat = 32
}

/// A row of steps.
struct WorkRowView: View {
    let work: WorkRow
    let session: SessionId
    let context: ScreenContext
    /// Whether the owner opened the folded lines or closed them. Nil until
    /// they do.
    @State private var opened: Bool?
    @Environment(\.chatPart) private var chat
    @Environment(\.foundWord) private var foundWord

    /// The row. A picture's fixture may hold it open.
    init(work: WorkRow, session: SessionId, context: ScreenContext) {
        self.work = work
        self.session = session
        self.context = context
        _opened = State(
            initialValue: context.local["chat.steps_open"] == .bool(true) ? true : nil)
    }

    var body: some View {
        // A search that found what the model wrote before a step shows it.
        let isOpen = Binding {
            opened ?? (foundWord != nil)
        } set: {
            opened = $0
        }
        let shown = isOpen.wrappedValue ? work.groups : Array(work.groups.dropFirst(work.folded))
        VStack(alignment: .leading, spacing: 0) {
            if work.folded > 0 {
                WorkSummaryView(summary: work.summary, open: isOpen)
            }
            ForEach(shown) { group in
                let place = StepPlace(session: session, run: work.run, context: context)
                if let said = group.said { SaidView(words: said) }
                if let thought = group.thought {
                    ThoughtView(thought: thought, place: place)
                }
                StepGroupView(group: group, place: place)
            }
            ForEach(work.notes.indices, id: \.self) { index in
                noteView(work.notes[index]).padding(.top, Space.related)
            }
        }
    }

    @ViewBuilder private func noteView(_ note: WorkNote) -> some View {
        switch note {
        case .flagged(let step):
            WorkNoteLine(icon: .warning, words: WorkWords.flagged) {
                let place = StepPlace(session: session, run: work.run, context: context)
                if place.opens(step) {
                    TextLink(WorkWords.seeIt) { place.openRecord(of: step) }
                }
            }
        case .readOnly:
            WorkNoteLine(icon: .lock, words: WorkWords.readOnly) {
                // An older run's line stays once the mode was changed.
                if let chat, context.acts != nil,
                    context.source.store.sessions[session]?.mode == .readOnly
                {
                    TextLink(WorkWords.changeMode) { chat.chat.askForModes() }
                }
            }
        case .leftOut(let left):
            // Nothing is linked where the service takes no link.
            LeftOutView(
                left: left,
                chat: context.acts == nil || !context.takesLinks ? nil : chat?.chat,
                opened: context.local["chat.left_out_open"] == .bool(true))
        }
    }
}

/// The folded steps, as how many were completed. A cross says that not all
/// were.
private struct WorkSummaryView: View {
    let summary: WorkSummary
    @Binding var open: Bool

    var body: some View {
        IconLine {
            IconView(summary.all ? .check : .failed).foregroundStyle(Palette.ink3)
        } content: {
            FoldLine(open: $open) { Phrase(summary.completed, .chatStep) }
        }
    }
}

/// Where a row's steps are saved, for the reads and the panel that open one.
struct StepPlace {
    let session: SessionId
    let run: RunId
    let context: ScreenContext

    /// Whether the service this app talks to can give a step in full.
    @MainActor func opens(_ step: ItemId) -> Bool {
        context.opens(.runStep(session, run, step))
    }

    /// Opens the step's record beside the chat, exactly as it was saved.
    @MainActor func openRecord(of step: ItemId) {
        context.navigation.openChatPanel(.runStep(session, run, step))
    }
}

/// One line of the row: its icon, and what stands beside it.
private struct IconLine<Mark: View, Content: View>: View {
    @ViewBuilder let mark: Mark
    @ViewBuilder let content: Content

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            mark.frame(width: StepLayout.iconWidth, height: StepLayout.lineHeight)
            VStack(alignment: .leading, spacing: 0) { content }
        }
    }
}

/// A step, or several that open under one line.
private struct StepGroupView: View {
    let group: StepGroup
    let place: StepPlace
    @State private var opened = false

    var body: some View {
        IconLine {
            if group.line.atWork {
                Dot(.work)
            } else {
                IconView(group.kind.icon).foregroundStyle(Palette.ink3)
            }
        } content: {
            if group.steps.count == 1 {
                StepView(line: group.line, step: group.id, place: place)
            } else {
                FoldLine(open: $opened) { StepLineView(line: group.line) }
                if opened {
                    ForEach(group.steps) { step in
                        StepView(line: step.line, step: step.id, place: place)
                    }
                }
            }
        }
    }
}

/// What the model wrote before a step, in its own words and all of it.
private struct SaidView: View {
    let words: MarkedText

    var body: some View {
        IconLine {
            IconView(.talk).foregroundStyle(Palette.ink3)
        } content: {
            WrittenText(words, roles: .chatStepSaid, outsideLabel: ShellWords.fromOutside)
                .padding(.vertical, Space.inControl)
        }
    }
}

/// How long the model thought before a step, which opens to what it wrote.
private struct ThoughtView: View {
    let thought: Thought
    let place: StepPlace
    @State private var opened = false

    var body: some View {
        IconLine {
            IconView(.thought).foregroundStyle(Palette.ink3)
        } content: {
            if place.opens(thought.step) {
                FoldLine(open: $opened) { Phrase(thought.words, .chatStep) }
                if opened { OpenedThoughtView(step: thought.step, place: place) }
            } else {
                Phrase(thought.words, .chatStep).frame(minHeight: StepLayout.lineHeight)
            }
        }
    }
}

/// A line that opens and closes what is under it, its chevron turned while
/// it is open.
private struct FoldLine<Label: View>: View {
    @Binding var open: Bool
    @ViewBuilder let label: Label

    var body: some View {
        Button {
            open.toggle()
        } label: {
            HStack(spacing: Space.related) {
                label
                IconView(.chev, size: .size12).foregroundStyle(Palette.ink3)
                    .rotationEffect(.degrees(open ? 90 : 0))
            }
            .frame(minHeight: StepLayout.lineHeight)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityValue(Text(verbatim: open ? ChatWords.shown.text : ChatWords.closed.text))
    }
}

/// One step's line, which opens the step under it when the step can be read.
private struct StepView: View {
    let line: StepLine
    let step: ItemId
    let place: StepPlace
    @State private var opened = false

    var body: some View {
        if place.opens(step) {
            FoldLine(open: $opened) { StepLineView(line: line) }
            if opened { OpenedStepView(step: step, place: place) }
        } else {
            StepLineView(line: line).frame(minHeight: StepLayout.lineHeight)
        }
    }
}

extension StepKind {
    /// The icon of the kind of work.
    var icon: Icon {
        switch self {
        case .search: .search
        case .read: .readText
        case .image: .zoom
        case .edit: .edit
        case .run: .command
        case .web: .web
        case .memory: .memory
        case .skill: .book
        case .mail: .mail
        case .calendar: .calendar
        case .account: .link
        case .question: .talk
        case .other: .tool
        }
    }
}

/// The words of a step's line: what was done, to what, and how it went. A
/// long target is cut before the words around it are.
struct StepLineView: View {
    let line: StepLine

    var body: some View {
        let role = line.atWork ? TextRole.chatStepNow : .chatStep
        HStack(spacing: Space.inControl) {
            switch line.lead {
            case .words(let words): Phrase(words, role).layoutPriority(1)
            case .tool(let tool): RecordTextView(tool, role: role).layoutPriority(1)
            }
            if let target = line.target {
                MarkedTextView(
                    inRow: target, role: .chatStepAside, outsideLabel: ShellWords.fromOutside)
            }
            if let aside = line.aside {
                Phrase("· " + aside, .chatStepAside).layoutPriority(1)
            }
        }
        .lineLimit(1)
    }
}

/// What the owner should know of the steps without opening them.
struct WorkNoteLine<Link: View>: View {
    let icon: Icon
    /// Amber asks the owner to look. A line that only tells them is quiet.
    var tint = Palette.amberInk
    let words: AppWords
    @ViewBuilder let link: Link

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            IconView(icon).foregroundStyle(tint)
                .frame(width: StepLayout.iconWidth)
            FlowRow(spacing: Space.inCard, lineSpacing: Space.inControl) {
                Phrase(words, .chatStepNote)
                link
            }
        }
    }
}
