// The developer's place area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The developer's place area's lines.
public enum DeveloperRoutes {
    /// Its route lines. Each page needs the capability of the reads and acts
    /// it cannot be drawn without: the two pages about one run read the run
    /// itself, which `sessions` gives. "Words" reads nothing.
    public static let lines: [RouteLine] = [
        RouteLine(route: .developer, screens: ["Developer"], needs: ["developer"]),
        RouteLine(route: .recordSent, screens: ["RecordSent"], needs: ["developer", "sessions"]),
        RouteLine(
            route: .recordCompare, screens: ["RecordCompare"], needs: ["developer", "reruns"]),
        RouteLine(route: .rerun, screens: ["Rerun"], needs: ["reruns", "sessions"]),
        RouteLine(route: .safetyRecord, screens: ["SafetyRecord"], needs: ["developer"]),
        RouteLine(route: .killTests, screens: ["KillTests"], needs: ["self_tests"]),
        RouteLine(route: .parts, screens: ["Parts"], needs: ["self_tests"]),
        RouteLine(route: .machinery, screens: ["SetMachinery"], needs: ["developer"]),
        RouteLine(route: .words, screens: ["Words"], needs: []),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
