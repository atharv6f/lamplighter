// Where one shell of the window is: the top route the side menu picked, and
// the pages opened from it, which the canvas's "Back" links walk back
// through. Each shell keeps its own, so leaving the trial copy shows the
// owner's own shell where it was, and closing the window keeps it for the
// next time the window opens.

import LinkRecords
import Observation
import Words

/// One shell's place in the window.
@MainActor @Observable public final class Navigation {
    /// The top route first, then each page opened from it in turn.
    public private(set) var trail: [Route]
    /// Whether the last move was out of a chat the service deleted, so the
    /// page says so.
    public private(set) var leftADeletedChat = false
    /// Counts every move, also one to the route already shown, such as
    /// "New chat" pressed on the home page. A page that must start afresh
    /// when the owner picks it again is drawn anew when this changes.
    public private(set) var moves = 0
    /// The start of another kind the home page opens with, by its area's
    /// name, until the home page takes it.
    @ObservationIgnored private var homeStart: String?
    /// What the home page's message box opens with, until the home page
    /// takes it.
    @ObservationIgnored private var homeDraft = ""
    /// The top route a start of another kind was opened from, such as
    /// "Skills" for "New skill", while that start stays chosen. Nil once the
    /// owner moves, or goes back to a plain chat.
    private var startedFrom: Route?
    /// The trail the settings were opened over, for the way out of them.
    @ObservationIgnored private var beforeSettings: [Route]?

    /// A shell at its top route.
    public init(top: Route = .home) {
        trail = [top]
    }

    /// The route shown now.
    public var current: Route {
        trail[trail.count - 1]
    }

    /// The route whose row the side menu lights: the page the owner came
    /// from while the home page holds a start of that page's kind, since
    /// "New chat" is not what they pressed; else the route shown.
    public var lightsAs: Route {
        startedFrom ?? current
    }

    /// Whether a "Back" link has somewhere to go.
    public var canGoBack: Bool {
        trail.count > 1
    }

    /// The settings page the page shown was opened from, when the page
    /// shown is not one of the settings, as "Keep all work on this Mac" is
    /// opened from Privacy. The settings' own side menu stays, and "Back"
    /// names that page. Nil otherwise.
    public var settingsOpenedFrom: SettingsPage? {
        guard trail.count > 1, case .settings(let page) = trail[trail.count - 2] else {
            return nil
        }
        if case .settings = current { return nil }
        return page
    }

    /// Shows a top route, as the side menu picks one, and forgets the pages
    /// opened before.
    public func openTop(_ route: Route) {
        rememberTheWayOut(to: route)
        trail = [route]
        moved()
    }

    /// Shows the home page as a top route with a start of another kind
    /// already chosen in its composer, as "New skill" on Skills does.
    public func openHome(choosing start: String) {
        let from = trail[0]
        openTop(.home)
        homeStart = start
        startedFrom = from
    }

    /// Shows the home page as a top route with these words in its message
    /// box, for the owner to change or send.
    public func openHome(writing draft: AppWords) {
        openTop(.home)
        homeDraft = draft.text
    }

    /// Opens a page from the one shown, so "Back" comes back to it.
    public func open(_ route: Route) {
        rememberTheWayOut(to: route)
        trail.append(route)
        moved()
    }

    /// Goes back to the page this one was opened from.
    public func back() {
        guard canGoBack else { return }
        trail.removeLast()
        moved()
    }

    /// Leaves the settings for the page they were opened over, such as a
    /// chat, whichever of their pages the owner went through since.
    public func leaveSettings() {
        trail = beforeSettings ?? [.home]
        beforeSettings = nil
        moved()
    }

    /// Holds the trail when the owner goes into the settings. A page of the
    /// settings, or one opened from them, is inside them already.
    private func rememberTheWayOut(to route: Route) {
        guard case .settings = route, !trail.contains(where: \.isSettings) else { return }
        beforeSettings = trail
    }

    /// The start the home page was opened with, given once: the home page
    /// drawn after the next move starts plain.
    func takeHomeStart() -> String? {
        defer { homeStart = nil }
        return homeStart
    }

    /// The words the home page was opened with, given once.
    func takeHomeDraft() -> String {
        defer { homeDraft = "" }
        return homeDraft
    }

    /// The home page went back to a plain chat, so "New chat" lights.
    func startedPlain() {
        startedFrom = nil
    }

    private func moved() {
        leftADeletedChat = false
        homeStart = nil
        homeDraft = ""
        startedFrom = nil
        moves += 1
    }

    /// The service deleted a session. If any page of the trail shows it, the
    /// shell goes home and says so; the pages before it showed what led
    /// there, and "Back" would lead into it again.
    public func sessionDeleted(_ session: SessionId) {
        if beforeSettings?.contains(where: { $0.session == session }) == true {
            beforeSettings = nil
        }
        guard trail.contains(where: { $0.session == session }) else { return }
        trail = [.home]
        moved()
        leftADeletedChat = true
    }
}

extension Route {
    /// The session a route shows, if it shows one.
    var session: SessionId? {
        switch self {
        case .chat(let session), .chatAround(let session, _, _), .runStep(let session, _, _),
            .runChanges(let session, _),
            .runDetails(let session, _), .undoPlan(let session, _):
            session
        default: nil
        }
    }

    /// Whether the route is a page of the settings.
    fileprivate var isSettings: Bool {
        if case .settings = self { return true }
        return false
    }

    /// Whether the route is one of the set-up pages, which the window draws
    /// whole, with no side menu or bands.
    public var isSetUpPage: Bool {
        if case .setUp = self { return true }
        return false
    }
}
