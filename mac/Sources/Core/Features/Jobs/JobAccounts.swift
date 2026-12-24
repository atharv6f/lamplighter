// The connected accounts a job may use. A job's record names each tool it may
// use, while the owner thinks of accounts, as on the connections page. So the
// form has one switch for each account, which names all the tools the owner
// has on there, and a job's card says what those tools do in that page's words.

import Foundation
import LinkRecords
import Words

/// One account on a job's form, with its switch.
public struct JobAccount: Sendable, Equatable, Identifiable {
    /// The account.
    public let head: AccountHead
    /// Whether the job may use it.
    public let isOn: Bool

    /// The server names the row.
    public var id: String { head.server }
}

/// The accounts a job's form shows: each one that works now, and each one the
/// job already names, so that one that stopped working can be taken off.
public func jobAccounts(_ listed: ConnectorListReturns, chosen: [String]) -> [JobAccount] {
    let named = Set(chosen.compactMap(serverOfTool))
    let ready = listed.connectors.filter { $0.state == .ready }.map(\.server)
    let others = named.subtracting(ready).sorted()
    return (ready + others).map { server in
        let offered = listed.offered?.first { $0.server == server }
        return JobAccount(head: AccountHead(server, offered), isOn: named.contains(server))
    }
}

/// The tools a job gets with an account: each one the owner has on. A run
/// can't use one that is off, and a job that names it doesn't start.
public func jobAccountTools(_ tools: [ConnectorTool]) -> [String] {
    tools.filter { $0.on && $0.change != .gone }.map(\.name)
}

extension JobsFormValues {
    /// Lets the job use these tools of the account and no others of it.
    /// None takes the account off the job.
    public mutating func setAccount(_ server: String, tools: [String]) {
        let others = (connectorTools ?? []).filter { serverOfTool($0) != server }
        connectorTools = (others + tools).sorted()
    }
}

/// What a job may use, a line for each account: "Gmail: Read your email,
/// Write drafts". A tool this app has no words for goes by its own name.
func jobsCardAccounts(_ tools: [String]) -> [JobsLine] {
    let servers = Set(tools.map(serverOfTool))
    let known = servers.compactMap { $0.flatMap(accountEntry) }.sorted { $0.server < $1.server }
    let lines = known.map { entry in
        let does = jobsAccountDoes(tools.filter { serverOfTool($0) == entry.server }, entry)
        return JobsLine(entry.name) + ": " + JobsLine.joined(does, separator: ", ")
    }
    let unknown = tools.filter { tool in !known.contains { $0.server == serverOfTool(tool) } }
    guard !unknown.isEmpty else { return lines }
    return lines + [jobsList(unknown.map(jobsToolName))]
}

/// What the tools of one account do. A group's words are said only when the
/// job has all its tools, so a card never says more than the job may do.
private func jobsAccountDoes(_ tools: [String], _ entry: AccountEntry) -> [JobsLine] {
    var left = tools
    var does: [JobsLine] = []
    for group in entry.groups {
        let names = group.tools.map { "\(entry.server)__\($0.name)" }
        guard names.allSatisfy(left.contains) else { continue }
        left.removeAll(where: names.contains)
        does.append(JobsLine(group.title))
    }
    return does + left.map(jobsToolName)
}

private func jobsToolName(_ tool: String) -> JobsLine {
    JobsLine([.record(RecordText(tool, look: .mono))])
}

/// The server of an account's tool, which its name starts with:
/// "gmail" of "gmail__get_thread".
private func serverOfTool(_ tool: String) -> String? {
    tool.range(of: "__").map { String(tool[..<$0.lowerBound]) }
}
