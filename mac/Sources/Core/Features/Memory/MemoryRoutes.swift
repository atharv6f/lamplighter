// The memory area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The memory area's lines.
public enum MemoryRoutes {
    /// Its route lines: the page of facts, the same page with one fact (held or
    /// in use) open, and the memory test, which runs as long work.
    public static let lines: [RouteLine] = [
        RouteLine(route: .memory, screens: ["Memory"], needs: ["memory"]),
        RouteLine(route: .memoryFact, screens: ["MemoryHeld", "MemoryFact"], needs: ["memory"]),
        RouteLine(
            route: .memoryTest, screens: ["MemoryTest"], needs: ["memory_test", "operations"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
