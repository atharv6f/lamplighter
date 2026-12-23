// The working copies page: each copy with the chat that holds it, "Carry
// on" with the first message typed in place, and the way to a copy's
// change, where it is discarded.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The working copies page.
struct CopiesScreen: View {
    let context: ScreenContext
    @State private var acts: CopiesActs

    init(context: ScreenContext) {
        self.context = context
        let acts = CopiesActs(acts: context.acts)
        // A picture of the page opens the field of the copy it names.
        if case .string(let carrying) = context.local["copies.carrying"],
            case .rows(let rows) = copiesState(
                context.source.loader.state(Calls.copyList, CopyListParams()),
                sessions: context.source.store.sessions, now: context.now(), zone: context.zone
            ).list,
            let row = rows.first(where: { $0.id.rawValue == carrying })
        {
            acts.open(row)
        }
        _acts = State(initialValue: acts)
    }

    var body: some View {
        let loader = context.source.loader
        let state = copiesState(
            loader.state(Calls.copyList, CopyListParams()),
            sessions: context.source.store.sessions, now: context.now(), zone: context.zone)
        PlacePage(ConnectionsWords.copiesTitle) {
            BackLink(ConnectionsWords.title) { context.navigation.back() }
        } lead: {
            Phrase(ConnectionsWords.copiesLead, .lead)
        } content: {
            if !state.holdersKnown {
                Phrase(ConnectionsWords.holdersNotKnown, .note)
            }
            switch state.list {
            case .loading:
                Phrase(MemoryWords.loading, .note)
            case .failed:
                MemoryReadFailed {
                    Task { await loader.tryAgain(Calls.copyList, CopyListParams()) }
                }
            case .rows(let rows) where rows.isEmpty:
                Phrase(ConnectionsWords.noCopies, .note)
            case .rows(let rows):
                SettingsGroup {
                    ForEach(rows) { row in
                        CopyRowView(row: row, acts: acts, context: context)
                    }
                }
            }
        }
        .holdingRead(Calls.copyList, CopyListParams(), in: loader)
        .holdingModels(in: loader)
        .onChange(of: acts.carryOn?.state) { _, state in
            // The new chat opens once its first message is saved.
            if state == .done, let session = acts.carryOn?.result?.session.id {
                context.navigation.open(.chat(session))
            }
        }
        .onDisappear { acts.carryOn?.leave() }
    }
}

/// One copy's row: the repository and its line, then "See the change" for
/// a copy a chat holds, or "Carry on" and "Discard" for one no chat holds,
/// and the field when "Carry on" was pressed.
private struct CopyRowView: View {
    let row: CopyRow
    let acts: CopiesActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            SettingsRow {
                RecordTextView(row.repo, role: .itemTitle)
            } detail: {
                MemoryLineText(row.line, role: .itemDetail)
            } control: {
                HStack(spacing: Space.blocks) {
                    if row.held {
                        TextLink(ConnectionsWords.seeTheChange) {
                            context.navigation.open(.copyChanges(row.id))
                        }
                    } else {
                        if row.carriesOn {
                            MemoryActButton(
                                ConnectionsWords.carryOn, height: .small,
                                maySend: context.memoryMaySend(Calls.codeCarryOn), state: nil
                            ) { acts.open(row) }
                        }
                        Button {
                            context.navigation.open(.copyChanges(row.id))
                        } label: {
                            Text(verbatim: ConnectionsWords.discard.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                    }
                }
            }
            if acts.carrying == row.id {
                CarryOnField(acts: acts, onlyPrivate: row.onlyPrivate, context: context)
            }
        }
    }
}

/// The first message of the chat that carries on in a copy, whether that
/// chat is private, and "Send" and "Cancel".
private struct CarryOnField: View {
    @Bindable var acts: CopiesActs
    let onlyPrivate: Bool
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            TextField(text: $acts.text, prompt: Text(verbatim: "")) {
                Text(verbatim: ConnectionsWords.firstMessage.text)
            }
            .fieldLook()
            .emptyWords(ConnectionsWords.firstMessage, isEmpty: acts.text.isEmpty)
            // The switch draws no label of its own, so the words sit beside it.
            if context.source.loader.drawsPrivate(isOn: acts.isPrivate) {
                HStack(spacing: Space.blocks) {
                    RowPrivateSwitch(
                        name: ConnectionsWords.privateChat, isOn: $acts.isPrivate, context: context
                    )
                    .disabled(onlyPrivate)
                    Phrase(ConnectionsWords.privateChat, .itemDetail)
                }
            }
            HStack(spacing: Space.blocks) {
                ActButton(
                    ConnectionsWords.send, kind: .ink,
                    state: (acts.carryOn?.state.isAtAnEnd ?? true) ? .ready : .sending
                ) { Task { await acts.send() } }
                .disabled(!acts.text.contains(where: { !$0.isWhitespace }))
                Button {
                    acts.cancel()
                } label: {
                    Text(verbatim: MemoryWords.cancel.text)
                }
                .buttonStyle(.canvas(.line))
            }
            MemoryAfter(control: acts.carryOn, zone: context.zone)
        }
    }
}
