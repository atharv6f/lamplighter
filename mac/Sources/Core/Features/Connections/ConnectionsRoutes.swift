// The connections area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The connections area's lines.
public enum ConnectionsRoutes {
    /// Its route lines: the connectors, one connector (its tools or its
    /// review), the web sites, the repositories with their form, and the
    /// working copies with one copy's change.
    public static let lines: [RouteLine] = [
        RouteLine(route: .connections, screens: ["Connections"], needs: ["connectors"]),
        RouteLine(
            route: .connector, screens: ["Connector", "ConnectorReview"], needs: ["connectors"]),
        RouteLine(route: .sites, screens: ["ConnSites"], needs: ["sites"]),
        RouteLine(route: .repos, screens: ["Repos"], needs: ["coding", "repos"]),
        RouteLine(route: .repoForm, screens: ["RepoAdd"], needs: ["repos"]),
        RouteLine(route: .copies, screens: ["Copies"], needs: ["coding"]),
        RouteLine(route: .copyChanges, screens: ["CopyChanges"], needs: ["coding"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
