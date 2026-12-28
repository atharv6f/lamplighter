// In the box of a message being changed: the tick that undoes what was
// changed since, with its list, what stays whatever the owner chooses, and
// why the message was not sent when the changes held it back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The changes made since a message.
struct ChangesSinceView: View {
    @Bindable var since: ChangesSince
    let isSending: Bool
    /// Whether the owner opened the list or put it away. Nil until they do.
    @State private var opened: Bool?

    /// The rows listed by name; the others are counted.
    private static let named = 8

    /// The changes. A picture's fixture may hold their list open.
    init(since: ChangesSince, isSending: Bool, context: ScreenContext) {
        self.since = since
        self.isSending = isSending
        _opened = State(
            initialValue: context.local["chat.changes_open"] == .bool(true) ? true : nil)
    }

    var body: some View {
        let changes = since.changes
        let staying = since.staying
        // Changes that can't be seen hold the message too, so the tick is
        // there to take off.
        let isUnseen = since.waitsForTheAnswer || since.couldNotBeRead
        if changes != nil || !staying.isEmpty || isUnseen || since.problem != nil {
            VStack(alignment: .leading, spacing: Space.related) {
                Rectangle().fill(Palette.line).frame(height: 1)
                    .padding(.bottom, Space.inControl)
                if changes != nil || isUnseen {
                    HStack(spacing: Space.related) {
                        tick
                        if let changes { listControl(changes) }
                    }
                }
                if let changes, isOpen(changes) { list(changes.rows) }
                if since.waitsForTheAnswer { Phrase(ChatWords.stopToUndo, .note) }
                if since.couldNotBeRead { Phrase(ChatWords.changesNotRead, .note) }
                ForEach(Array(staying.prefix(Self.named).enumerated()), id: \.offset) { _, one in
                    HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
                        Phrase(one.why, .note)
                        ChangedThingView(thing: one.thing)
                    }
                }
                more(than: staying.count)
                if let problem = since.problem {
                    HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                        IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                        Phrase(problem, .notice)
                    }
                }
            }
        }
    }

    /// The list starts open when an undo in it needs a look, since "Send" is
    /// the yes to it.
    private func isOpen(_ changes: ChangesToUndo) -> Bool {
        opened ?? changes.rows.contains(where: \.needsALook)
    }

    private var tick: some View {
        Button {
            since.isTicked.toggle()
        } label: {
            HStack(spacing: Space.related) {
                TickBox(isTicked: since.isTicked)
                Phrase(ChatWords.undoChangesSince, .itemTitle)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityAddTraits(since.isTicked ? .isSelected : [])
        .disabled(isSending)
    }

    private func listControl(_ changes: ChangesToUndo) -> some View {
        let isOpen = isOpen(changes)
        return Button {
            opened = !isOpen
        } label: {
            HStack(spacing: Space.inControl) {
                Phrase(changes.words, .note)
                IconView(isOpen ? .down : .chev, size: .size13)
                    .foregroundStyle(Palette.ink3)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityHint(
            Text(verbatim: (isOpen ? ChatWords.hideChanges : ChatWords.showChanges).text))
    }

    /// Those that need a look come first, and are never only counted.
    private func list(_ rows: [ChangeToUndo]) -> some View {
        let others = rows.filter { !$0.needsALook }
        let listed = rows.filter(\.needsALook) + others.prefix(Self.named)
        return VStack(alignment: .leading, spacing: Space.related) {
            ForEach(Array(listed.enumerated()), id: \.offset) { _, row in
                ChangeToUndoView(change: row)
            }
            more(than: others.count)
        }
        // Under the words of the tick, past its box.
        .padding(.leading, Space.cards)
    }

    @ViewBuilder private func more(than count: Int) -> some View {
        if count > Self.named { Phrase(ChatWords.andMore(count - Self.named), .note) }
    }
}

/// A change that will be undone, over what the owner agrees to by it.
private struct ChangeToUndoView: View {
    let change: ChangeToUndo

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            ChangedThingView(thing: change.thing)
            ForEach(change.notes, id: \.self) { Phrase($0, .chatQuiet) }
            if let call = change.call {
                MarkedTextView(call, role: .chatCode, outsideLabel: ShellWords.fromOutside)
            }
            if let note = change.callNote {
                MarkedTextView(note, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// One thing that was changed, on a line.
private struct ChangedThingView: View {
    let thing: ChangedThing

    var body: some View {
        switch thing {
        case .file(let path): RecordTextView(path, role: .chatCode).lineLimit(1)
        case .target(let text):
            MarkedTextView(
                inRow: text, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        case .act(let words, let asked):
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                Phrase(words, .chatDetailText)
                if let asked {
                    MarkedTextView(
                        inRow: asked, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}

extension View {
    /// Holds the reads of what was changed since a message while its box is
    /// on screen, and asks again once the chat's run began or ended, or
    /// changed something.
    func holdingChanges(since: ChangesSince?, of session: SessionId, in source: Source) -> some View
    {
        background {
            if let since {
                ChangesSinceReads(since: since, loader: source.loader)
                    .onChange(of: since.stepsHeld) {
                        since.follow()
                        Task { await since.readAgain() }
                    }
                    .onChange(of: source.store.sessions[session]?.state) {
                        Task { await since.readAgain() }
                    }
            }
        }
    }
}

/// The reads, on a view that draws nothing.
private struct ChangesSinceReads: View {
    let since: ChangesSince
    let loader: ReadLoader

    var body: some View {
        if since.steps.isEmpty {
            Color.clear
        } else if let facts = since.facts {
            plan.holdingWholeList(Calls.memoryList, facts, in: loader)
        } else {
            plan
        }
    }

    private var plan: some View {
        Color.clear.holdingRead(Calls.undoPlan, since.undo.plan, in: loader)
    }
}
