// The activity area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// What needs the owner comes from the watched records, which the side menu
// counts too, so the Activity page needs only the watch and the sessions.
// What finished is drawn when the service offers jobs, whose board tells it.
// A row opened on its own is the page's state, not a route.

/// The activity area's lines.
public enum ActivityRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .activity, screens: ["Activity", "ActivityOne"], needs: ["watch", "sessions"]),
        RouteLine(route: .audit, screens: ["Audit"], needs: ["watch", "audit"]),
        // Past questions names each by its job or its chat.
        RouteLine(
            route: .questionHistory, screens: ["ActivityQuestions"], needs: ["watch", "sessions"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
