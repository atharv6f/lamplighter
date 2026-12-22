// The repositories page: each repository Lamplighter may code in and
// review, with "Remove", "Add a repository", and the push token's row,
// which points to its one home in Secrets.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The repositories page.
struct ReposScreen: View {
    let context: ScreenContext
    @State private var acts: ReposActs

    init(context: ScreenContext) {
        self.context = context
        _acts = State(initialValue: ReposActs(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let mayChange = context.memoryMaySend(Calls.repoSave) != .leftOut
        let secrets = pushTokenRead(context)
        PlacePage(ConnectionsWords.reposTitle) {
            BackLink(ConnectionsWords.title) { context.navigation.back() }
        } action: {
            if mayChange {
                Button {
                    context.navigation.open(.repoForm(name: nil))
                } label: {
                    Text(verbatim: ConnectionsWords.addRepo.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        } lead: {
            Phrase(ConnectionsWords.reposLead, .lead)
        } content: {
            switch reposState(loader.state(Calls.repoList, RepoListParams())) {
            case .loading:
                Phrase(MemoryWords.loading, .note)
            case .failed:
                MemoryReadFailed {
                    Task { await loader.tryAgain(Calls.repoList, RepoListParams()) }
                }
            case .rows(let rows) where rows.isEmpty:
                Phrase(ConnectionsWords.noRepos, .note)
            case .rows(let rows):
                SettingsGroup {
                    ForEach(rows) { row in
                        RepoRowView(row: row, mayChange: mayChange, acts: acts, context: context)
                    }
                }
            }
            SettingsGroup {
                SettingsLinkRow {
                    Phrase(ConnectionsWords.pushToken, .itemTitle)
                } detail: {
                    Phrase(pushTokenLine(secrets), .itemDetail)
                } action: {
                    context.navigation.open(.settings(.secrets))
                }
            }
        }
        .holdingRead(Calls.repoList, RepoListParams(), in: loader)
        .modifier(PushTokenRead(context: context))
        .onDisappear { acts.closed() }
    }
}

/// What the service says of the push token, when it lists its secrets:
/// nil when it offers no secret list, so the row says it is not known.
@MainActor func pushTokenRead(_ context: ScreenContext) -> ReadState<SecretListReturns>? {
    guard context.memoryOffered.contains("secrets") else { return nil }
    return context.source.loader.state(Calls.secretList, SecretListParams())
}

/// Holds the secret list while a page shows the push token's row, when the
/// service offers it.
struct PushTokenRead: ViewModifier {
    let context: ScreenContext

    func body(content: Content) -> some View {
        content.background {
            if context.memoryOffered.contains("secrets") {
                Color.clear.holdingRead(
                    Calls.secretList, SecretListParams(), in: context.source.loader)
            }
        }
    }
}

/// One repository's row: its name and line, "Remove", and what the removal
/// did. Pressing the row opens its form when the service takes changes.
private struct RepoRowView: View {
    let row: RepoRow
    let mayChange: Bool
    let acts: ReposActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            SettingsRow {
                RecordTextView(RecordText(row.name, look: .mono), role: .itemTitle)
            } detail: {
                MemoryLineText(row.line, role: .itemDetail)
            } control: {
                HStack(spacing: Space.blocks) {
                    MemoryActButton(
                        ConnectionsWords.remove, height: .small,
                        maySend: context.memoryMaySend(Calls.repoRemove),
                        state: acts.removals[row.name]?.state
                    ) { Task { await acts.remove(row.name) } }
                    if mayChange {
                        Button {
                            context.navigation.open(.repoForm(name: row.name))
                        } label: {
                            Text(verbatim: ConnectionsWords.change.text)
                        }
                        .buttonStyle(.canvas(.line, height: .small))
                    }
                }
            }
            MemoryAfter(control: acts.removals[row.name], zone: context.zone)
        }
    }
}
