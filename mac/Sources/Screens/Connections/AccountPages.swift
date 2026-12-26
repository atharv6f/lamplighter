// The pages of an account that is signed in to: choosing what Lamplighter
// may do there for the first time, the connected account, and a change to
// its tools to look over.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The first choice of what Lamplighter may do in an account.
struct AccountChoosePage: View {
    let page: ChoosePage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var off: Set<String> = []

    var body: some View {
        AccountFrame(page.head, before: AccountWords.connecting, context: context) {
            ConnectTrail(at: 1)
            if page.notAnswering {
                AccountNotAnswering(words: AccountWords.notAnswering, acts: acts, context: context)
            } else {
                AccountToolsView(tools: page.tools, limit: page.limit) { line in
                    !off.isSuperset(of: line.names)
                } flip: { line, on in
                    if on { off.subtract(line.names) } else { off.formUnion(line.names) }
                }
                .disabled(acts.isApproving)
                AllowRow(
                    shown: page.shown, off: off,
                    allowsNothing: off.isSuperset(of: page.tools.lines.flatMap(\.names)),
                    acts: acts, context: context)
            }
        }
    }
}

extension ConnectorActs {
    /// Whether an approval is on its way or waits for the owner's yes. What
    /// is switched meanwhile would not be in it.
    fileprivate var isApproving: Bool {
        guard let approve else { return false }
        return approve.card != nil || !approve.state.isAtAnEnd
    }
}

/// "Not now" and "Allow", then the card that asks for the owner's yes.
private struct AllowRow: View {
    let shown: Hash
    let off: Set<String>
    let allowsNothing: Bool
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            HStack(spacing: Space.related) {
                if allowsNothing { Phrase(AccountWords.nothingOn, .itemDetail) }
                Spacer(minLength: 0)
                Button {
                    context.navigation.back()
                } label: {
                    Text(verbatim: AccountWords.notNow.text)
                }
                .buttonStyle(.canvas(.line))
                MemoryActButton(
                    AccountWords.allow, kind: .ink,
                    maySend: context.memoryMaySend(Calls.connectorApprove),
                    state: acts.approve?.state
                ) { Task { await acts.allow(shown: shown, off: off) } }
                .disabled(allowsNothing)
            }
            AfterApproval(acts: acts, context: context)
        }
    }
}

/// The card that asks for the owner's yes to an approval, and the lines
/// after it.
private struct AfterApproval: View {
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        MemoryAfter(
            control: acts.approve, zone: context.zone,
            confirm: { if let approve = acts.approve { await acts.confirm(approve) } })
    }
}

/// An account whose server does not answer, with a way to try it once more.
private struct AccountNotAnswering: View {
    let words: AppWords
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        AccountNotice(words) {
            EmptyView()
        } action: {
            MemoryActButton(
                AccountWords.tryAgain, height: .small,
                maySend: context.memoryMaySend(Calls.connectorCheck), state: acts.check?.state
            ) { Task { await acts.checkIt() } }
        }
        MemoryAfter(control: acts.check, zone: context.zone)
    }
}

/// A connected account.
struct AccountConnectedPage: View {
    let page: ConnectedPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var renewing = false
    @State private var disconnecting: Bool

    init(page: ConnectedPage, acts: ConnectorActs, context: ScreenContext) {
        self.page = page
        self.acts = acts
        self.context = context
        _disconnecting = State(
            initialValue: context.local["connections.disconnecting"] == .bool(true))
    }

    var body: some View {
        AccountFrame(page.head, context: context) {
            if renewing, let renew = page.renew {
                AccountSignInForm(page: renew, acts: acts, context: context) { renewing = false }
                TextLink(AccountWords.keep) { renewing = false }
            } else {
                parts
            }
        }
        .holdingJobs(in: context.source.loader)
        .overlay {
            if disconnecting {
                DisconnectQuestion(
                    head: page.head, kept: page.kept, isAsked: $disconnecting,
                    acts: acts, context: context)
            }
        }
    }

    @ViewBuilder private var parts: some View {
        if let trouble = page.trouble {
            AccountNotAnswering(words: trouble, acts: acts, context: context)
        }
        if let example = page.example {
            TryAsking(example: example) { context.navigation.openHome(writing: example) }
        }
        if page.head.server == gitHubServer, context.memoryOffered.contains("coding") {
            GitHubReposPart(context: context)
        }
        AccountToolsView(tools: page.tools, limit: page.limit, isOn: \.on) { line, on in
            Task { await acts.setLine(line, on: on, page: page) }
        }
        .disabled(acts.isApproving || !context.memoryMaySend(Calls.connectorSetTool).sends)
        AfterApproval(acts: acts, context: context)
        ForEach(page.tools.lines.flatMap(\.names), id: \.self) { tool in
            MemoryAfter(control: acts.switches[tool], zone: context.zone)
        }
        let users = jobsUsing(
            account: page.head.server,
            in: context.source.loader.state(Calls.jobList, JobListParams()))
        if !users.isEmpty {
            LabelledPart(JobsWords.usedBy) { JobsUsersNames(users: users, context: context) }
        }
        AccountSignInCard(page: page, acts: acts, context: context) {
            acts.pageAsks()
            renewing = true
        }
        DisconnectButton(
            title: page.head.title, isAsked: $disconnecting, acts: acts, context: context)
    }
}

/// A question to try, which starts a chat with it in the message box.
private struct TryAsking: View {
    let example: AppWords
    let ask: () -> Void

    var body: some View {
        HStack(spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(AccountWords.tryIt, .itemDetail)
                Phrase(example, .pairValue)
            }
            Spacer(minLength: 0)
            Button(action: ask) { Text(verbatim: AccountWords.ask.text) }
                .buttonStyle(.canvas(.ink, height: .small))
        }
        .padding(Space.inCard)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
    }
}

/// An account's sign-in: since when, whether it works, and a new one.
private struct AccountSignInCard: View {
    let page: ConnectedPage
    let acts: ConnectorActs
    let context: ScreenContext
    /// Opens the form of a sign-in that needs something typed.
    let renew: () -> Void

    var body: some View {
        let standing = acts.pictured(context)
        LabelledPart(AccountWords.signInLabel) {
            AccountStandingNotice(standing: standing, acts: acts)
            if standing == .waiting {
                AccountWaitCard(standing: standing, page: nil, acts: acts, now: context.now)
            } else {
                LinedCard {
                    TileRow {
                        Tile(.key)
                    } title: {
                        Phrase(page.signIn.title, .itemTitle)
                    } detail: {
                        if let detail = page.signIn.detail { Phrase(detail, .itemDetail) }
                    } trailing: {
                        buttons
                    }
                }
            }
            if let found = acts.check?.result?.line {
                MarkedTextView(found, role: .note, outsideLabel: ShellWords.fromOutside)
            }
            // An account that does not answer has its lines at the top.
            if page.trouble == nil { MemoryAfter(control: acts.check, zone: context.zone) }
        }
    }

    private var buttons: some View {
        HStack(spacing: Space.related) {
            if page.trouble == nil {
                MemoryActButton(
                    AccountWords.check, height: .small,
                    maySend: context.memoryMaySend(Calls.connectorCheck), state: acts.check?.state
                ) { Task { await acts.checkIt() } }
            }
            if page.signIn.canSignIn {
                Button {
                    if page.renew == nil { signInAgain() } else { renew() }
                } label: {
                    Text(
                        verbatim: (page.renew == nil
                            ? AccountWords.signInAgain : AccountWords.replaceToken).text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
    }

    private func signInAgain() {
        let listed = listedServers(
            context.source.loader.state(Calls.connectorList, ConnectorListParams()))
        Task { await acts.signInAgain(listed: listed) }
    }
}

/// "Disconnect Gmail" at the end of a page, which asks first, and what came
/// of it.
private struct DisconnectButton: View {
    let title: RecordText
    @Binding var isAsked: Bool
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Button {
                isAsked = true
            } label: {
                Text(
                    MemoryLineText.drawn([
                        .words(AccountWords.disconnect + " "), .record(title),
                    ]))
            }
            .buttonStyle(.canvas(.remove))
            .disabled(!context.memoryMaySend(Calls.connectorRemove).sends)
            MemoryAfter(control: acts.remove, zone: context.zone)
        }
    }
}

/// "Disconnect Gmail?", with what it does, what it leaves, and the jobs that
/// won't run without it.
private struct DisconnectQuestion: View {
    let head: AccountHead
    let kept: AppWords?
    @Binding var isAsked: Bool
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        PageQuestion {
            isAsked = false
        } title: {
            MemoryLineText(
                [.words(AccountWords.disconnect + " "), .record(head.title), .words("?")],
                role: .askTitle)
        } line: {
            JobsLineView(
                .joined([JobsLine(AccountWords.disconnectDoes)] + more, separator: " "),
                role: .askWhy)
        } actions: {
            Button {
                isAsked = false
            } label: {
                Text(verbatim: AccountWords.keep.text)
            }
            .buttonStyle(.canvas(.line))
            Button(action: leave) { Text(verbatim: AccountWords.disconnect.text) }
                .buttonStyle(.canvas(.remove))
        }
    }

    /// What else it removes, what still works after it, and the jobs that
    /// won't.
    private var more: [JobsLine] {
        let loader = context.source.loader
        let jobs = loader.state(Calls.jobList, JobListParams())
        let client = clientRemovedWith(
            account: head.server, in: loader.state(Calls.connectorList, ConnectorListParams()))
        return [
            client.map { JobsLine($0) }, kept.map { JobsLine($0) },
            jobsStopWithout(account: head.server, in: jobs),
        ]
        .compactMap { $0 }
    }

    private func leave() {
        isAsked = false
        let here = context.navigation.current
        Task {
            // The owner may have gone elsewhere meanwhile, and stays there.
            if await acts.disconnect(), context.navigation.current == here {
                context.navigation.back()
            }
        }
    }
}

/// What changed in an account's tools, to look over before it is used again.
struct AccountReviewPage: View {
    let page: ConnectorReviewPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var off: Set<String>
    @State private var disconnecting = false

    init(page: ConnectorReviewPage, acts: ConnectorActs, context: ScreenContext) {
        self.page = page
        self.acts = acts
        self.context = context
        _off = State(initialValue: page.off)
    }

    var body: some View {
        AccountFrame(
            page.head, before: AccountWords.review, line: ConnectionsWords.reviewLead,
            context: context
        ) {
            VStack(alignment: .leading, spacing: Space.cards) {
                if !page.changed.isEmpty {
                    LabelledPart(ConnectionsWords.whatChanged) {
                        LinedCard {
                            ForEach(page.changed) { row in
                                ReviewRowView(
                                    row: row, isOn: !off.contains(row.id),
                                    isOpen: context.local["connections.open"]
                                        == .string(row.id)
                                ) { flip([row.id], $0) }
                            }
                        }
                    }
                }
                if !page.unchanged.lines.isEmpty {
                    AccountToolsView(tools: page.unchanged, limit: nil) { line in
                        !off.isSuperset(of: line.names)
                    } flip: { line, on in
                        flip(line.names, on)
                    }
                }
            }
            .disabled(acts.isApproving)
            AllowRow(
                shown: page.shown, off: off, allowsNothing: off.isSuperset(of: stillThere),
                acts: acts, context: context)
            // The one way out when the owner does not want the change, or
            // the service cannot approve it, as with a tool that is gone.
            DisconnectButton(
                title: page.head.title, isAsked: $disconnecting, acts: acts, context: context)
        }
        .holdingJobs(in: context.source.loader)
        .overlay {
            if disconnecting {
                DisconnectQuestion(
                    head: page.head, kept: page.kept, isAsked: $disconnecting,
                    acts: acts, context: context)
            }
        }
        // The tools changed again while the page was open: what was switched
        // for the ones before does not hold for these.
        .onChange(of: page.shown) { off = page.off }
    }

    private var stillThere: [String] {
        page.changed.filter { $0.change != .gone }.map(\.id)
            + page.unchanged.lines.flatMap(\.names)
    }

    private func flip(_ tools: [String], _ on: Bool) {
        if on { off.subtract(tools) } else { off.formUnion(tools) }
    }
}

/// One tool that changed, with its switch and the words behind the change.
private struct ReviewRowView: View {
    let row: ReviewRow
    let isOn: Bool
    let flip: @MainActor (Bool) -> Void
    @State private var isOpen: Bool

    /// `isOpen` is whether the words show from the start, as in a picture.
    init(
        row: ReviewRow, isOn: Bool, isOpen: Bool, flip: @escaping @MainActor (Bool) -> Void
    ) {
        self.row = row
        self.isOn = isOn
        self.flip = flip
        _isOpen = State(initialValue: isOpen)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            TileRow {
                Dot(.needs)
            } title: {
                MemoryLineText(
                    [.words(row.label + " "), plainNamePiece(row.tool.shown)], role: .itemTitle)
            } detail: {
                if let detail = row.detail { Phrase(detail, .itemDetail) }
            } trailing: {
                HStack(spacing: Space.inCard) {
                    OpensMore(AccountWords.details, isOpen: $isOpen)
                    if row.change != .gone {
                        AccountSwitch(name: row.tool.shown, isOn: isOn, flip: flip)
                    }
                }
            }
            if isOpen { words }
        }
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let approved = row.approved {
                MarkedTextView(
                    boxed: approved, role: .itemDetail,
                    outsideLabel: ConnectionsWords.approvedWording)
            }
            MarkedTextView(
                boxed: row.tool.words, role: .itemDetail,
                outsideLabel: row.approved == nil
                    ? ConnectionsWords.serversDescription : ConnectionsWords.wordingNow)
            if let note = row.changesNote { Phrase(note, .itemDetail) }
            if let changes = row.otherChanges {
                OutsideBox(from: ConnectionsWords.otherChanges) {
                    CodeBox { DiffLinesView(change: changes) }
                }
            }
        }
        .padding(.horizontal, Space.inCard)
        .padding(.bottom, Space.inCard)
    }
}
