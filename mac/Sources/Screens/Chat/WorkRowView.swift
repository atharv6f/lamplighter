// The steps of a run's work in a chat: one short line for each step, or for
// several of one kind, with an icon for the kind of work. The lines of work
// that is over fold to one line, which opens them. A line of several steps
// opens to them, and a step opens beside the chat.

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
    /// Whether the owner opened the folded lines.
    @State private var opened = false

    var body: some View {
        let shown = opened ? work.groups : Array(work.groups.dropFirst(work.folded))
        VStack(alignment: .leading, spacing: 0) {
            if work.folded > 0 {
                FoldLine(open: $opened) { Phrase(work.summary, .chatStepAside) }
            }
            ForEach(shown) { group in
                StepGroupView(group: group, last: group.id == shown.last?.id) { open($0) }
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
                if let open = open(step) { TextLink(WorkWords.seeIt, action: open) }
            }
        case .readOnly:
            WorkNoteLine(icon: .lock, words: WorkWords.readOnly) {}
        }
    }

    /// Opens a step beside the chat, or nil where its page cannot be opened.
    private func open(_ step: ItemId) -> (() -> Void)? {
        let route = Route.runStep(session, work.run, step)
        guard context.opens(route) else { return nil }
        return { context.navigation.openChatPanel(route) }
    }
}

/// One line of the row: a step, or several that open under it. A thin line
/// joins its icon to the next one's, so the steps read as one piece of work.
private struct StepGroupView: View {
    let group: StepGroup
    /// Whether it is the row's last line, which joins to nothing.
    let last: Bool
    let open: (ItemId) -> (() -> Void)?
    @State private var opened = false

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            VStack(spacing: Space.inControl) {
                StepIcon(kind: group.kind, atWork: group.line.atWork)
                if !last {
                    Rectangle().fill(Palette.line2)
                        .frame(width: 1)
                        .frame(maxHeight: .infinity)
                }
            }
            .frame(width: StepLayout.iconWidth)
            .padding(.top, Space.related)
            .padding(.bottom, -Space.inControl)
            VStack(alignment: .leading, spacing: 0) {
                if group.steps.count == 1 {
                    StepButton(line: group.line, action: open(group.id))
                } else {
                    FoldLine(open: $opened) { StepLineView(line: group.line) }
                    if opened {
                        ForEach(group.steps) { step in
                            StepButton(line: step.line, action: open(step.id))
                        }
                    }
                }
            }
        }
        // The thin line is then as long as the words beside it are high.
        .fixedSize(horizontal: false, vertical: true)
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

/// One step's line, which opens the step when it can be opened.
private struct StepButton: View {
    let line: StepLine
    let action: (() -> Void)?

    var body: some View {
        if let action {
            Button(action: action) { content }.buttonStyle(.press(.row))
        } else {
            content
        }
    }

    private var content: some View {
        StepLineView(line: line)
            .frame(minHeight: StepLayout.lineHeight)
            .contentShape(Rectangle())
    }
}

/// The icon of a kind of work, darker while the work goes on.
private struct StepIcon: View {
    let kind: StepKind
    let atWork: Bool

    var body: some View {
        IconView(icon).foregroundStyle(atWork ? Palette.ink : Palette.ink3)
    }

    private var icon: Icon {
        switch kind {
        case .search: .search
        case .read: .readText
        case .edit: .edit
        case .run: .command
        case .web: .web
        case .memory: .memory
        case .skill: .book
        case .mail: .mail
        case .calendar: .calendar
        case .account: .link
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
private struct WorkNoteLine<Link: View>: View {
    let icon: Icon
    let words: AppWords
    @ViewBuilder let link: Link

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            IconView(icon).foregroundStyle(Palette.amberInk)
                .frame(width: StepLayout.iconWidth)
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(words, .chatStepNote)
                link
            }
        }
    }
}
