// The settings area's route lines and part lines. The gate reads them with
// every other area's. Until the settings' own pages land, every settings
// page is the frame's empty page, so the frame can be seen working.

/// The settings area's lines.
public enum SettingsRoutes {
    /// Its route lines: every settings page, named by no screen yet.
    public static let lines = [RouteLine(route: .settings, screens: [], needs: ["settings"])]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
