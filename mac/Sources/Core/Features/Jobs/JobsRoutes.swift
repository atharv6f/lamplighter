// The jobs area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The jobs area's lines.
public enum JobsRoutes {
    /// Its route lines. The list and a job's page need only `jobs`: they
    /// read the jobs and their occurrences, and run, pause and resume them,
    /// all offered with it. Edit on a job's page is drawn only where its
    /// own route opens.
    public static let lines: [RouteLine] = [
        RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"]),
        RouteLine(route: .job, screens: ["Job"], needs: ["jobs"]),
        RouteLine(
            route: .jobForm, screens: ["JobForm", "JobFormReview"], needs: ["jobs", "job_edit"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
