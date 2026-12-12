// Where one shell of the window is: the top route the side menu picked, and
// the pages opened from it, which the canvas's "Back" links walk back
// through. Each shell keeps its own, so leaving the trial copy shows the
// owner's own shell where it was, and closing the window keeps it for the
// next time the window opens.

import LinkRecords
import Observation

/// One shell's place in the window.
@MainActor @Observable public final class Navigation {
    /// The top route first, then each page opened from it in turn.
    public private(set) var trail: [Route]
    /// Whether the last move was out of a chat the service deleted, so the
    /// page says so.
    public private(set) var leftADeletedChat = false

    /// A shell at its top route.
    public init(top: Route = .home) {
        trail = [top]
    }

    /// The route shown now.
    public var current: Route {
        trail[trail.count - 1]
    }

    /// Whether a "Back" link has somewhere to go.
    public var canGoBack: Bool {
        trail.count > 1
    }

    /// Shows a top route, as the side menu picks one, and forgets the pages
    /// opened before.
    public func openTop(_ route: Route) {
        trail = [route]
        leftADeletedChat = false
    }

    /// Opens a page from the one shown, so "Back" comes back to it.
    public func open(_ route: Route) {
        trail.append(route)
        leftADeletedChat = false
    }

    /// Goes back to the page this one was opened from.
    public func back() {
        guard canGoBack else { return }
        trail.removeLast()
        leftADeletedChat = false
    }

    /// The service deleted a session. If any page of the trail shows it, the
    /// shell goes home and says so; the pages before it showed what led
    /// there, and "Back" would lead into it again.
    public func sessionDeleted(_ session: SessionId) {
        guard trail.contains(where: { $0.session == session }) else { return }
        trail = [.home]
        leftADeletedChat = true
    }
}

extension Route {
    /// The session a route shows, if it shows one.
    var session: SessionId? {
        switch self {
        case .chat(let session), .runStep(let session, _, _), .runChanges(let session, _),
            .runDetails(let session, _), .undoPlan(let session, _):
            session
        default: nil
        }
    }
}
