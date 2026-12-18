// The web sites page: each site the browser may read, with "Sign out" for
// one that keeps a sign-in and "Sign in" for one that does not. "Add a web
// site" is drawn off: the contract has no call that adds one, and a host a
// sign-in names comes from `site.list` only.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The web sites page.
struct SitesScreen: View {
    let context: ScreenContext
    @State private var acts: SitesActs

    init(context: ScreenContext) {
        self.context = context
        _acts = State(
            initialValue: SitesActs(
                acts: context.acts, steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        let loader = context.source.loader
        let read = loader.state(Calls.siteList, SiteListParams())
        PlacePage(ConnectionsWords.sitesTitle) {
            BackLink(ConnectionsWords.title) { context.navigation.back() }
        } action: {
            // Drawn off, with why beside it: no call adds a site.
            HStack(spacing: Space.blocks) {
                Phrase(ConnectionsWords.notFromTheAppYet, .note)
                Button {
                } label: {
                    Text(verbatim: ConnectionsWords.addSite.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(true)
            }
        } lead: {
            Phrase(ConnectionsWords.sitesLead, .lead)
        } content: {
            switch sitesState(read, zone: context.zone) {
            case .loading:
                Phrase(MemoryWords.loading, .note)
            case .failed:
                MemoryReadFailed {
                    Task { await loader.tryAgain(Calls.siteList, SiteListParams()) }
                }
            case .rows(let rows) where rows.isEmpty:
                Phrase(ConnectionsWords.noSites, .note)
            case .rows(let rows):
                SettingsGroup {
                    ForEach(rows) { row in
                        SiteRowView(
                            row: row, listed: listedHosts(read), acts: acts, context: context)
                    }
                }
            }
        }
        .holdingRead(Calls.siteList, SiteListParams(), in: loader)
        .onDisappear { acts.closed() }
    }
}

/// One site's row: its host and line, its control, and under it how the
/// sign-out or the sign-in stands.
private struct SiteRowView: View {
    let row: SiteRow
    let listed: [String]
    let acts: SitesActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            SettingsRow {
                RecordTextView(RecordText(row.host), role: .itemTitle)
            } detail: {
                Phrase(row.line, .itemDetail)
            } control: {
                if row.signedIn {
                    MemoryActButton(
                        ConnectionsWords.signOut, height: .small,
                        maySend: context.memoryMaySend(Calls.siteSignOut),
                        state: acts.signOuts[row.host]?.state
                    ) { Task { await acts.signOut(row.host) } }
                } else {
                    // With no step runner, in the trial app and a picture,
                    // the sign-in is drawn off.
                    Button {
                        Task { await acts.signIn(row.host, listed: listed) }
                    } label: {
                        Text(verbatim: ConnectionsWords.signIn.text)
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(context.steps == nil || acts.signIns[row.host]?.stage == .waiting)
                }
            }
            MemoryAfter(control: acts.signOuts[row.host])
            if let step = acts.signIns[row.host] {
                SignInStageView(step: step)
            }
        }
    }
}
