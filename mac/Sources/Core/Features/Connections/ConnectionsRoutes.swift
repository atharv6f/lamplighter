// The connections area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The connections area's lines.
public enum ConnectionsRoutes {
    /// Its route lines: the connectors, one connector (its tools or its
    /// review), and the web sites.
    public static let lines: [RouteLine] = [
        RouteLine(route: .connections, screens: ["Connections"], needs: ["connectors"]),
        RouteLine(
            route: .connector, screens: ["Connector", "ConnectorReview"], needs: ["connectors"]),
        RouteLine(route: .sites, screens: ["ConnSites"], needs: ["sites"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
