// The menu bar's panel area's route lines and part lines. The gate reads
// them with every other area's; a route with no line here says it needs a
// newer Lamplighter.

/// The menu bar's panel area's lines.
public enum MenuBarRoutes {
    /// Its route lines. The panel draws what the main store holds, from
    /// before too, and its foot says the state even when nothing is linked,
    /// so it needs nothing the service offers.
    public static let lines: [RouteLine] = [
        RouteLine(route: .menuBar, screens: ["MenuBar"], needs: [])
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
