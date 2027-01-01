// The connected accounts a job may use. A job's record names each tool it may
// use, while the owner thinks of accounts, as on the connections page. So the
// form has one switch for each account, which names all the tools the owner
// has on there, and a job's card says what those tools do in that page's words.

import Foundation
import LinkRecords
import Words

/// One account on a job's form, with its switch.
public struct JobAccount: Sendable, Equatable, Identifiable {
    /// The account's id.
    public let server: String
    /// Its app, with the owner's name for the account when the app has more
    /// than one: "Gmail: Work".
    public let title: RecordText
    /// Whether the job may use it.
    public let isOn: Bool
    /// Why it can't be used now, or nil for one that works. The switch of one
    /// that can't be used only turns off.
    public let problem: AppWords?

    /// The account names the row.
    public var id: String { server }
}

/// The accounts a job's form shows: each one that works now, then each one of
/// the owner's that can't be used, with why, so that none goes from the form
/// without a word. One the job names that is no longer connected comes last,
/// to be taken off. `staysHere` says that a model on this Mac does the job.
public func jobAccounts(
    _ listed: ConnectorListReturns, chosen: [String], staysHere: Bool, zone: DrawingZone
) -> [JobAccount] {
    let named = Set(chosen.compactMap(serverOfTool))
    let onlyOnThisMac = Set(
        listed.connectors.filter { $0.use == .private && !staysHere }.map(\.server))
    // One whose set-up was never finished has never worked, so it is left out.
    let shown = listedAccounts(listed, zone: zone)
        .filter { $0.wasInUse || named.contains($0.id) }
        .map { account in
            JobAccount(
                server: account.id, title: jobAccountTitle(account.head, among: listed),
                isOn: named.contains(account.id),
                problem: account.trouble
                    ?? (onlyOnThisMac.contains(account.id) ? JobAccountWords.onlyOnThisMac : nil))
        }
    let gone = named.subtracting(shown.map(\.id)).sorted().map { server in
        JobAccount(
            server: server, title: RecordText(jobAccountName(server, among: listed.connectors)),
            isOn: true, problem: JobAccountWords.notConnected)
    }
    return shown.filter { $0.problem == nil } + shown.filter { $0.problem != nil } + gone
}

private func jobAccountTitle(_ head: AccountHead, among listed: ConnectorListReturns) -> RecordText
{
    let ofTheApp = listed.connectors.filter { $0.service == head.app.service }
    return ofTheApp.count > 1 ? head.whole : head.app.title
}

/// The words only a job's form says of an account.
private enum JobAccountWords {
    static let notConnected: AppWords = "Not connected"
    static let onlyOnThisMac: AppWords = "Only with a model on this Mac"
}

/// The tools a job gets with an account: each one the owner didn't
/// say Never to, since a run can't use one of those.
public func jobAccountTools(_ tools: [ConnectorTool]) -> [String] {
    tools.filter { $0.answer != .never && $0.change != .gone }.map(\.name)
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
/// Write drafts". An app with several accounts says which: "Gmail (Work)". A
/// tool this app has no words for goes by its own name.
func jobsCardAccounts(_ tools: [String], among accounts: [Connector]) -> [JobsLine] {
    let servers = Set(tools.compactMap(serverOfTool)).sorted()
    let known = servers.filter { accountEntry(serviceOfAccount($0)) != nil }
    let lines = known.compactMap { server -> JobsLine? in
        guard let entry = accountEntry(serviceOfAccount(server)) else { return nil }
        let does = jobsAccountDoes(tools, of: server, entry)
        let name = RecordText(jobAccountName(server, among: accounts))
        return JobsLine([.record(name)]) + ": " + JobsLine.joined(does, separator: ", ")
    }
    let unknown = tools.filter { tool in !known.contains { $0 == serverOfTool(tool) } }
    guard !unknown.isEmpty else { return lines }
    return lines + [jobsList(unknown.map(jobsToolName))]
}

/// Each place a job sends to by itself, a line for each. It says that the owner
/// sees no message first, since this is what the yes to the job gives away. The
/// place's id stands beside its name, since a name can be another's too. An
/// email address has no other name, so it stands alone.
func jobsCardSends(_ sends: [JobSend]?, among accounts: [Connector]) -> [JobsLine] {
    (sends ?? []).map { place in
        let account = serverOfTool(place.tool) ?? place.tool
        let most: AppWords =
            place.most == 1
            ? "at most 1 message each time. You won't see it first."
            : "at most " + countWords(place.most)
                + " messages each time. You won't see them first."
        let named = JobsLine([.record(RecordText(place.name))])
        let id = JobsLine([.record(RecordText(place.to, look: .mono))])
        let sendsTo = place.name == place.to ? named + " with " : named + " (" + id + ") in "
        return sendsTo + JobsLine([.record(RecordText(jobAccountName(account, among: accounts)))])
            + ", " + most
    }
}

/// The account's app, and which of its accounts when it has several. One that
/// is not among the accounts goes by its id, unless it is the app's first.
func jobAccountName(_ server: String, among accounts: [Connector]) -> String {
    let service = serviceOfAccount(server)
    let app = accountEntry(service)?.name.text ?? ToolNames.readable(service)
    guard let account = accounts.first(where: { $0.server == server }) else {
        return server == service ? app : "\(app) (\(server))"
    }
    let ofTheApp = accounts.filter { $0.service == account.service }
    return ofTheApp.count > 1 ? "\(app) (\(account.name))" : app
}

/// What the tools of one account do. A group's words are said only when the
/// job has all its tools, so a card never says more than the job may do.
private func jobsAccountDoes(
    _ tools: [String], of server: String, _ entry: AccountEntry
) -> [JobsLine] {
    var left = tools.filter { serverOfTool($0) == server }
    var does: [JobsLine] = []
    for group in entry.groups {
        let names = group.tools.map { "\(server)__\($0.name)" }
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
func serverOfTool(_ tool: String) -> String? {
    tool.range(of: "__").map { String(tool[..<$0.lowerBound]) }
}
