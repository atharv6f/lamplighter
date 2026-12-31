// "Sent and changed", behind the foot of Connections: what left this Mac, by
// the day, with who said yes to each and Undo where there is a way back. It
// reads more as the owner nears the list's end. One thing's own page shows
// what was sent, and how it went.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of what was sent and changed.
struct SentScreen: View {
    let context: ScreenContext
    @State private var undo: SentUndo

    init(context: ScreenContext) {
        self.context = context
        _undo = State(initialValue: SentUndo(loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        let params = SentListParams()
        let loader = context.source.loader
        PlacePage(
            SentWords.title,
            back: {
                BackLink(ConnectionsWords.title) { context.navigation.openTop(.connections) }
            }
        ) {
            switch loader.list(Calls.sentList, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                MemoryReadFailed { Task { await loader.tryAgain(Calls.sentList, params) } }
            case .loaded(let list):
                let state = sentState(list, now: context.now(), zone: context.zone)
                if state.days.isEmpty && state.more == .end {
                    Phrase(SentWords.nothing, .note)
                }
                ForEach(state.days) { day in
                    LabelledPart(day.name) {
                        LinedCard {
                            ForEach(day.rows) { SentRowView(row: $0, undo: undo, context: context) }
                        }
                    }
                }
                switch state.more {
                case .end, .loading:
                    EmptyView()
                case .ready:
                    Spacer(minLength: 0).frame(height: 1).onAppear {
                        Task { await loader.readMore(Calls.sentList, params) }
                    }
                case .failed:
                    MemoryReadFailed { Task { await loader.readMore(Calls.sentList, params) } }
                }
            }
        }
        .holdingList(Calls.sentList, params, in: loader)
    }
}

/// One thing that went out: a way to its page, and Undo. What came of an Undo
/// stands under it.
private struct SentRowView: View {
    let row: SentRow
    let undo: SentUndo
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            TileRow {
                SentTile(icon: row.icon)
            } title: {
                MemoryLineText(row.title, role: .itemTitle).lineLimit(2)
            } detail: {
                MemoryLineText(row.how, role: .itemDetail).lineLimit(2)
                if undo.putBack.contains(row.id) {
                    Phrase(SentWords.undone, .itemDetail)
                } else if let note = row.note {
                    Phrase(note, .itemDetail)
                }
            } trailing: {
                HStack(spacing: Space.blocks) {
                    SentUndoButton(row: row, undo: undo, context: context)
                    if context.opens(.sentOne(row.id)) {
                        Button {
                            context.navigation.open(.sentOne(row.id))
                        } label: {
                            IconView(.chev, size: .size16)
                                .foregroundStyle(Palette.ink3)
                                .frame(width: 34, height: 34)
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(.press(.link))
                        .accessibilityLabel(Text(MemoryLineText.drawn(row.title)))
                    }
                }
            }
            SentUndoAfter(effect: row.id, undo: undo, zone: context.zone)
                .padding(.horizontal, Space.inCard)
        }
    }
}

/// "Undo" beside a thing that can be put back.
private struct SentUndoButton: View {
    let row: SentRow
    let undo: SentUndo
    let context: ScreenContext

    var body: some View {
        let may = context.state.maySend(
            Calls.undoApply.row, offered: context.source.store.facts)
        if row.canUndo, may.drawn, !undo.putBack.contains(row.id) {
            Button(SentWords.undo.text) { Task { await undo.press(row.id, of: row.session) } }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!may.sends || !undo.takesPress)
                .accessibilityLabel(
                    Text(MemoryLineText.drawn([.words(SentWords.undo + ": ")] + row.title)))
        }
    }
}

/// What came of an Undo: the service's challenge, why nothing was put back,
/// or an answer that did not come.
struct SentUndoAfter: View {
    let effect: EffectId
    let undo: SentUndo
    let zone: DrawingZone

    var body: some View {
        if undo.pressed == effect {
            VStack(alignment: .leading, spacing: Space.related) {
                if let apply = undo.undo?.apply {
                    PageActAfter(
                        control: apply, zone: zone, confirm: { await undo.confirm() },
                        tryAgain: { await undo.tryAgain() }, pressAgain: nil)
                }
                switch undo.left {
                case .notRead: Phrase(SentWords.couldNotRead, .note)
                case .notNow(let reason):
                    Phrase(SentWords.changedSince, .note)
                    if let reason {
                        MarkedTextView(
                            reason, role: .note, outsideLabel: ShellWords.fromOutside)
                    }
                case nil: EmptyView()
                }
            }
            .padding(.bottom, undo.showsMore ? Space.inCard : 0)
        }
    }
}

/// The page of one thing that went out.
struct SentOneScreen: View {
    let effect: EffectId
    let context: ScreenContext
    @State private var undo: SentUndo
    @State private var showsFirst = false

    init(effect: EffectId, context: ScreenContext) {
        self.effect = effect
        self.context = context
        _undo = State(initialValue: SentUndo(loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        let params = SentGetParams(effect: effect)
        let loader = context.source.loader
        let read = loader.state(Calls.sentGet, params)
        Group {
            switch read {
            case .notAsked, .loading: page(title: [.words(SentWords.title)]) { EmptyView() }
            case .failed:
                page(title: [.words(SentWords.title)]) {
                    MemoryReadFailed { Task { await loader.tryAgain(Calls.sentGet, params) } }
                }
            case .loaded(let answer): one(answer.change)
            }
        }
        .holdingRead(Calls.sentGet, params, in: loader)
        .background {
            if context.memoryOffered.contains("connectors") {
                Color.clear.holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
            }
        }
    }

    private func page(
        title: [MemoryPiece], @ViewBuilder content: () -> some View
    ) -> some View {
        PlacePage(
            title: { MemoryLineText(title, role: .pageTitle) },
            back: {
                BackLink(SentWords.title) { context.navigation.openTop(.sentAndChanged) }
            },
            content: content)
    }

    private func one(_ change: SentChange) -> some View {
        let loader = context.source.loader
        let call = RunStepParams(session: change.session, step: change.step)
        let step = loader.state(Calls.runStep, call)
        let state = sentOneState(
            change, step: made(step),
            accounts: loader.state(Calls.connectorList, ConnectorListParams()),
            now: context.now(), zone: context.zone)
        return page(title: state.row.title) {
            VStack(alignment: .leading, spacing: Space.related) {
                HStack(spacing: Space.blocks) {
                    Phrase(state.when, .lead)
                    if let account = state.account {
                        HStack(spacing: Space.related) {
                            AccountStampView(account.stamp, size: .chip)
                            RecordTextView(account.line ?? account.name, role: .said)
                        }
                    }
                }
                if let note = state.row.note { Phrase(note, .note) }
            }
            if case .failed = step {
                MemoryReadFailed { Task { await loader.tryAgain(Calls.runStep, call) } }
            }
            if !state.arguments.isEmpty {
                VStack(alignment: .leading, spacing: Space.related) {
                    SentArguments(arguments: state.arguments)
                    if !state.askedFirst.isEmpty {
                        OpensMore(SentWords.askedFirst, isOpen: $showsFirst)
                        if showsFirst { SentArguments(arguments: state.askedFirst) }
                    }
                }
            }
            LabelledPart(SentWords.howItWent) {
                VStack(alignment: .leading, spacing: Space.related) {
                    ForEach(Array(state.story.enumerated()), id: \.offset) { _, moment in
                        HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                            Phrase(moment.time, .detailName).frame(width: 80, alignment: .leading)
                            Phrase(moment.words, .detailValue)
                        }
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.related) {
                FlowRow(spacing: Space.blocks) {
                    SentUndoButton(row: state.row, undo: undo, context: context)
                    opensItsOrigin(state)
                    if undo.putBack.contains(state.row.id) {
                        Phrase(SentWords.undone, .note)
                    } else if let why = state.noWayBack {
                        Phrase(why, .note)
                    }
                }
                SentUndoAfter(effect: state.row.id, undo: undo, zone: context.zone)
            }
        }
        .holdingRead(Calls.runStep, call, in: loader)
    }

    private func made(_ step: ReadState<RunStepReturns>) -> RunStepReturns? {
        guard case .loaded(let answer) = step else { return nil }
        return answer
    }

    /// The way to the job or the chat it was made in.
    @ViewBuilder private func opensItsOrigin(_ state: SentOneState) -> some View {
        if let job = state.job, context.opens(.job(job)) {
            Button(SentWords.openJob.text) { context.navigation.open(.job(job)) }
                .buttonStyle(.canvas(.line, height: .small))
        } else if context.opens(.chat(state.row.session)) {
            Button(SentWords.openChat.text) {
                context.navigation.open(.chat(state.row.session))
            }
            .buttonStyle(.canvas(.line, height: .small))
        }
    }
}

/// What was sent, an argument at a time.
private struct SentArguments: View {
    let arguments: [Argument]

    var body: some View {
        ExactBox {
            ForEach(Array(arguments.enumerated()), id: \.offset) { _, argument in
                RecordTextView(ToolNames.argument(argument.name), role: .exactName)
                MarkedTextView(argument.value, role: .exact, outsideLabel: ShellWords.fromOutside)
            }
        }
    }
}

/// The icon of a thing that went out.
private struct SentTile: View {
    let icon: SentIcon

    var body: some View {
        switch icon {
        case .mail: Tile(.mail, .mail)
        case .calendar: Tile(.calendar, .calendar)
        case .message: Tile(.messages, .messages)
        case .page: Tile(.page, .page)
        case .code: Tile(.code)
        case .other: Tile(.sendOut)
        }
    }
}
