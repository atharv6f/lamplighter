// The jobs area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The jobs area's lines.
public enum JobsRoutes {
    /// Its route lines. The list needs only `jobs`: it reads the jobs and
    /// today's occurrences, both offered with it.
    public static let lines: [RouteLine] = [
        RouteLine(route: .jobs, screens: ["Jobs"], needs: ["jobs"])
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
