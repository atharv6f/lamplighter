// "Website sign-ins" on the connections page: each web site in the settings,
// with "Sign out" when a sign-in is kept for it and "Sign in" when none is.
// With no site there is nothing to draw, since the app cannot add one. A
// host a sign-in names comes from `site.list` only.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The web sites, under their label.
struct SitesPart: View {
    let sites: SitesState
    let context: ScreenContext
    @State private var acts: SitesActs

    init(sites: SitesState, context: ScreenContext) {
        self.sites = sites
        self.context = context
        _acts = State(
            initialValue: SitesActs(
                acts: context.acts, steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        content.onDisappear { acts.closed() }
    }

    @ViewBuilder private var content: some View {
        switch sites {
        case .loading:
            EmptyView()
        case .failed:
            LabelledPart(ConnectionsWords.websiteSignIns) {
                MemoryReadFailed {
                    let loader = context.source.loader
                    Task { await loader.tryAgain(Calls.siteList, SiteListParams()) }
                }
            }
        case .rows(let rows):
            if !rows.isEmpty {
                LabelledPart(ConnectionsWords.websiteSignIns) {
                    LinedCard {
                        ForEach(rows) { row in
                            SiteRowView(
                                row: row, listed: rows.map(\.host), acts: acts, context: context)
                        }
                    }
                }
            }
        }
    }
}

/// One site's row: its host, its control, and under it how the sign-out or
/// the sign-in stands.
private struct SiteRowView: View {
    let row: SiteRow
    let listed: [String]
    let acts: SitesActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            TileRow {
                Tile(.web)
            } title: {
                RecordTextView(RecordText(row.host), role: .itemTitle)
            } trailing: {
                if row.signedIn { signOut } else { signIn }
            }
            if acts.signOuts[row.host] != nil || acts.signIns[row.host] != nil {
                VStack(alignment: .leading, spacing: Space.related) {
                    MemoryAfter(control: acts.signOuts[row.host], zone: context.zone)
                    if let step = acts.signIns[row.host] {
                        SignInStageView(step: step)
                    }
                }
                .padding(.horizontal, Space.inCard)
            }
        }
    }

    private var signOut: some View {
        MemoryActButton(
            ConnectionsWords.signOut, height: .small,
            maySend: context.memoryMaySend(Calls.siteSignOut),
            state: acts.signOuts[row.host]?.state
        ) { Task { await acts.signOut(row.host) } }
    }

    /// With no step runner, in the trial app and a picture, the sign-in is
    /// drawn off.
    private var signIn: some View {
        Button {
            Task { await acts.signIn(row.host, listed: listed) }
        } label: {
            Text(verbatim: ConnectionsWords.signIn.text)
        }
        .buttonStyle(.canvas(.line, height: .small))
        .disabled(context.steps == nil || acts.signIns[row.host]?.stage == .waiting)
    }
}
