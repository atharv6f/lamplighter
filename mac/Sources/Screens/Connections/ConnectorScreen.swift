// One connector's page. A connector whose tools wait for the owner's look
// shows the review; any other shows its tools with a switch each, and its
// sign-in with "Sign out", "Check that it works" and "Sign in again".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One connector's page.
struct ConnectorScreen: View {
    let context: ScreenContext
    @State private var acts: ConnectorActs

    init(server: String, context: ScreenContext) {
        self.context = context
        _acts = State(
            initialValue: ConnectorActs(
                server: server, loader: context.source.loader, acts: context.acts,
                steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        let loader = context.source.loader
        Group {
            switch connectorPageState(acts.read, zone: context.zone) {
            case .loading:
                ConnectorFrame(title: [.record(RecordText(acts.server))], context: context) {
                    Phrase(MemoryWords.loading, .note)
                }
            case .failed:
                ConnectorFrame(title: [.record(RecordText(acts.server))], context: context) {
                    MemoryReadFailed {
                        Task { await loader.tryAgain(Calls.connectorGet, acts.params) }
                    }
                }
            case .tools(let page):
                ConnectorToolsView(page: page, acts: acts, context: context)
            case .review(let page):
                ConnectorReviewView(page: page, acts: acts, context: context)
            }
        }
        .holdingRead(Calls.connectorGet, acts.params, in: loader)
        // The sign-in may name only a server the list gave.
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
        .onDisappear { acts.closed() }
    }
}

/// The page's frame: the way back to the connections page, and a title
/// that holds the connector's name.
private struct ConnectorFrame<Content: View>: View {
    let title: [MemoryPiece]
    let context: ScreenContext
    @ViewBuilder let content: Content

    var body: some View {
        PlacePage {
            MemoryLineText(title, role: .pageTitle)
        } back: {
            BackLink(ConnectionsWords.title) { context.navigation.back() }
        } content: {
            content
        }
    }
}

/// A connector's tools and its sign-in.
private struct ConnectorToolsView: View {
    let page: ConnectorToolsPage
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        ConnectorFrame(title: [.record(RecordText(page.server))], context: context) {
            if let warning = page.warning {
                Phrase(warning, .lead)
            }
            MemoryLineText(page.heading, role: .label)
            if page.tools.isEmpty {
                Phrase(ConnectionsWords.noTools, .note)
            } else {
                SettingsGroup(note: ConnectionsWords.toolsFoot) {
                    ForEach(page.tools) { tool in
                        ToolSwitchRow(
                            name: tool.name, shown: tool.shown, detail: tool.detail, on: tool.on,
                            acts: acts, context: context)
                    }
                }
            }
            LabelledPart(ConnectionsWords.signInLabel) {
                ConnectorSignInView(page: page, acts: acts, context: context)
            }
        }
    }
}

/// One tool's row: its name, what it does, and its switch while it is
/// offered.
struct ToolSwitchRow: View {
    let name: String
    let shown: PlainName
    let detail: ToolDetail
    let on: Bool?
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            row
            ToolSwitchAfter(name: name, acts: acts, context: context)
        }
    }

    private var row: some View {
        SettingsRow {
            MemoryLineText([toolNamePiece(shown)], role: .itemTitle)
        } detail: {
            switch detail {
            case .allows(let words):
                MarkedTextView(words, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            case .words(let words):
                Phrase(words, .itemDetail)
            }
        } control: {
            if let on {
                ToolSwitch(name: name, shown: shown, on: on, acts: acts, context: context)
            } else {
                Phrase(ConnectionsWords.notOffered, .said)
            }
        }
    }
}

/// Under a tool's switch once its flip is past its press: the card of the
/// service's challenge, as for a tool switched on, then the lines after.
private struct ToolSwitchAfter: View {
    let name: String
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        MemoryAfter(
            control: acts.switches[name], zone: context.zone,
            confirm: {
                if let control = acts.switches[name] { await acts.confirm(control) }
            })
    }
}

/// A tool's switch. It shows what the connector's read says, and a flip
/// sends `connector.set_tool`; the read moves once the service has it.
private struct ToolSwitch: View {
    let name: String
    let shown: PlainName
    let on: Bool
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        let maySend = context.memoryMaySend(Calls.connectorSetTool)
        let sending = !(acts.switches[name]?.state.isAtAnEnd ?? true)
        if maySend != .leftOut {
            Toggle(
                isOn: Binding(
                    get: { on },
                    set: { wanted in Task { await acts.setTool(name, on: wanted) } })
            ) {
                Text(MemoryLineText.drawn([toolNamePiece(shown)]))
            }
            .toggleStyle(.canvasSwitch)
            .labelsHidden()
            .disabled(!maySend.sends || sending)
        }
    }
}

/// A connector's sign-in: since when, "Sign out", and under it "Check that
/// it works" and "Sign in again", with what the check found and how the
/// sign-in stands.
private struct ConnectorSignInView: View {
    let page: ConnectorToolsPage
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        let listed = listedServers(
            context.source.loader.state(Calls.connectorList, ConnectorListParams()))
        // With no step runner, in the trial app and a picture, a sign-in is
        // drawn off; while a window is open no second one starts.
        let mayStep = context.steps != nil && acts.signIn.stage != .waiting
        VStack(alignment: .leading, spacing: Space.inCard) {
            SettingsGroup {
                SettingsRow {
                    Phrase(page.signIn.title, .itemTitle)
                } detail: {
                    Phrase(page.signIn.detail, .itemDetail)
                } control: {
                    if page.signIn.signedIn {
                        MemoryActButton(
                            ConnectionsWords.signOut, height: .small,
                            maySend: context.memoryMaySend(Calls.connectorSignOut),
                            state: acts.signOut?.state
                        ) { Task { await acts.signOutNow() } }
                    } else {
                        Button {
                            Task { await acts.signInNow(listed: listed) }
                        } label: {
                            Text(verbatim: ConnectionsWords.signIn.text)
                        }
                        .buttonStyle(.canvas(.ink, height: .small))
                        .disabled(!mayStep)
                    }
                }
            }
            MemoryAfter(control: acts.signOut, zone: context.zone)
            HStack(spacing: Space.cards) {
                if context.memoryMaySend(Calls.connectorCheck) != .leftOut {
                    TextLink(ConnectionsWords.checkIt) { Task { await acts.checkIt() } }
                        .disabled(!context.memoryMaySend(Calls.connectorCheck).sends)
                }
                if page.signIn.signedIn {
                    TextLink(ConnectionsWords.signInAgain) {
                        Task { await acts.signInNow(listed: listed) }
                    }
                    .disabled(!mayStep)
                }
            }
            if let found = acts.check?.result?.line {
                MarkedTextView(found, role: .note, outsideLabel: ShellWords.fromOutside)
            }
            MemoryAfter(control: acts.check, zone: context.zone)
            SignInStageView(step: acts.signIn)
        }
    }
}

/// The review of a connector's tools: what changed, the server's own words
/// for a new tool, what did not change, and the approval.
private struct ConnectorReviewView: View {
    let page: ConnectorReviewPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var wordingsOpen: Set<String> = []

    var body: some View {
        ConnectorFrame(title: page.title, context: context) {
            MemoryLineText(page.lead, role: .lead)
            if !page.changed.isEmpty {
                LabelledPart(ConnectionsWords.whatChanged) {
                    RowList {
                        ForEach(page.changed) { row in
                            ReviewRowView(
                                row: row, acts: acts, context: context,
                                open: wordingsOpen.contains(row.name)
                            ) { wordingsOpen.insert(row.name) }
                        }
                    }
                }
            }
            ForEach(page.newWords) { tool in
                LabelledPart(ConnectionsWords.ownWordsOfTheNewTool) {
                    MarkedTextView(
                        boxed: tool.words, role: .pairValue,
                        outsideLabel: ConnectionsWords.serversDescription)
                }
            }
            if !page.unchanged.isEmpty {
                LabelledPart(ConnectionsWords.unchanged) {
                    RowList {
                        ForEach(page.unchanged) { tool in
                            ListRow {
                                MemoryLineText([toolNamePiece(tool.shown)], role: .itemTitle)
                            } detail: {
                                ToolDetailView(detail: tool.detail)
                            }
                        }
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.blocks) {
                HStack(spacing: Space.blocks) {
                    MemoryActButton(
                        ConnectionsWords.approve, kind: .ink,
                        maySend: context.memoryMaySend(Calls.connectorApprove),
                        state: acts.approve?.state
                    ) { Task { await acts.approveTools(page) } }
                    Button {
                        context.navigation.back()
                    } label: {
                        Text(
                            MemoryLineText.drawn([
                                .words("Keep "), .record(RecordText(page.server)),
                                .words(" held back"),
                            ]))
                    }
                    .buttonStyle(.canvas(.line))
                }
                MemoryAfter(
                    control: acts.approve, zone: context.zone,
                    confirm: {
                        if let approve = acts.approve { await acts.confirm(approve) }
                    })
            }
        }
    }
}

/// One tool that changed: "New:", "Changed:" or "Gone:" and its name, what
/// it does, its switch, and "Read both wordings" for words that changed.
private struct ReviewRowView: View {
    let row: ReviewRow
    let acts: ConnectorActs
    let context: ScreenContext
    let open: Bool
    let openWordings: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ListRow {
                MemoryLineText(
                    [.words(row.label + " "), toolNamePiece(row.shown)],
                    role: .itemTitle)
            } detail: {
                ToolDetailView(detail: row.detail)
            } mark: {
                Dot(.needs)
            } trailing: {
                if row.change == .new, let on = row.on {
                    ToolSwitch(
                        name: row.name, shown: row.shown, on: on, acts: acts, context: context)
                } else if row.wordings != nil, !open {
                    TextLink(ConnectionsWords.readBothWordings, action: openWordings)
                }
            }
            ToolSwitchAfter(name: row.name, acts: acts, context: context)
            if open, let wordings = row.wordings {
                MarkedTextView(
                    boxed: wordings.approved, role: .pairValue,
                    outsideLabel: ConnectionsWords.approvedWording)
                MarkedTextView(
                    boxed: wordings.now, role: .pairValue, outsideLabel: ConnectionsWords.wordingNow
                )
            }
        }
    }
}

/// What a tool does, in the harness's words or the app's.
private struct ToolDetailView: View {
    let detail: ToolDetail

    var body: some View {
        switch detail {
        case .allows(let words):
            MarkedTextView(words, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
        case .words(let words):
            Phrase(words, .itemDetail)
        }
    }
}

/// A tool's plain name as a piece of a line: the app's own words for its own
/// tools, any other tool's name read as words in the plain look.
private func toolNamePiece(_ shown: PlainName) -> MemoryPiece {
    switch shown {
    case .words(let words): .words(words)
    case .named(let name): .record(name)
    }
}
