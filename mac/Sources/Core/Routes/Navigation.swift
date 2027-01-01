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
    /// Whether the search is open, over the page shown. It is no page of the
    /// trail: closing it shows the page as it was, and what is opened from it
    /// takes its place.
    public private(set) var isSearching = false
    /// Counts every move, also one to the route already shown, such as
    /// "New chat" pressed on the home page. A page that must start afresh
    /// when the owner picks it again is drawn anew when this changes.
    public private(set) var moves = 0
    /// Whether what stands beside a chat has the whole window, without the chat
    /// and the side menu. Any other page opens with both.
    public private(set) var fillsWindow = false
    /// The start of another kind the home page opens with, by its area's
    /// name, until the home page takes it.
    @ObservationIgnored private var homeStart: String?
    /// What the home page's message box opens with, until the home page
    /// takes it.
    @ObservationIgnored private var homeDraft = ""
    /// What the first message of the home page links from the start, until the
    /// home page takes it.
    @ObservationIgnored private var homeLink: DraftLink?
    /// The trail the settings were opened over, for the way out of them.
    @ObservationIgnored private var beforeSettings: [Route]?

    /// A shell at its top route.
    public init(top: Route = .home) {
        isSearching = top == .search
        trail = [top == .search ? .home : top]
    }

    /// The route shown now.
    public var current: Route {
        trail[trail.count - 1]
    }

    /// Whether a "Back" link has somewhere to go.
    public var canGoBack: Bool {
        trail.count > 1
    }

    /// Whether the page shown is a step of the set-up, or was opened from one,
    /// as an account's page is from the step that connects apps.
    public var isInSetUp: Bool {
        trail.contains(where: \.isSetUpPage)
    }

    /// The settings page the page shown was opened from, when the page
    /// shown is not one of the settings, as "Work offline" is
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
    /// opened before. The search opens over the page shown.
    public func openTop(_ route: Route) {
        if route == .search {
            isSearching = true
            return
        }
        rememberTheWayOut(to: route)
        trail = [route]
        moved()
    }

    /// Shows the home page as a top route with a start of another kind
    /// already chosen in its composer, as a picture of that start does.
    public func openHome(choosing start: String) {
        openTop(.home)
        homeStart = start
    }

    /// Shows the home page as a top route with these words in its message
    /// box, for the owner to change or send.
    public func openHome(writing draft: AppWords) {
        openTop(.home)
        homeDraft = draft.text
    }

    /// Shows the home page as a top route with this linked in its first
    /// message. What the owner had written there stays.
    public func openHome(linking thing: LinkChoice) {
        openTop(.home)
        homeLink = DraftLink(thing)
    }

    /// The same, with words about it for the owner to change or send.
    public func openHome(linking thing: LinkChoice, writing draft: AppWords) {
        openHome(linking: thing)
        homeDraft = draft.text
    }

    /// Opens a page from the one shown, so "Back" comes back to it. What the
    /// search finds is no page of the settings it was opened over, so it is
    /// opened from the page under those.
    public func open(_ route: Route) {
        if isSearching, !route.isSettings, trail.contains(where: \.isSettings) {
            trail = beforeSettings ?? [.home]
            beforeSettings = nil
        }
        rememberTheWayOut(to: route)
        trail.append(route)
        moved()
    }

    /// Closes the search, which leaves the page under it as it was.
    public func closeSearch() {
        isSearching = false
    }

    /// Shows a page in place of the one shown, which has done its work, so
    /// "Back" doesn't come back to it.
    public func openInstead(_ route: Route) {
        trail[trail.count - 1] = route
        moved()
    }

    /// Gives what stands beside the chat the whole window.
    public func fillWindow() { fillsWindow = true }

    /// Brings the chat back, and the side menu.
    public func showChat() { fillsWindow = false }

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

    /// What the home page was opened to link, given once.
    func takeHomeLink() -> DraftLink? {
        defer { homeLink = nil }
        return homeLink
    }

    private func moved() {
        leftADeletedChat = false
        homeStart = nil
        homeDraft = ""
        homeLink = nil
        fillsWindow = false
        moves += 1
        isSearching = false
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

    /// The service deleted something. If the page shown is its own, the shell
    /// shows the page that listed it, and "Back" leads to nothing that is
    /// gone. A chat's own deletion comes with the service's changes, as one
    /// from the phone does, through `sessionDeleted`.
    public func deleted(_ thing: Deletable) {
        switch (thing, current) {
        case (.job(let gone), .job(let shown, result: _)) where shown == gone: openTop(.jobs)
        case (.job(let gone), .jobHow(let shown)) where shown == gone: openTop(.jobs)
        case (.skill(let gone), .skill(let shown)) where shown == gone: openTop(.skills)
        case (.folder(let gone, chats: _), .folder(let shown)) where shown == gone: openTop(.home)
        case (.artifact(let gone, _), .artifact(let session, let shown)) where shown == gone:
            closeChatPanel(of: session)
        default: break
        }
    }
}

extension Route {
    /// The session a route shows, if it shows one.
    public var session: SessionId? {
        switch self {
        case .chat(let session), .chatAround(let session, _, _), .chatDetails(let session),
            .runStep(let session, _, _),
            .runChanges(let session, _),
            .runDetails(let session, _), .undoPlan(let session, _),
            .artifact(let session, _):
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

    /// Whether the route is a stop of the tour, which the window draws whole.
    public var isTour: Bool {
        if case .tour = self { return true }
        return false
    }
}
