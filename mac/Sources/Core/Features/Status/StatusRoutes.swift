// The status area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.
//
// The status page needs the link and the watch, which keeps its status
// current. Its other reads are parts of the page it leaves out when the
// service does not list them: the notices (`notices`), and the model's name
// and the words for only the model on this Mac (`models`), and the
// keep-here switch (`privacy`). The notices page is only notices, and the
// keep-here page only the switch and the held work, so each needs its own.

/// The status area's lines.
public enum StatusRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = [
        RouteLine(route: .status, screens: ["Status", "StatusLocal"], needs: ["link", "watch"]),
        RouteLine(route: .notices, screens: ["Notices"], needs: ["link", "watch", "notices"]),
        RouteLine(route: .keepHere, screens: ["KeepHere"], needs: ["link", "watch", "privacy"]),
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
