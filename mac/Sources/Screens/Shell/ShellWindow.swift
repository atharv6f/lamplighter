// The window's shell: the side menu at the left, and at the right the bands
// over the page the router draws, all from one frame of facts. A set-up page,
// and the menu bar's panel, is drawn over the whole window, with no side menu
// or bands. Every address a view inside it asks to open is thrown away.

import Core
import Design
import LinkRecords
import SwiftUI

/// Every area's route lines, view lines and part views, gathered. Each area
/// adds its own lines to its own files, and a route with none says it needs
/// a newer Lamplighter.
enum ShellLines {
    /// The route lines and part lines the gate reads.
    static let routes = areaLines
    /// The view of each route this build draws.
    @MainActor static let views: [ViewLine] =
        [HomeView.line] + ChatViews.lines + QuestionsViews.lines + ChatsInOrderViews.lines
        + LookingBackViews.lines + JobsViews.lines + MemoryViews.lines
        + ConnectionsViews.lines
        + SkillsViews.lines + SettingsViews.lines + StatusViews.lines + SetUpViews.lines
        + MenuBarViews.lines + DeveloperViews.lines + SignedConfirmationViews.lines
    /// The view of each part this build draws.
    @MainActor static let partViews: [PartViewLine] =
        ChatViews.parts + QuestionsViews.parts + ChatsInOrderViews.parts
        + JobsViews.parts + MemoryViews.parts + ConnectionsViews.parts + SkillsViews.parts
        + SettingsViews.parts + StatusViews.parts + SetUpViews.parts + MenuBarViews.parts
        + DeveloperViews.parts + SignedConfirmationViews.parts + LinksViews.parts
    /// The body of each field of a question this build draws on its card.
    /// An area that draws one adds its lines here.
    @MainActor static let cardBodies: [CardBodyLine] =
        QuestionsViews.cardBodies + JobsViews.cardBodies + SkillsViews.cardBodies
}

/// The main window's shell.
public struct ShellWindow: View {
    let frame: ShellFrame
    let showsDeveloper: Bool
    let actions: BandActions
    /// The lines the gate reads, and the views of routes and of parts.
    let lines: RouteLines
    let views: [ViewLine]
    let partViews: [PartViewLine]
    /// The routes that count as built: those this build has a view line
    /// for, or, in a picture, every route.
    let built: Set<RouteName>
    /// Whether the set-up's street is drawn as it ends, as a picture shows it.
    let streetStandsStill: Bool
    /// The open chat, when it needed nothing as it was opened. It keeps its
    /// row among the chats if it asks something, so the list does not jump
    /// under the owner who reads it.
    @State private var keepsItsRow: SessionId?
    /// Whether a sheet covers the page, so no card under it waits for a finger.
    @State private var isUnderASheet = false

    /// The shell, drawn from the frame. `showsDeveloper` is the app's own
    /// switch for the developer's place. `startService` runs `service_start`
    /// from the reader's band, `backToMine` leaves the trial copy (nil where
    /// there is no shell of the owner's to go back to), and `tryAgain` tries
    /// the owner's service again at once.
    public init(
        frame: ShellFrame, showsDeveloper: Bool,
        startService: @escaping @MainActor () -> Void,
        backToMine: (@MainActor () -> Void)?,
        tryAgain: @escaping @MainActor () -> Void
    ) {
        self.frame = frame
        self.showsDeveloper = showsDeveloper
        actions = BandActions(
            startService: startService, backToMine: backToMine, tryAgain: tryAgain)
        lines = ShellLines.routes
        views = ShellLines.views
        partViews = ShellLines.partViews
        built = Set(ShellLines.views.map(\.route))
        streetStandsStill = false
    }

    /// The shell as a saved picture draws it, with the lines and views
    /// given: every route counts as built, so the picture does not change
    /// on the day another area's views merge, and its controls do nothing.
    /// The developer's place shows when the fixture's `local` says so.
    init(
        picturing frame: ShellFrame, lines: RouteLines, views: [ViewLine],
        partViews: [PartViewLine]
    ) {
        self.frame = frame
        showsDeveloper = frame.local["shell.shows_developer"] == .bool(true)
        actions = BandActions(startService: {}, backToMine: {}, tryAgain: {})
        self.lines = lines
        self.views = views
        self.partViews = partViews
        built = Set(RouteName.allCases)
        streetStandsStill = true
    }

    /// The shell as a saved picture draws it, with this build's lines.
    public static func picture(of frame: ShellFrame) -> ShellWindow {
        ShellWindow(
            picturing: frame, lines: ShellLines.routes, views: ShellLines.views,
            partViews: ShellLines.partViews)
    }

    /// The side menu, then the bands over the routed page; or a page drawn
    /// alone.
    public var body: some View {
        Group {
            if drawsPageAlone {
                page.frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                shell
            }
        }
        .windowSheet(search) { $0 }
        // Asked for where it can't be drawn, it would open by itself later,
        // over whatever the owner is doing then.
        .onChange(of: frame.navigation.isSearching && search == nil) { _, hasNoPlace in
            if hasNoPlace { frame.navigation.closeSearch() }
        }
        .windowSheet(context.deletionAsked) { context.question($0) }
        .environment(\.isUnderASheet, isUnderASheet)
        .environment(\.streetStandsStill, streetStandsStill)
        .overlayPreferenceValue(WindowSheetKey.self) { sheet in
            sheet?.view
                .onAppear { isUnderASheet = true }
                .onDisappear { isUnderASheet = false }
        }
        .onChange(of: frame.navigation.current, initial: true) { old, new in
            guard old.session != new.session || keepsItsRow == nil else { return }
            keepsItsRow = chatThatKeepsItsRow(
                new, store: frame.main.store, now: frame.now())
        }
        .onChange(of: frame.navigation.current) {
            context.leaveRenames(listsChats: settingsPage == nil && !drawsPageAlone)
        }
        .onChange(of: ObjectIdentifier(frame.source)) { context.leaveOtherSourcesRenames() }
        // The window closed.
        .onDisappear { context.leaveRenames(listsChats: false) }
        .deadLinks()
        .environment(\.webPageOpener, frame.services.opener.map(WebPageOpener.init))
        .environment(\.accountPictures, frame.services.icons.map(AccountPictures.init))
        .environment(\.filePreviews, frame.services.copies.map(FilePreviews.init))
    }

    /// The search, over the page, while it is open and the gate opens it.
    private var search: AnyView? {
        guard frame.navigation.isSearching, !drawsPageAlone,
            let (line, parts) = Router.drawing(
                .search, lines: lines, views: views, offered: offered, built: built)
        else { return nil }
        return line.draw(.search, parts, context)
    }

    /// Whether the page fills the window with no side menu or bands: a
    /// set-up page, a stop of the tour, or the menu bar's panel, which has no side menu where
    /// the owner sees it. A window shows the panel's route only from a
    /// fixture, for a picture or the trial copy, so it is drawn there as the
    /// panel draws it.
    private var drawsPageAlone: Bool {
        let route = frame.navigation.current
        return route.isSetUpPage || route.isTour || route == .menuBar
            // An account's page, opened from the set-up to connect an app.
            || frame.navigation.isInSetUp
    }

    /// A search or a list can still be read at this width. A page that needs
    /// more has more.
    private let leastPageWidth: CGFloat = 480

    /// The side menu, then the bands over the routed page.
    private var shell: some View {
        GivesWayRow {
            sideMenu
            VStack(spacing: 0) {
                ShellBands(
                    bands: shellBands(
                        state: frame.state, source: frame.shell, store: frame.source.store,
                        modelDown: frame.source.loader.modelDown),
                    zone: frame.zone, navigation: frame.navigation, actions: actions,
                    opens: opens, steps: frame.services.steps,
                    stepSource: frame.services.stepSource)
                page.frame(maxWidth: .infinity, maxHeight: .infinity)
                if let held = frame.acts?.held {
                    HeldSendsView(held: held).id(ObjectIdentifier(held))
                }
            }
            .needs(width: leastPageWidth)
        }
    }

    /// The settings' own side menu while a settings page is shown, or a
    /// page opened from one, and the main one otherwise.
    @ViewBuilder private var sideMenu: some View {
        if let page = settingsPage {
            SettingsSideMenu(
                state: settingsMenuState(page: page, opens: opens),
                navigation: frame.navigation)
        } else {
            ShellSideMenu(
                state: sideMenuState(
                    from: SideMenuSources(
                        main: frame.main.store, chats: frame.source.store,
                        chatsRead: frame.source.loader.list(
                            Calls.sessionList, SessionListParams())),
                    now: frame.now(), lamp: frame.lamp, live: frame.live,
                    route: frame.navigation.current, showsDeveloper: showsDeveloper,
                    staying: context.chatsKeptListed, keepsItsRow: keepsItsRow, opens: opens),
                navigation: frame.navigation, parts: lines.sideMenuParts(offered: offered),
                context: context,
                readChatsAgain: { [source = frame.source] in
                    Task { await source.loader.tryAgain(Calls.sessionList, SessionListParams()) }
                })
        }
    }

    /// What the source shown offers.
    private var offered: Set<String> {
        Set(frame.source.store.facts?.hello.capabilities ?? [])
    }

    /// The settings page the side menu stands for: the one shown, or the
    /// one the page shown was opened from.
    private var settingsPage: SettingsPage? {
        if case .settings(let page) = frame.navigation.current { return page }
        return frame.navigation.settingsOpenedFrom
    }

    /// The routed page, or, while the app cannot talk to the owner's
    /// service, the page that says so in place of every route.
    @ViewBuilder private var page: some View {
        if case .cannotTalk(let why) = frame.state, frame.shell == .main {
            CannotTalkView(
                why: why, lamp: frame.lamp, revision: frame.main.store.facts?.hello.codeRevision,
                tryAgain: actions.tryAgain)
        } else {
            Router(context: context, lines: lines, views: views, built: built)
        }
    }

    /// Whether the gate opens a route, with what the source shown offers.
    var opens: (Route) -> Bool { context.opens }

    /// What every view of the window is handed.
    var context: ScreenContext {
        ScreenContext(frame: frame, lines: lines, built: built, partViews: partViews)
    }
}

extension ScreenContext {
    /// What a view drawn from the frame is handed. A route opens when the
    /// gate opens it, with the lines, the routes built and what the frame's
    /// source offers.
    @MainActor init(
        frame: ShellFrame, lines: RouteLines, built: Set<RouteName>, partViews: [PartViewLine]
    ) {
        let offered = Set(frame.source.store.facts?.hello.capabilities ?? [])
        self.init(
            source: frame.source, acts: frame.acts, navigation: frame.navigation,
            state: frame.state, lamp: frame.lamp, zone: frame.zone, now: frame.now,
            partViews: partViews, local: frame.local,
            opens: { route in
                gate(route.name, lines: lines, offered: offered, built: built) != .needsNewer
            }, macZone: frame.macZone, services: frame.services)
    }
}
