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
    @State private var isOpen: Bool

    /// The rows listed by name; the others are counted.
    private static let named = 8

    /// The changes, with their list put away, but for a picture's fixture
    /// that holds it open.
    init(since: ChangesSince, isSending: Bool, context: ScreenContext) {
        self.since = since
        self.isSending = isSending
        _isOpen = State(initialValue: context.local["chat.changes_open"] == .bool(true))
    }

    var body: some View {
        let changes = since.changes
        let staying = since.staying
        if changes != nil || !staying.isEmpty || since.waitsForTheAnswer || since.problem != nil {
            VStack(alignment: .leading, spacing: Space.related) {
                Rectangle().fill(Palette.line).frame(height: 1)
                    .padding(.bottom, Space.inControl)
                if let changes {
                    tick(changes)
                    if isOpen { list(changes.rows) }
                }
                if since.waitsForTheAnswer { Phrase(ChatWords.stopToUndo, .note) }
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

    private func tick(_ changes: ChangesToUndo) -> some View {
        HStack(spacing: Space.related) {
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
            Button {
                isOpen.toggle()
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
    }

    private func list(_ rows: [ChangedThing]) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(Array(rows.prefix(Self.named).enumerated()), id: \.offset) { _, row in
                ChangedThingView(thing: row)
            }
            more(than: rows.count)
        }
        // Under the words of the tick, past its box.
        .padding(.leading, Space.cards)
    }

    @ViewBuilder private func more(than count: Int) -> some View {
        if count > Self.named { Phrase(ChatWords.andMore(count - Self.named), .note) }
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
    /// on screen, and asks again once the chat's run began or ended.
    func holdingChanges(since: ChangesSince?, of session: SessionId, in source: Source) -> some View
    {
        background {
            if let since {
                ChangesSinceReads(since: since, loader: source.loader)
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
        if let facts = since.facts {
            plan.holdingWholeList(Calls.memoryList, facts, in: loader)
        } else {
            plan
        }
    }

    private var plan: some View {
        Color.clear.holdingRead(Calls.undoPlan, since.undo.plan, in: loader)
    }
}
