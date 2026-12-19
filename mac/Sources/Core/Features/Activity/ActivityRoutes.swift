// The activity area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// The board reads `activity.board`, which needs the jobs. Without them the
// page still opens on what needs the owner, from the watched records, since
// the side menu counts those for Activity; so the page needs only the watch
// and the sessions, and draws its jobs' columns when the service offers
// jobs. A run that could not be checked is labelled from its drawer only
// where the service keeps the audit. Its drawers, a job's run at work among
// them, and a job's question's page are the board's own state, not routes,
// so their screens are on its line.

/// The activity area's lines.
public enum ActivityRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .activity,
            screens: [
                "Activity", "ActivityUpNext", "ActivityUnchecked", "ActivityAsk", "ActivityCard",
            ],
            needs: ["watch", "sessions"]),
        // The week's times reads `job.runs`, and the page sends no act.
        RouteLine(route: .activityMissed, screens: ["ActivityMissed"], needs: ["watch", "jobs"]),
        // The day hour by hour reads `job.day` and opens each job's page.
        RouteLine(route: .jobsDay, screens: ["JobsDay"], needs: ["watch", "jobs"]),
        RouteLine(route: .audit, screens: ["Audit"], needs: ["watch", "audit"]),
        // Past questions names each by its job or its chat.
        RouteLine(
            route: .questionHistory, screens: ["ActivityQuestions"], needs: ["watch", "sessions"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
