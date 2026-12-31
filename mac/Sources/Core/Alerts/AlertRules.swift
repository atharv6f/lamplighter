// When a macOS notification is raised and when it is taken back. A
// notification stays in the Mac's own list until it is taken back or the owner
// clears it, so it says only what kind of thing needs the owner.

import LinkRecords
import Ports
import Words

/// What kind of thing a notification is about. Its words are all it says.
public enum AlertKind: Sendable, Hashable, CaseIterable {
    /// A question opened.
    case question
    /// A job's run failed, or its check did.
    case failedJobRun
    /// A check found something to tell the owner.
    case found
    /// The service went into safe mode.
    case safeMode
    /// A key for the stronger confirmation was enrolled or removed.
    case keyChanged

    /// The notification's words: the kind only, with no name and no text.
    public var title: AppWords {
        switch self {
        case .question: "A question is waiting"
        case .failedJobRun: "A job's run failed"
        case .found: "A check found something"
        case .safeMode: "Lamplighter is in safe mode"
        case .keyChanged: "A confirmation key was set up or removed"
        }
    }
}

/// What the notifier is asked to do.
public enum AlertStep: Sendable, Equatable {
    /// Show a notification with these words. A click on it gives the token.
    case show(title: AppWords, token: String)
    /// Take back the notification of the token.
    case takeBack(token: String)
}

/// Decides the notifications of the main source. The other sources raise none.
///
/// Nothing is raised before the stream has caught up. What needs the owner
/// when it first catches up in this run of the app was there when the app
/// started, and raises nothing. After that, each thing raises one
/// notification, once for its id. After a reconnect, what arrived while the
/// link was down raises one notification that says how many things need the
/// owner.
@MainActor public final class AlertRules {
    private let ids: any IdSource
    /// Every thing already raised, or passed over, in this run of the app.
    private var handled: Set<AlertThing> = []
    /// The notifications shown, by token, with the things each is about.
    private var shown: [String: Set<AlertThing>] = [:]
    /// Where a click on each token opens the window.
    private var places: [String: Route] = [:]
    /// The key notices the owner has seen.
    private var seenNotices: Set<ItemId> = []
    /// What the checks found that the owner has seen in its chat.
    private var seenFindings: Set<String> = []
    private var caughtUpBefore = false
    /// Whether the jobs were read before. What their checks had found by then
    /// raises nothing.
    private var knewTheJobs = false
    /// Whether the store was caught up when it was last looked at.
    private var wasCaughtUp = false

    /// Makes the rules, with the ids the tokens are made from.
    public init(ids: any IdSource) {
        self.ids = ids
    }

    /// What to show and take back now that the store, or the place the
    /// window shows in front, changed. `front` is nil when the window is not
    /// the front window. `jobs` is nil until they are read.
    ///
    /// A finding is looked for among the jobs and not in its chat, since it waits
    /// there while the chat is busy, which can be for long.
    public func look(at store: Store, jobs: [Job]?, front: Route?) -> [AlertStep] {
        // What is held while the stream catches up is not yet what is so, so
        // nothing is raised or taken back from it.
        guard store.caughtUp else {
            wasCaughtUp = false
            return []
        }
        let found = findings(jobs ?? [])
        seenFindings.formUnion(found.filter { $0.place == front }.map(\.id))
        if jobs != nil, !knewTheJobs {
            knewTheJobs = true
            handled.formUnion(found)
        }
        let unseen = found.filter { !seenFindings.contains($0.id) }
        let now = Set(alertThings(in: store) + unseen)
        defer { wasCaughtUp = true }
        guard caughtUpBefore else {
            caughtUpBefore = true
            handled.formUnion(now)
            return []
        }
        let fresh = now.subtracting(handled)
        handled.formUnion(fresh)
        let raised = fresh.filter { $0.place != front }
        return takeBacks(now: now) + shows(of: raised, afterReconnect: !wasCaughtUp)
    }

    /// The owner saw the notice that a key was enrolled or removed. Its
    /// notification is taken back at the next look.
    public func noticeSeen(_ id: ItemId) {
        seenNotices.insert(id)
    }

    /// Where a click on the notification of the token opens the window. A
    /// token this run did not make, such as one from an earlier run, opens
    /// the home screen.
    public func place(ofClicked token: String) -> Route {
        places[token] ?? .home
    }

    /// What the checks found, each with the chat it is told in.
    private func findings(_ jobs: [Job]) -> [AlertThing] {
        jobs.flatMap { job in
            (job.watch?.found ?? []).compactMap { finding in
                job.fromChat.map { AlertThing(kind: .found, id: finding.id, place: .chat($0)) }
            }
        }
    }

    /// The things in the store that need the owner now.
    private func alertThings(in store: Store) -> [AlertThing] {
        var things = store.openQuestions.values.map {
            AlertThing(kind: .question, id: $0.id.rawValue, place: .chat($0.session))
        }
        for run in store.runs.values where !run.seen && run.failed {
            if let job = run.job {
                things.append(
                    AlertThing(kind: .failedJobRun, id: run.id.rawValue, place: .job(job.job)))
            }
        }
        if let status = store.status, status.state == .safeMode {
            // Each time safe mode begins is a new thing, named by when.
            let since = status.safeMode?.since.text ?? ""
            things.append(AlertThing(kind: .safeMode, id: since, place: .status))
        }
        for notice in store.notices.values where !seenNotices.contains(notice.id) {
            if notice.noticeKind == .keyEnrolled || notice.noticeKind == .keyRemoved {
                things.append(
                    AlertThing(kind: .keyChanged, id: notice.id.rawValue, place: .status))
            }
        }
        return things
    }

    /// A notification is taken back once every thing it is about has ended.
    private func takeBacks(now: Set<AlertThing>) -> [AlertStep] {
        let ended = shown.filter { $0.value.isDisjoint(with: now) }.keys.sorted()
        for token in ended {
            shown[token] = nil
        }
        return ended.map { .takeBack(token: $0) }
    }

    private func shows(of raised: Set<AlertThing>, afterReconnect: Bool) -> [AlertStep] {
        if afterReconnect, raised.count > 1 {
            return [show(countWords(raised.count) + " things need you", about: raised, at: .home)]
        }
        return raised.sorted(by: AlertThing.inOrder).map {
            show($0.kind.title, about: [$0], at: $0.place)
        }
    }

    private func show(_ title: AppWords, about things: Set<AlertThing>, at place: Route)
        -> AlertStep
    {
        let token = ids.newId()
        shown[token] = things
        places[token] = place
        return .show(title: title, token: token)
    }
}

/// One thing a notification can be about: its kind, its id, and where a click
/// opens the window.
private struct AlertThing: Hashable {
    let kind: AlertKind
    let id: String
    let place: Route

    /// An order for things found together, so the same arrivals always raise
    /// the same notifications in the same order.
    static func inOrder(_ left: AlertThing, _ right: AlertThing) -> Bool {
        let leftKind = AlertKind.allCases.firstIndex(of: left.kind) ?? 0
        let rightKind = AlertKind.allCases.firstIndex(of: right.kind) ?? 0
        return (leftKind, left.id) < (rightKind, right.id)
    }
}

extension Run {
    /// Whether it ended as failed, or its check failed: what the service
    /// counts as a failed run. Both are known only once it ended.
    fileprivate var failed: Bool {
        reason == .failed || verdict?.outcome == .fail
    }
}
