// The activity area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// The board reads `activity.board` and acts on its cards' jobs and runs, so
// it needs the jobs and the sessions. A run that could not be checked is
// labelled from its drawer, and the label is the audit's, so it needs the
// audit too. Its drawers and the question's page are the board's own state,
// not routes, so their screens are on its line.

/// The activity area's lines.
public enum ActivityRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .activity, screens: ["Activity", "ActivityUpNext", "ActivityUnchecked"],
            needs: ["watch", "jobs", "sessions", "audit"]),
        // The week's times reads `job.runs`. Agreeing that a job's silence
        // means it ran and passed is a change of the job, so its page needs
        // the jobs' editing too.
        RouteLine(
            route: .activityMissed, screens: ["ActivityMissed"],
            needs: ["watch", "jobs", "job_edit"]),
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
