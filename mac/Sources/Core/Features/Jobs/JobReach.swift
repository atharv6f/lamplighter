// What a job reads and what it can do with nobody watching, in one sentence:
// "It reads Gmail, files on this Mac and the web, and only writes to you." On the
// job's page it stands beside "Change", and by a job that a chat proposes it says
// the same of what the job will do.

import LinkRecords
import Words

/// How far a job's hands go.
private enum JobReach {
    /// It may change nothing at all.
    case readsOnly
    /// It only reads the accounts it uses, and its reply goes to the owner.
    case writesToYou
    /// It has a tool that changes something in an account.
    case usesAccounts
    /// It works on a repository.
    case codes(in: String)
}

/// What the owner's yes to a job covers in every run of it, and so is never asked
/// about again. A job in another mode asks first.
private func jobAgreedTo(_ job: Job) -> JobsLine {
    guard job.mode == .auto else { return JobsLine("") }
    return JobsLine(
        " It can change files and run commands in the work folder without asking.")
}

/// What the job does now: "It reads Gmail, files on this Mac and the web, and only
/// writes to you."
func jobReaches(_ job: Job, accounts: [Connector]) -> JobsLine {
    let places = jobReads(job, among: accounts)
    switch jobReach(job) {
    case .readsOnly: return JobsLine("It reads ") + places + ", and can't change anything."
    case .writesToYou:
        return JobsLine("It reads ") + places + ", and only writes to you."
            + jobAgreedTo(job)
    case .usesAccounts:
        guard let sendsTo = jobSendsTo(job) else {
            return JobsLine("It uses ") + places + ", and asks before it sends anything."
                + jobAgreedTo(job)
        }
        return JobsLine("It uses ") + places + ". It sends to " + sendsTo
            + " by itself, and asks before it sends anything else."
            + jobAgreedTo(job)
    case .codes(let repo):
        let copy = JobsLine("It works in a copy of ") + JobsLine([.record(RecordText(repo))])
        guard let sendsTo = jobSendsTo(job) else { return copy + ", and asks before it pushes." }
        return copy + ". It sends to " + sendsTo + " by itself, and asks before it pushes."
    }
}

/// The same of a job that is not set up yet: "It'll read files on this Mac and the web, and
/// only write to you."
func jobWillReach(_ job: Job, accounts: [Connector]) -> JobsLine {
    let places = jobReads(job, among: accounts)
    switch jobReach(job) {
    case .readsOnly: return JobsLine("It'll read ") + places + ", and can't change anything."
    case .writesToYou:
        return JobsLine("It'll read ") + places + ", and only write to you."
            + jobAgreedTo(job)
    case .usesAccounts:
        guard let sendsTo = jobSendsTo(job) else {
            return JobsLine("It'll use ") + places + ", and ask before it sends anything."
                + jobAgreedTo(job)
        }
        return JobsLine("It'll use ") + places + ". It'll send to " + sendsTo
            + " by itself, and ask before it sends anything else."
            + jobAgreedTo(job)
    case .codes(let repo):
        let copy = JobsLine("It'll work in a copy of ") + JobsLine([.record(RecordText(repo))])
        guard let sendsTo = jobSendsTo(job) else { return copy + ", and ask before it pushes." }
        return copy + ". It'll send to " + sendsTo + " by itself, and ask before it pushes."
    }
}

/// What the card of a draft says the job will reach. Nil for a change to a job, whose
/// lines say what is different.
func jobsCardReach(_ draft: JobDraft, accounts: [Connector]) -> JobsLine? {
    draft.before == nil ? jobWillReach(draft.job, accounts: accounts) : nil
}

/// The places the owner let it send to with nobody looking first, by their names.
/// Nil when there is none.
private func jobSendsTo(_ job: Job) -> JobsLine? {
    guard let sends = job.sends, !sends.isEmpty else { return nil }
    return jobsList(sends.map { JobsLine([.record(RecordText($0.name))]) })
}

private func jobReach(_ job: Job) -> JobReach {
    if let repo = job.repo { return .codes(in: repo) }
    if job.mode == .readOnly { return .readsOnly }
    return job.connectorTools.allSatisfy(onlyReads) ? .writesToYou : .usesAccounts
}

/// Whether the tool is one this app knows to change nothing. One it does not
/// know may change something, so the sentence says that the job uses the account.
private func onlyReads(_ tool: String) -> Bool {
    guard let server = serverOfTool(tool), let entry = accountEntry(serviceOfAccount(server))
    else { return false }
    let name = tool.dropFirst(server.count + 2)
    return entry.groups.flatMap(\.tools).contains {
        $0.name == name && $0.actionClass == .read
    }
}

/// The accounts it uses, in the order of its tools, and what every job can read.
private func jobReads(_ job: Job, among accounts: [Connector]) -> JobsLine {
    let names = jobServers(job).map {
        JobsLine([.record(RecordText(jobAccountName($0, among: accounts)))])
    }
    return jobsList(names + [JobsLine("files on this Mac"), JobsLine("the web")])
}

/// The accounts a job uses, each once, in the order of its tools.
func jobServers(_ job: Job) -> [String] {
    var servers: [String] = []
    for server in job.connectorTools.compactMap(serverOfTool) where !servers.contains(server) {
        servers.append(server)
    }
    return servers
}

/// Whether the job has nothing to send with, other than its reply to the owner.
func jobOnlyWritesToYou(_ job: Job) -> Bool {
    switch jobReach(job) {
    case .readsOnly, .writesToYou: true
    case .usesAccounts, .codes: false
    }
}
