// The chat area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The chat area's lines.
public enum ChatRoutes {
    /// Its route lines. A chat needs the link and the watch, whose stream
    /// keeps its timeline current, and the sessions, which hold it. A step
    /// in full needs the run's record too, and an undo the undo's calls.
    public static let lines = [
        RouteLine(
            route: .chat,
            screens: [
                "Chat", "ChatWorking", "ChatWaiting", "ChatStopped", "ChatFailed", "ChatCap",
                "ChatResumed", "ChatOnThisMac", "ChatSkill", "ChatDiffers", "ChatOutside",
                "ChatReadOnly",
            ],
            needs: ["link", "watch", "sessions"]),
        // The stretch a search hit opens is the chat's page read around the
        // item found, so it names no screen of its own.
        RouteLine(route: .chatAround, screens: [], needs: ["link", "watch", "sessions"]),
        // The whole chat's details are the answer's panel with a chat's
        // numbers, so they name no screen of their own.
        RouteLine(
            route: .chatDetails, screens: [], needs: ["link", "watch", "sessions", "usage"]),
        RouteLine(
            route: .runDetails, screens: ["ChatDetails"], needs: ["link", "watch", "sessions"]),
        RouteLine(
            route: .runStep, screens: ["ChatStep"],
            needs: ["link", "watch", "sessions", "run_record"]),
        RouteLine(
            route: .undoPlan, screens: ["ChatUndo"], needs: ["link", "watch", "sessions", "undo"]),
        RouteLine(
            route: .runChanges, screens: ["ChatChanges"],
            needs: ["link", "watch", "sessions", "run_record"]),
        // Its page is what an agent wrote, not a screen of the app's.
        RouteLine(
            route: .artifact, screens: [], needs: ["link", "watch", "sessions", "artifacts"]),
        RouteLine(route: .artifactAlone, screens: [], needs: ["link", "artifacts"]),
    ]
    /// Its part lines. Under the message box, that a ChatGPT plan is in use.
    /// Above it, what came of asking again and the note on a model that is
    /// still downloading. The model of a new chat. And the chat's own model in
    /// its menu, with the card that asks before the chat is sent out, and the
    /// answers of its acts, above the box.
    public static let parts = [
        planInUse, askedAgain, modelWait, homeModel, modelMenu, modelCard, detailsMenu,
    ]

    /// That a chat uses the owner's ChatGPT plan.
    public static let planInUse = PartLine(
        into: .chat, kind: .chatBelowComposer, screens: [], needs: "models")
    /// What came of asking for an answer again.
    public static let askedAgain = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: [], needs: "chat_model")
    /// The note while a chat waits for its model to download.
    public static let modelWait = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: [], needs: "models")
    /// The chat's own model, in its menu.
    public static let modelMenu = PartLine(
        into: .chat, kind: .chatMenu, screens: [], needs: "chat_model")
    /// The chat's details, from its menu.
    public static let detailsMenu = PartLine(
        into: .chat, kind: .chatMenu, screens: [], needs: "usage")
    /// The card that asks before the chat is sent out, and what came of
    /// setting its model.
    public static let modelCard = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: [], needs: "chat_model")
    /// The model of a chat not yet started.
    public static let homeModel = PartLine(
        into: .home, kind: .homeBelowComposer, screens: [], needs: "chat_model")
}
