// The route lines of the pages about what is past: the questions Lamplighter
// asked, opened from the permissions, and the weekly check of runs that
// passed, opened from the developer settings.

/// The lines of the pages about what is past.
public enum LookingBackRoutes {
    /// Their route lines.
    public static let lines: [RouteLine] = [
        RouteLine(route: .audit, screens: ["Audit"], needs: ["watch", "audit"]),
        // Past questions names each by its job or its chat.
        RouteLine(
            route: .questionHistory, screens: ["PastQuestions"], needs: ["watch", "sessions"]),
    ]
}
