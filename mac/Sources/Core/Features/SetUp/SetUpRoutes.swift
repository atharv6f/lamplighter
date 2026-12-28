// The set-up area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The set-up area's lines.
public enum SetUpRoutes {
    /// Its route lines. The set-up is drawn before the service has ever
    /// run, so it needs nothing the service offers.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .setUp,
            screens: [
                "FirstWelcome", "FirstCheck", "FirstModel", "FirstApps", "FirstTouch", "FirstReady",
            ],
            needs: []),
        // The tour draws pages the app carries, so it needs nothing either.
        RouteLine(route: .tour, screens: ["Tour"], needs: []),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
