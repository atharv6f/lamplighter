// The steps of a run's work in a chat: one short line for each step, or for
// several of one kind, with an icon for the kind of work. The lines of work
// that is over fold to one line, which opens them. A line of several steps
// opens to them, and a step opens beside the chat.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A row of steps.
struct WorkRowView: View {
    let work: WorkRow
    let session: SessionId
    let context: ScreenContext
    /// Whether the owner opened the folded lines.
    @State private var opened = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if work.folded > 0 {
                FoldLine(open: $opened) { Phrase(work.summary, .chatStepAside) }
            }
            ForEach(opened ? work.groups : Array(work.groups.dropFirst(work.folded))) { group in
                StepGroupView(group: group) { open($0) }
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

/// One line of the row: a step, or several that open under it.
private struct StepGroupView: View {
    let group: StepGroup
    let open: (ItemId) -> (() -> Void)?
    @State private var opened = false

    var body: some View {
        if group.steps.count == 1 {
            StepButton(line: group.line, kind: group.kind, action: open(group.id))
        } else {
            FoldLine(open: $opened) {
                StepIcon(kind: group.kind)
                StepLineView(line: group.line)
            }
            if opened {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(group.steps) { step in
                        StepButton(line: step.line, kind: nil, action: open(step.id))
                    }
                }
                .padding(.leading, Space.cards)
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
            .padding(.vertical, Space.inControl)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .accessibilityValue(Text(verbatim: open ? ChatWords.shown.text : ChatWords.closed.text))
    }
}

/// One step's line, which opens the step when it can be opened.
private struct StepButton: View {
    let line: StepLine
    /// The kind of work, for the icon; nil under a line that has it.
    let kind: StepKind?
    let action: (() -> Void)?

    var body: some View {
        if let action {
            Button(action: action) { content }.buttonStyle(.press(.row))
        } else {
            content
        }
    }

    private var content: some View {
        HStack(spacing: Space.related) {
            if let kind { StepIcon(kind: kind) }
            StepLineView(line: line)
        }
        .padding(.vertical, Space.inControl)
        .contentShape(Rectangle())
    }
}

/// The icon of a kind of work.
private struct StepIcon: View {
    let kind: StepKind

    var body: some View {
        IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
    }

    private var icon: Icon {
        switch kind {
        case .search: .search
        case .read: .readText
        case .edit: .edit
        case .run: .command
        case .web: .web
        case .memory: .memory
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
        HStack(alignment: .firstTextBaseline, spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(words, .chatStepNote)
                link
            }
        }
    }
}
