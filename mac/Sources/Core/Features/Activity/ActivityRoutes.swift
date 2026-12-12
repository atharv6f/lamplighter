// The activity area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// The board reads `activity.board` and acts on its cards' jobs and runs, so
// it needs the jobs and the sessions. Its drawers and the question's page
// are the board's own state, not routes, so their screens are on its line.

/// The activity area's lines.
public enum ActivityRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .activity, screens: ["Activity", "ActivityUpNext"],
            needs: ["watch", "jobs", "sessions"])
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
