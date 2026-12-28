// The page of what the owner deleted: a row for each thing that can still come
// back, with "Bring back" on it, and "Empty" beside the title. Emptying asks
// first, in the window's own question, since nothing brings it back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of deleted things.
struct DeletedPage: View {
    let context: ScreenContext
    @State private var presses: DeletedPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsDeleted) { _, _, context in
        AnyView(DeletedPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: DeletedPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let list = loader.state(Calls.deletedList, DeletedListParams())
        let state = deletedState(
            DeletedInputs(
                state: context.state, list: list, facts: context.source.store.facts,
                now: context.now(), zone: context.zone),
            presses: presses)
        PlacePage(
            title: { PageTitle(DeletedWords.title) }, width: .settings,
            back: { SettingsBack(page: .deleted, navigation: context.navigation) },
            action: { empty(list, may: state.empty) },
            lead: { Phrase(DeletedWords.lead, .lead) }
        ) {
            switch state.rows {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.deletedList, DeletedListParams()) }
                }
            case .listed([]): Phrase(DeletedWords.nothing, .note)
            case .listed(let rows):
                SettingsGroup {
                    ForEach(rows) { row in
                        DeletedRowView(row: row, presses: presses, context: context)
                    }
                }
            }
        }
        .holdingRead(Calls.deletedList, DeletedListParams(), in: loader)
        .onDisappear { presses.leave() }
    }

    @ViewBuilder private func empty(
        _ list: ReadState<DeletedListReturns>, may: MaySend
    ) -> some View {
        if may.drawn, case .loaded(let shown) = list {
            Button(DeletedWords.empty.text) { context.askToEmpty(deleted: shown) }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!may.sends)
        }
    }
}

/// One deleted thing: its icon and name, what it is and when it went, and
/// "Bring back", with what the service said to that under it.
private struct DeletedRowView: View {
    let row: DeletedRow
    let presses: DeletedPresses
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            SettingsRow(
                title: { name },
                detail: { Phrase(row.line, .note) },
                control: { control })
            if let act = presses.control(of: row.id) {
                PageActAfter(control: act, zone: context.zone, pressAgain: nil)
            }
        }
    }

    private var name: some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            if let name = row.name {
                RecordTextView(name, role: .settingName).lineLimit(2)
            } else {
                Phrase(ShellWords.unnamedChat, .settingName)
            }
        }
    }

    private var icon: Icon {
        switch row.thing.thingKind {
        case .artifact: .page
        case .chat: .talk
        case .comment: .edit
        case .fact: .memory
        case .folder: .folder
        case .job: .clock
        case .skill: .book
        default: .other
        }
    }

    @ViewBuilder private var control: some View {
        if row.isBack {
            Phrase(DeletedWords.isBack, .note)
        } else if row.bringBack.drawn {
            ActButton(
                DeletedWords.bringBack, kind: .line, height: .small, state: row.act.button
            ) { Task { await presses.bringBack(row.thing) } }
            .disabled(!row.bringBack.sends || !row.act.isAtAnEnd)
        }
    }
}
