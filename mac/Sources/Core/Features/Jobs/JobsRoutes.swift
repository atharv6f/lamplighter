// The jobs area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The jobs area's lines.
public enum JobsRoutes {
    /// Its route lines. The list and a job's page need only `jobs`: they
    /// read the jobs and their occurrences, and run, pause and resume them,
    /// all offered with it. A failed run's tries come from its chat's
    /// timeline, offered with `sessions`, and are drawn only where it is.
    /// Edit and the check's link on a job's page are drawn only where their
    /// own routes open. A check is read and tried with `checks`; its page
    /// reads the job too, which names it. A rehearsal is
    /// offered with `rehearsal`.
    public static let lines: [RouteLine] = [
        RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"]),
        RouteLine(route: .job, screens: ["Job", "JobLive", "JobFailed"], needs: ["jobs"]),
        RouteLine(
            route: .jobEdit, screens: ["JobEdit", "JobMore", "JobUse"], needs: ["jobs", "job_edit"]),
        RouteLine(route: .jobRehearse, screens: ["JobRehearse"], needs: ["jobs", "rehearsal"]),
        RouteLine(route: .jobCheck, screens: ["JobCheck"], needs: ["jobs", "checks"]),
        RouteLine(
            route: .jobForm, screens: ["JobForm", "JobFormReview"], needs: ["jobs", "job_edit"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
