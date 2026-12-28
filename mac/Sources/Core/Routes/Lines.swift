// The lines that make a route reachable. Each area writes its own lines in
// its own file; the gate and the fixture tests read them all. A route line
// names the screens its area draws whole; a part line names the screens that
// are another area's route with this area's part showing.

/// A route, the screens that are it in a state and that its area draws whole,
/// and the capabilities without which it cannot be drawn at all.
public struct RouteLine: Sendable, Equatable {
    /// The route.
    public let route: RouteName
    /// The screens this line names.
    public let screens: [String]
    /// The capabilities the route cannot be drawn without.
    public let needs: Set<String>

    /// Makes the line.
    public init(route: RouteName, screens: [String], needs: Set<String>) {
        self.route = route
        self.screens = screens
        self.needs = needs
    }
}

/// A part one area plugs into another area's route: the route, the kind of
/// part, the screens that are that route with this part showing, and the
/// capability without which the part is left out and the route still opens.
public struct PartLine: Sendable, Equatable {
    /// The route the part plugs into.
    public let into: RouteName
    /// Where on the route it goes.
    public let kind: PartKind
    /// The screens this line names.
    public let screens: [String]
    /// The capability the part is left out without.
    public let needs: String

    /// Makes the line.
    public init(into: RouteName, kind: PartKind, screens: [String], needs: String) {
        self.into = into
        self.kind = kind
        self.screens = screens
        self.needs = needs
    }
}

/// The places a route has for another area's part.
public enum PartKind: String, Sendable, Hashable, CaseIterable {
    /// On the home screen: the composer and the chats, the folders, the line
    /// of what needs the owner, the quiet line of what did not go to plan,
    /// the local model's line, and a start of a chat of its own kind.
    case homeComposer, homeFolders, homeAttention, homeQuiet, homeLocalModel, homeStart
    /// On the home screen, the list that opens over its composer, and a line
    /// under it.
    case homeComposerList, homeBelowComposer
    /// On the home screen, in place of its centre while a start of another
    /// kind is chosen: the start's own title, composer or form, and links.
    /// Each such part draws itself only while its own start is chosen.
    case homeCentre
    /// In the menu bar's panel: the ask field and the working list, the
    /// switch that keeps all work on this Mac, and what is next.
    case panelAsk, panelKeepHere, panelNext
    /// In the side menu: the chats and the folders, and a small control at
    /// the right of the chats' heading, such as the new folder's.
    case sideChats, sideFolders, sideChatsHeading
    /// The body of an ask card for a field a question carries. It is
    /// plugged in on every page, whatever route its line names.
    case cardBody
    /// In a chat: its header's menu, its side panel, the line above its
    /// composer, the list that opens over its composer, a control in its
    /// composer, a line under it, a control under a message of the owner's, an item of its
    /// timeline another area draws, a band over its rows, the note beside
    /// its title, and a part of a run's details panel.
    case chatMenu, chatPanel, chatAboveComposer, chatComposerList, chatComposer
    case chatBelowComposer
    case chatRowControl, chatItem, chatBand, chatHeadNote, chatDetails
}

extension PartKind {
    /// Whether parts of the kind go in the side menu, which is on every
    /// page, so they are plugged in whatever route their line names.
    public var isInTheSideMenu: Bool {
        [.sideChats, .sideFolders, .sideChatsHeading].contains(self)
    }
}

/// Every area's lines, as the gate reads them.
public struct RouteLines: Sendable, Equatable {
    /// The route lines.
    public let routes: [RouteLine]
    /// The part lines.
    public let parts: [PartLine]

    /// Gathers the lines.
    public init(routes: [RouteLine], parts: [PartLine]) {
        self.routes = routes
        self.parts = parts
    }
}
