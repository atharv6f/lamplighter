// The menu bar's panel, drawn from the main store and reading nothing of its
// own: the first two things that need the owner, each a link into the main
// window and never answered here; the sessions at work, each with "Stop";
// the switches that pause everything and keep work here; and the foot, the state's word with the next job and
// no spend.

import Foundation
import LinkRecords
import Words

/// What the panel draws.
public struct PanelState: Sendable, Equatable {
    /// How many things need the owner today.
    public let needsYouCount: Int
    /// The first two of them, those that close soonest first.
    public let needsYou: [PanelNeed]
    /// "and 6 more", when there are more than two.
    public let more: AppWords?
    /// The sessions at work.
    public let working: [PanelWorking]
    /// The switch that pauses everything.
    public let pause: PauseShown
    /// Whether all work is kept on this Mac, as the status says.
    public let keepHere: Bool
    /// The foot: "Running. Next: release-watch at 3:00 PM".
    public let foot: PanelFoot
}

/// The panel's foot: the state's word, and the next job.
public struct PanelFoot: Sendable, Equatable {
    /// The lamp table's line, with no spend: "Running".
    public let word: AppWords
    /// The lamp's light, which the foot draws as a plain dot.
    public let light: LampLight
    /// The next job, while the service lists jobs, has one and isn't paused.
    public let next: PanelNextJob?
}

/// The job that runs next: its name and when.
public struct PanelNextJob: Sendable, Equatable {
    /// Its name, as the jobs file gives it.
    public let job: RecordText
    /// "3:00 PM".
    public let at: AppWords
}

/// A thing that needs the owner, as a link: a press opens the main window at
/// it. The panel holds no answer for it, whatever it asks.
public struct PanelNeed: Sendable, Equatable {
    /// What it is, in the service's words.
    public let line: MarkedText
    /// The chat it is in, when it is in one.
    public let chat: SideChatName?
    /// "Closes at 2:38 PM", for a question.
    public let closes: AppWords?
    /// Where a press opens the main window.
    public let opens: Route
}

/// A session at work.
public struct PanelWorking: Sendable, Equatable {
    /// The session, which keeps its row, and its "Stop", its own while the
    /// list changes around it.
    public let session: SessionId
    /// Its job's name, or its chat's.
    public let name: PanelWorkName
    /// "Step 3, began at 2:02 PM".
    public let line: AppWords
    /// What "Stop" sends: the run that is drawn. Nil while the store holds
    /// no run for it, so there is no "Stop" to press.
    public let stop: SessionStopParams?
}

/// The name of a session at work.
public enum PanelWorkName: Sendable, Equatable {
    /// A chat, by its name in the side menu.
    case chat(SideChatName)
    /// A job's run, by the job's name.
    case job(RecordText)
}

/// How many things that need the owner the panel lists by name.
private let needsShown = 2

/// The panel, from the main store and the watcher's state, with times said
/// from now in the owner's zone. The foot shows no spend, so whether only
/// the model on this Mac does the work does not change it.
@MainActor public func panelState(
    _ store: Store, state: WatcherState, now: Date, zone: DrawingZone
) -> PanelState {
    let status = store.status
    let entries = soonestFirst(
        activityToday(store.attention, now: now, zone: zone), asking: status?.asking ?? [])
    return PanelState(
        needsYouCount: entries.count,
        needsYou: entries.prefix(needsShown).map {
            panelNeed($0, store: store, asking: status?.asking ?? [], now: now, zone: zone)
        },
        more: entries.count > needsShown
            ? "and " + countWords(entries.count - needsShown) + " more" : nil,
        working: (status?.working ?? []).map {
            panelWorking($0, store: store, now: now, zone: zone)
        },
        pause: pauseShown(state, status: status, facts: store.facts, now: now, zone: zone),
        keepHere: status?.keepHere ?? false,
        foot: foot(
            state, status: status, listsJobs: store.facts?.offers("jobs") == true, zone: zone))
}

/// The questions with a closing time first, soonest first; then the rest in
/// the service's order.
private func soonestFirst(_ entries: [AttentionEntry], asking: [Asking]) -> [AttentionEntry] {
    let closing = entries.compactMap { entry in
        closesAt(entry, asking: asking).map { (entry: entry, at: $0) }
    }
    // Sorted by time and then by id, so two closing together keep one order.
    let timed = closing.sorted { ($0.at, $0.entry.id) < ($1.at, $1.entry.id) }.map(\.entry)
    return timed + entries.filter { closesAt($0, asking: asking) == nil }
}

/// When a question closes, from the status's list of questions asking.
private func closesAt(_ entry: AttentionEntry, asking: [Asking]) -> Time? {
    guard let question = entry.question else { return nil }
    return asking.first { $0.question == question }?.closesAt
}

@MainActor private func panelNeed(
    _ entry: AttentionEntry, store: Store, asking: [Asking], now: Date, zone: DrawingZone
) -> PanelNeed {
    PanelNeed(
        line: entry.line, chat: entry.session.flatMap { store.sessions[$0] }.map(chatName),
        closes: closesAt(entry, asking: asking).map {
            "Closes at " + StatusTimes.short($0.date, now: now, zone: zone)
        },
        opens: route(of: entry))
}

/// The page a thing that needs the owner is on: its chat, its job, its
/// connection's place, or the list of all of them.
private func route(of entry: AttentionEntry) -> Route {
    if let session = entry.session { return .chat(session) }
    if let job = entry.job { return .job(job) }
    return entry.connector == nil ? .activity : .connections
}

@MainActor private func panelWorking(
    _ working: Working, store: Store, now: Date, zone: DrawingZone
) -> PanelWorking {
    let session = store.sessions[working.session]
    let name: PanelWorkName =
        if let job = working.job {
            .job(RecordText(job.job.rawValue))
        } else {
            .chat(session.map(chatName) ?? .unnamed)
        }
    return PanelWorking(
        session: working.session, name: name,
        line: "Step " + countWords(working.step) + ", began at "
            + StatusTimes.short(working.since.date, now: now, zone: zone),
        stop: session?.run.map { SessionStopParams(session: working.session, run: $0) })
}

/// The state's word from the lamp's table, without the day's spend, which
/// the panel does not show, then the next job while the service lists jobs
/// and runs them.
private func foot(_ state: WatcherState, status: Status?, listsJobs: Bool, zone: DrawingZone)
    -> PanelFoot
{
    let lamp = lamp(state, LampFacts(status: status, onlyThisMac: true, zone: zone))
    // While everything is paused no job runs at its time.
    guard listsJobs, status?.pausedSince == nil,
        let next = status?.nextJobs.min(by: { $0.at < $1.at })
    else {
        return PanelFoot(word: lamp.line, light: lamp.light, next: nil)
    }
    return PanelFoot(
        word: lamp.line, light: lamp.light,
        next: PanelNextJob(
            job: RecordText(next.job.job.rawValue), at: clockTime(next.at.date, in: zone)))
}
