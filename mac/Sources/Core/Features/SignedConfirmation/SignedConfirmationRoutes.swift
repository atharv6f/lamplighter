// The signed confirmation area's route lines and part lines. The gate reads
// them with every other area's; a route with no line here says it needs a
// newer Lamplighter.

/// The signed confirmation area's lines.
public enum SignedConfirmationRoutes {
    /// Its route lines: the page, before a key, during a set-up and with a
    /// key in use. It reads the notices for the one that says a key was set
    /// up.
    public static let lines = [
        RouteLine(
            route: .settingsSignedConfirmation, screens: ["KeySetup", "KeySetupAdmin", "KeyDone"],
            needs: ["signed_confirmation", "notices"])
    ]
    /// Its part lines.
    public static let parts: [PartLine] = []
}
