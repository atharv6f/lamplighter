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
                "ChatResumed", "ChatPrivate", "ChatSkill", "ChatDiffers",
            ],
            needs: ["link", "watch", "sessions"]),
        // The stretch a search hit opens is the chat's page read around the
        // item found, so it names no screen of its own.
        RouteLine(route: .chatAround, screens: [], needs: ["link", "watch", "sessions"]),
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
    ]
    /// Its part lines: the Private switch in the message box, the model it
    /// uses under the box, and above it the card that asks before the switch
    /// is turned off and the note on a model that is still downloading.
    public static let parts = [privateSwitch, privateModel, privateCard, modelWait, homePrivate]

    /// The Private switch in a chat.
    public static let privateSwitch = PartLine(
        into: .chat, kind: .chatComposer, screens: [], needs: "chat_privacy")
    /// The model that answers a private chat.
    public static let privateModel = PartLine(
        into: .chat, kind: .chatBelowComposer, screens: [], needs: "models")
    /// The card before Private is turned off.
    public static let privateCard = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: [], needs: "chat_privacy")
    /// The note while a chat waits for its model to download.
    public static let modelWait = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: [], needs: "models")
    /// The Private switch of a chat not yet started.
    public static let homePrivate = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "models")
}
