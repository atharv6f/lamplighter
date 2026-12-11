// The window's shell: the side menu at the left, and at the right the bands
// over the page the router draws, all from one frame of facts. Every address
// a view inside it asks to open is thrown away.

import Core
import Design
import LinkRecords
import SwiftUI

/// Every area's route lines and view lines, gathered. Each area adds its own
/// lines to its own files, and a route with none says it needs a newer
/// Lamplighter.
enum ShellLines {
    /// The route lines and part lines the gate reads.
    static let routes = areaLines
    /// The view of each route this build draws.
    @MainActor static let views: [ViewLine] =
        [HomeView.line] + ChatViews.lines + QuestionsViews.lines + ChatsInOrderViews.lines
        + ActivityViews.lines + JobsViews.lines + MemoryViews.lines + ConnectionsViews.lines
        + SkillsViews.lines + SettingsViews.lines + StatusViews.lines + SetUpViews.lines
        + MenuBarViews.lines + DeveloperViews.lines + SignedConfirmationViews.lines
}

/// The main window's shell.
public struct ShellWindow: View {
    let frame: ShellFrame
    let showsDeveloper: Bool
    let actions: BandActions

    /// The shell, drawn from the frame. `showsDeveloper` is the app's own
    /// switch for the developer's place. `startService` runs `service_start`
    /// from the reader's band, `backToMine` leaves the trial copy, and
    /// `tryAgain` tries the owner's service again at once.
    public init(
        frame: ShellFrame, showsDeveloper: Bool,
        startService: @escaping @MainActor () -> Void,
        backToMine: @escaping @MainActor () -> Void,
        tryAgain: @escaping @MainActor () -> Void
    ) {
        self.frame = frame
        self.showsDeveloper = showsDeveloper
        actions = BandActions(
            startService: startService, backToMine: backToMine, tryAgain: tryAgain)
    }

    /// The side menu, then the bands over the routed page.
    public var body: some View {
        let offered = Set(frame.source.store.facts?.hello.capabilities ?? [])
        HStack(alignment: .top, spacing: 0) {
            ShellSideMenu(
                state: sideMenuState(
                    from: SideMenuSources(
                        main: frame.main.store, chats: frame.source.store,
                        chatsRead: frame.source.loader.list(
                            Calls.sessionList, SessionListParams())),
                    lamp: frame.lamp, live: frame.live,
                    route: frame.navigation.current, showsDeveloper: showsDeveloper,
                    opens: { route in
                        gate(route.name, lines: ShellLines.routes, offered: offered, built: built)
                            != .needsNewer
                    }),
                navigation: frame.navigation,
                readChatsAgain: { [source = frame.source] in
                    Task { await source.loader.tryAgain(Calls.sessionList, SessionListParams()) }
                })
            VStack(spacing: 0) {
                ShellBands(
                    bands: shellBands(
                        state: frame.state, source: frame.shell, store: frame.source.store),
                    zone: frame.zone, navigation: frame.navigation, actions: actions)
                page.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .deadLinks()
    }

    /// The routes this build draws.
    private var built: Set<RouteName> { Set(ShellLines.views.map(\.route)) }

    /// The routed page, or, while the app cannot talk to the owner's
    /// service, the page that says so in place of every route.
    @ViewBuilder private var page: some View {
        if case .cannotTalk(let why) = frame.state, frame.shell == .main {
            CannotTalkView(
                why: why, lamp: frame.lamp, revision: frame.main.store.facts?.hello.codeRevision,
                tryAgain: actions.tryAgain)
        } else {
            Router(
                context: ScreenContext(
                    source: frame.source, acts: frame.acts, navigation: frame.navigation,
                    state: frame.state, lamp: frame.lamp, zone: frame.zone, now: frame.now),
                lines: ShellLines.routes, views: ShellLines.views, built: built)
        }
    }
}
