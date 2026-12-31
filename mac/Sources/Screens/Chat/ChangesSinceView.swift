// In the box of a message being changed: the tick that undoes what was
// changed since, with its list, what stays whatever the owner chooses, and
// why the message was not sent when the changes held it back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The tick that undoes what was changed since a message, and the arrow that
/// lists it.
struct ChangesSinceTick: View {
    @Bindable var since: ChangesSince
    let isSending: Bool
    @Binding var opened: Bool?

    var body: some View {
        // Changes that can't be seen hold the message too, so the tick is
        // there to take off.
        if since.changes != nil || since.waitsForTheAnswer || since.couldNotBeRead {
            HStack(spacing: Space.inControl) {
                tick
                if let changes = since.changes { listControl(changes) }
            }
        }
    }

    private var tick: some View {
        Button {
            since.isTicked.toggle()
        } label: {
            HStack(spacing: Space.related) {
                TickBox(isTicked: since.isTicked)
                Phrase(ChatWords.undoChangesSince(since.changes?.rows.count), .chatDetailText)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityAddTraits(since.isTicked ? .isSelected : [])
        .disabled(isSending)
    }

    private func listControl(_ changes: ChangesToUndo) -> some View {
        let isOpen = changes.isListed(opened)
        return IconButton(
            isOpen ? .down : .chev, isOpen ? ChatWords.hideChanges : ChatWords.showChanges,
            size: .small
        ) {
            opened = !isOpen
        }
    }
}

extension ChangesToUndo {
    /// Whether they are listed. The list starts open when an undo in it needs a
    /// look, since "Send" is the yes to it.
    fileprivate func isListed(_ opened: Bool?) -> Bool {
        opened ?? rows.contains(where: \.needsALook)
    }
}

/// What was changed since a message, once it is listed, what stays whatever the
/// owner chooses, and why the message was not sent when the changes held it
/// back.
struct ChangesSinceList: View {
    let since: ChangesSince
    /// Whether the owner opened the list or put it away. Nil until they do.
    let isOpen: Bool?

    /// The rows listed by name; the others are counted.
    private static let named = 8

    var body: some View {
        let changes = since.changes.flatMap { $0.isListed(isOpen) ? $0 : nil }
        let staying = since.staying
        if changes != nil || !staying.isEmpty || since.waitsForTheAnswer || since.couldNotBeRead
            || since.problem != nil
        {
            VStack(alignment: .leading, spacing: Space.related) {
                if let changes {
                    Phrase(changes.words, .note)
                    list(changes.rows)
                }
                if since.waitsForTheAnswer { Phrase(ChatWords.stopToUndo, .note) }
                if since.couldNotBeRead { Phrase(ChatWords.changesNotRead, .note) }
                ForEach(Array(staying.prefix(Self.named).enumerated()), id: \.offset) { _, one in
                    // On one line where there is room, as in a message's box, and
                    // over each other in a narrow menu.
                    ViewThatFits(in: .horizontal) {
                        HStack(alignment: .firstTextBaseline, spacing: Space.inControl) {
                            Phrase(one.why, .note)
                            ChangedThingView(thing: one.thing)
                        }
                        VStack(alignment: .leading, spacing: Space.inControl) {
                            Phrase(one.why, .note)
                            ChangedThingView(thing: one.thing)
                        }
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
        case .act(let words, let asked?):
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                    act(words, asked)
                }
                VStack(alignment: .leading, spacing: Space.inControl) { act(words, asked) }
            }
        case .act(let words, nil): Phrase(words, .chatDetailText)
        }
    }

    @ViewBuilder private func act(_ words: AppWords, _ asked: MarkedText) -> some View {
        Phrase(words, .chatDetailText)
        MarkedTextView(inRow: asked, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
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
