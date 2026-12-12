// The questions, modes and code area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The questions, modes and code area's lines.
public enum QuestionsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = []
    /// Its part lines.
    public static let parts: [PartLine] = [homeMode, chatPushBody]

    /// The mode chip in the home page's composer. It needs the modes; the
    /// chip is drawn once the owner's default mode is read.
    public static let homeMode = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "modes")

    /// A push's body on its question's card in a chat: the files, the start
    /// of the change, and "See all of it". A push comes only from coding.
    /// The screen it draws, "ChatCode", is named here once the chat's page
    /// is drawn.
    public static let chatPushBody = PartLine(
        into: .chat, kind: .cardBody, screens: [], needs: "coding")
}
