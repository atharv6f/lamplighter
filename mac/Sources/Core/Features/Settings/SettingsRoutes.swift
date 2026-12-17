// The settings area's route lines and part lines. The gate reads them with
// every other area's. Until the settings' own pages land, every settings
// page is the frame's empty page, so the frame can be seen working. The
// signed confirmation's page is that area's own, with its own line.

/// The settings area's lines.
public enum SettingsRoutes {
    /// Its route lines: each of its pages, named by no screen yet.
    public static let lines = SettingsPage.allCases.filter { $0 != .signedConfirmation }.map {
        RouteLine(route: $0.routeName, screens: [], needs: ["settings"])
    }
    /// Its part lines.
    public static let parts: [PartLine] = []
}
