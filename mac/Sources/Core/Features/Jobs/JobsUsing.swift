// Which jobs use a skill or an account, for that one's own page and for the
// question before it is removed. The app works it out from the jobs it has
// read, since each names its skill and its accounts' tools: nothing is asked of
// the service or a model, and nothing can fall out of step with the jobs.

import LinkRecords
import Words

/// A job that uses a skill or an account, whose name opens it.
public struct JobsUser: Sendable, Equatable, Identifiable {
    /// The job.
    public let id: JobId
    /// Its name, in words.
    public let name: RecordText
}

/// The jobs that work by the skill, in the service's order. None until the jobs
/// are read, so the page draws its row only once it has something to say.
public func jobsUsing(skill: SkillName, in jobs: ReadState<JobListReturns>) -> [JobsUser] {
    jobsUsers(in: jobs) { $0.skill == skill }
}

/// The jobs that may use a tool of the account, in the service's order.
public func jobsUsing(account server: String, in jobs: ReadState<JobListReturns>) -> [JobsUser] {
    jobsUsers(in: jobs) { $0.connectorTools.contains { serverOfTool($0) == server } }
}

/// How many things a question names before it counts the rest.
private let namedMost = 3

/// What to say before the skill is removed: which jobs won't run without it,
/// or that the jobs aren't read. Nil when they are and none works by it.
public func jobsStopWithout(skill: SkillName, in jobs: ReadState<JobListReturns>) -> JobsLine? {
    jobsStop(jobsUsing(skill: skill, in: jobs), in: jobs)
}

/// The same before the account is disconnected.
public func jobsStopWithout(account server: String, in jobs: ReadState<JobListReturns>)
    -> JobsLine?
{
    jobsStop(jobsUsing(account: server, in: jobs), in: jobs)
}

/// "The job Mail sort uses it and won't run without it."
private func jobsStop(_ users: [JobsUser], in jobs: ReadState<JobListReturns>) -> JobsLine? {
    // An unread list looks like one with no users, and saying nothing then
    // would let the owner stop a job without knowing.
    switch jobs {
    case .notAsked, .loading:
        return JobsLine("Checking which jobs use it.")
    case .loaded:
        break
    case .failed:
        return JobsLine("Your jobs couldn't be read, so check that none of them uses it.")
    }
    guard users.count > 1 else {
        return users.first.map {
            JobsLine("The job ") + JobsLine([.record($0.name)])
                + " uses it and won't run without it."
        }
    }
    return JobsLine("The jobs ") + namesInALine(users.map(\.name))
        + " use it and won't run without it."
}

/// "Mail sort, Morning news, Bills and 2 more": the first few names, and how
/// many more there are.
func namesInALine(_ names: [RecordText], quoted: Bool = false) -> JobsLine {
    var named = names.prefix(namedMost).map {
        JobsLine(quoted ? [.words("“"), .record($0), .words("”")] : [.record($0)])
    }
    let rest = names.count - named.count
    if rest > 0 { named.append(JobsLine(countWords(rest) + " more")) }
    return jobsList(named)
}

private func jobsUsers(
    in jobs: ReadState<JobListReturns>, where uses: (Job) -> Bool
) -> [JobsUser] {
    guard case .loaded(let list) = jobs else { return [] }
    return list.jobs.filter(uses).map { JobsUser(id: $0.id, name: jobsName($0.id)) }
}
