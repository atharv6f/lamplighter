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
    /// Why it can't be used now, or nil for one that works. The switch of one
    /// that can't be used only turns off.
    public let problem: AppWords?

    /// The server names the row.
    public var id: String { head.server }
}

/// The accounts a job's form shows: each one that works now, then each one of
/// the owner's that stopped, with why, so that none goes from the form without
/// a word. One the job names that is no longer connected comes last, to be
/// taken off.
public func jobAccounts(
    _ listed: ConnectorListReturns, chosen: [String], zone: DrawingZone
) -> [JobAccount] {
    guard case .accounts(let yours, _) = accountsList(.loaded(listed), zone: zone) else {
        return []
    }
    let named = Set(chosen.compactMap(serverOfTool))
    let accounts = yours.map { row in
        JobAccount(head: row.head, isOn: named.contains(row.id), problem: whyNotUsable(row))
    }
    // One whose set-up was never finished has never worked, so it is left out.
    let unfinished = Set(yours.filter { $0.control == .finish }.map(\.id)).subtracting(named)
    let shown = accounts.filter { !unfinished.contains($0.id) }
    let gone = named.subtracting(yours.map(\.id)).sorted().map { server in
        let offered = listed.offered?.first { $0.server == server }
        return JobAccount(
            head: AccountHead(server, offered), isOn: true, problem: JobAccountWords.notConnected)
    }
    return shown.filter { $0.problem == nil } + shown.filter { $0.problem != nil } + gone
}

/// Why the account can't be used, as its row on the connections page says it.
/// That row's button says some of it, and the form has no such button.
private func whyNotUsable(_ row: AccountRow) -> AppWords? {
    if let line = row.line { return line }
    return switch row.control {
    case .signIn: JobAccountWords.signedOut
    case .finish: JobAccountWords.notSetUp
    case .review, .connect, .open: nil
    }
}

/// The words only a job's form says of an account.
private enum JobAccountWords {
    static let signedOut: AppWords = "Signed out"
    static let notSetUp: AppWords = "Setup isn't finished"
    static let notConnected: AppWords = "Not connected"
}

/// The tools a job gets with an account: each one the owner has on, since a
/// run can't use one that is off.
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
