// The questions, modes and code area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The questions, modes and code area's lines.
public enum QuestionsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = []
    /// Its part lines.
    public static let parts: [PartLine] = [
        homeMode, homeStarts, homeCentre, chatAsk, chatOutside, chatRefused, chatMode,
        chatPushBody,
    ]

    /// The mode chip in the home page's composer. It needs the modes; the
    /// chip is drawn once the owner's default mode is read.
    public static let homeMode = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "modes")

    /// The pills under the home page's composer that choose "Work on a
    /// repository" and "Review a pull request". Both read the repositories
    /// and start through coding.
    public static let homeStarts = PartLine(
        into: .home, kind: .homeStart, screens: [], needs: "coding")

    /// The chosen start of the two, drawn in the home page's centre:
    /// "MainCode" and "MainReview".
    public static let homeCentre = PartLine(
        into: .home, kind: .homeCentre, screens: ["MainCode", "MainReview"], needs: "coding")

    /// An open question in a chat, drawn as its ask card: "ChatAsk". The
    /// card answers with `question.answer`, which the sessions offer.
    public static let chatAsk = PartLine(
        into: .chat, kind: .chatItem, screens: ["ChatAsk"], needs: "sessions")

    /// The box under a step that read outside text: "ChatOutside". The
    /// count of characters a reader cannot see comes from `run.step`, read
    /// only where the service lists it.
    public static let chatOutside = PartLine(
        into: .chat, kind: .chatItem, screens: ["ChatOutside"], needs: "sessions")

    /// A refused step: Read only's box under a run's first refusal,
    /// "ChatReadOnly", or a line of its own for a step another rule or a no
    /// refused.
    public static let chatRefused = PartLine(
        into: .chat, kind: .chatItem, screens: ["ChatReadOnly"], needs: "sessions")

    /// The mode chip in a chat's composer, and the list it opens: "ChatMode",
    /// and "ChatModeOutside" in a chat that has read outside text. A pick
    /// sends `session.set_mode`, which the modes offer.
    public static let chatMode = PartLine(
        into: .chat, kind: .chatComposer, screens: ["ChatMode", "ChatModeOutside"],
        needs: "modes")

    /// A push's body on its question's card in a chat: the files, the start
    /// of the change, and "See all of it". A push comes only from coding.
    /// The screen it draws, "ChatCode", is named here once the chat's page
    /// is drawn.
    public static let chatPushBody = PartLine(
        into: .chat, kind: .cardBody, screens: [], needs: "coding")
}
