// When a macOS notification is raised and when it is taken back. A
// notification stays in the Mac's own list until it is taken back or the owner
// clears it. What it says is in `AlertText.swift`.

import LinkRecords
import Ports
import Words

/// What kind of thing a notification is about.
public enum AlertKind: Sendable, Hashable, CaseIterable {
    /// Something waits for the owner's answer.
    case question
    /// A job's run failed or couldn't finish, its check failed, or a job
    /// waits for an account to be signed in to.
    case jobTrouble
    /// A job's run ended well and left something to read.
    case jobNews
    /// A chat's answer that took long is ready.
    case longAnswer
    /// A check found something to tell the owner.
    case found
    /// The service went into safe mode.
    case safeMode
    /// A key for the stronger confirmation was enrolled or removed.
    case keyChanged

    /// The kind in words, with no name and no text: what a notification says
    /// while the Mac hides the rest, and where nothing better is known.
    public var words: AppWords {
        switch self {
        case .question: "A question is waiting"
        case .jobTrouble: "A job can't do its work"
        case .jobNews: "A job has something to tell you"
        case .longAnswer: "A long answer is ready"
        case .found: "A check found something"
        case .safeMode: "Lamplighter is in safe mode"
        case .keyChanged: "A confirmation key was set up or removed"
        }
    }

    /// Whether the owner's settings have this kind on. The last two have no
    /// switch: they are told as long as this Mac shows notifications at all.
    /// A service that has no such switch turns nothing off.
    public func isOn(in settings: OwnerSettings) -> Bool {
        switch self {
        case .question: settings.tellQuestions ?? true
        case .jobTrouble: settings.tellJobTrouble ?? true
        case .jobNews, .found: settings.tellJobNews ?? true
        case .longAnswer: settings.tellLongAnswers ?? true
        case .safeMode, .keyChanged: true
        }
    }

    /// Whether opening its page is all it asks, so its notification is taken
    /// back there.
    var endsWhenOpened: Bool {
        self == .jobNews || self == .found || self == .longAnswer
    }
}

/// What the notifier is asked to do.
public enum AlertStep: Sendable, Equatable {
    /// Show a notification with this text. A click on it gives the token.
    case show(NotificationText, token: String)
    /// Take back the notification of the token.
    case takeBack(token: String)
}

/// Decides the notifications of the main source. The other sources raise none.
///
/// Nothing is raised before the stream has caught up. What needs the owner
/// when it first catches up in this run of the app was there when the app
/// started, and raises nothing. After that, each thing raises one
/// notification, once for its id. After a reconnect, what arrived while the
/// link was down raises one notification that says how many things there are
/// to look at. A kind the owner turned off raises nothing, and turning it on
/// again raises nothing that came meanwhile.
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
    /// What only asked to be read, and whose page was in front since.
    private var opened: Set<AlertThing> = []
    private var caughtUpBefore = false
    /// Whether the jobs were read before. What their checks had found by then
    /// raises nothing.
    private var knewTheJobs = false
    /// Whether the store was caught up when it was last looked at.
    private var wasCaughtUp = false

    /// Every text the Mac may show while it hides what a notification says.
    nonisolated public static let whenHidden: [AppWords] =
        AlertKind.allCases.map(\.words) + [severalWhenHidden]

    /// Makes the rules, with the ids the tokens are made from.
    public init(ids: any IdSource) {
        self.ids = ids
    }

    /// What to show and take back now that the store, or the place the
    /// window shows in front, changed. `front` is nil when the window is not
    /// the front window. `jobs` is nil until they are read. `wants` says which
    /// kinds the owner has on. It is nil until that is read, and what comes meanwhile
    /// waits for it.
    ///
    /// A finding is looked for among the jobs and not in its chat, since it waits
    /// there while the chat is busy, which can be for long.
    public func look(
        at store: Store, jobs: [Job]?, front: Route?,
        wants: ((AlertKind) -> Bool)? = { _ in true }
    ) -> [AlertStep] {
        // What is held while the stream catches up is not yet what is so, so
        // nothing is raised or taken back from it.
        guard store.caughtUp else {
            wasCaughtUp = false
            return []
        }
        let found = findings(in: jobs ?? [])
        if jobs != nil, !knewTheJobs {
            knewTheJobs = true
            handled.formUnion(found)
        }
        let all = Set(alertThings(in: store, seenNotices: seenNotices) + found)
        opened.formUnion(all.filter { $0.kind.endsWhenOpened && $0.place.page == front })
        opened.formIntersection(all)
        let now = all.subtracting(opened)
        guard caughtUpBefore else {
            caughtUpBefore = true
            wasCaughtUp = true
            handled.formUnion(now)
            return []
        }
        guard let wants else { return [] }
        defer { wasCaughtUp = true }
        let fresh = now.subtracting(handled)
        handled.formUnion(fresh)
        let raised = fresh.filter { $0.place.page != front && wants($0.kind) }
        return takeBacks(now: now)
            + shows(
                of: raised, in: store, jobs: jobs ?? [], afterReconnect: !wasCaughtUp)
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

    /// A notification is taken back once every thing it is about has ended.
    private func takeBacks(now: Set<AlertThing>) -> [AlertStep] {
        let ended = shown.filter { $0.value.isDisjoint(with: now) }.keys.sorted()
        for token in ended {
            shown[token] = nil
        }
        return ended.map { .takeBack(token: $0) }
    }

    private func shows(
        of raised: Set<AlertThing>, in store: Store, jobs: [Job], afterReconnect: Bool
    ) -> [AlertStep] {
        let things = raised.sorted(by: AlertThing.inOrder)
        if afterReconnect, things.count > 1 {
            return [show(alertText(ofSeveral: things, in: store), about: raised, at: .home)]
        }
        return things.map {
            show(alertText(of: $0, in: store, jobs: jobs), about: [$0], at: $0.place.page)
        }
    }

    private func show(_ text: NotificationText, about things: Set<AlertThing>, at place: Route)
        -> AlertStep
    {
        let token = ids.newId()
        shown[token] = things
        places[token] = place
        return .show(text, token: token)
    }
}
