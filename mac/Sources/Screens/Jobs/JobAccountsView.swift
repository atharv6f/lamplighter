// The accounts on a job's form, new or a change: one switch for each. A run
// can use no account that is off here, and nobody is there to ask for one.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The accounts a job may use, drawn once there is one to pick. The page it is
/// on holds their read, with `holdingAccounts`: this part draws nothing before
/// the answer, and a task on a view that draws nothing never runs.
struct JobAccountsGroup: View {
    @Bindable var flow: JobsFormFlow
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        switch loader.state(Calls.connectorList, ConnectorListParams()) {
        case .notAsked, .loading:
            EmptyView()
        case .failed:
            LabelledPart(JobAccountsWords.accounts) {
                MemoryReadFailed {
                    Task { await loader.tryAgain(Calls.connectorList, ConnectorListParams()) }
                }
            }
        case .loaded(let listed):
            let accounts = jobAccounts(
                listed, chosen: flow.values.connectorTools ?? [],
                staysHere: flow.staysHere(paid: loader.paidModel(own: flow.values.model)),
                zone: context.zone)
            if !accounts.isEmpty {
                SettingsGroup(JobAccountsWords.accounts) {
                    ForEach(accounts) { account in
                        JobAccountRow(flow: flow, account: account, context: context)
                    }
                }
            }
        }
    }
}

extension ReadLoader {
    /// The owner's accounts, once they are read, so a job's card can say which
    /// one of several it means. It says the app alone until then.
    var ownersAccounts: [Connector] {
        guard case .loaded(let listed) = state(Calls.connectorList, ConnectorListParams()) else {
            return []
        }
        return listed.connectors
    }
}

extension View {
    /// Holds the owner's accounts, while a page or a card that names them is
    /// on screen.
    func holdingAccounts(in loader: ReadLoader) -> some View {
        holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
    }
}

/// One account's switch. Turning it on names the account's tools on the job,
/// so it waits until they are read.
private struct JobAccountRow: View {
    @Bindable var flow: JobsFormFlow
    let account: JobAccount
    let context: ScreenContext

    private var read: ConnectorGetParams { ConnectorGetParams(server: account.id) }

    var body: some View {
        let loader = context.source.loader
        let state = loader.state(Calls.connectorGet, read)
        SettingsRow {
            RecordTextView(account.title, role: .itemTitle)
        } detail: {
            if let problem = account.problem {
                HStack(spacing: Space.related) {
                    Dot(.needs)
                    Phrase(problem, .itemDetail)
                }
            } else if case .failed = state, !account.isOn {
                MemoryReadFailed { Task { await loader.tryAgain(Calls.connectorGet, read) } }
            }
        } control: {
            Toggle(
                isOn: Binding(
                    get: { account.isOn },
                    set: { flow.values.setAccount(account.id, tools: $0 ? tools(state) ?? [] : []) }
                )
            ) {
                Text(MemoryLineText.drawn([.record(account.title)]))
            }
            .toggleStyle(.canvasSwitch)
            .labelsHidden()
            .disabled(!account.isOn && (account.problem != nil || tools(state) == nil))
        }
        .holdingRead(Calls.connectorGet, read, in: loader)
    }

    /// The tools the job would get, or nil while they are not known.
    private func tools(_ state: ReadState<ConnectorGetReturns>) -> [String]? {
        guard case .loaded(let answer) = state else { return nil }
        return jobAccountTools(answer.tools)
    }
}

/// The words only this part says.
private enum JobAccountsWords {
    static let accounts: AppWords = "Accounts"
}
