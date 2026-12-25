// The dashboard's route line. The gate reads it with every other area's.

/// The dashboard's lines.
public enum DashboardRoutes {
    /// Its route line. Its three views share one page, so it needs what each
    /// of them reads.
    public static let lines: [RouteLine] = [
        RouteLine(
            route: .dashboard, screens: ["Dashboard"], needs: ["jobs", "skills", "memory"])
    ]
}
