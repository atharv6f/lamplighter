// The questions, modes and code area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The questions, modes and code area's lines.
public enum QuestionsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = []
    /// Its part lines.
    public static let parts: [PartLine] = [
        homeMode, homeStarts, homeCentre, chatPushBody, chatCopyDetails,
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

    /// A push's body on its question's card in a chat: the files, the start
    /// of the change, and "See all of it". A push comes only from coding.
    /// The screen it draws, "ChatCode", is named here once the chat's page
    /// is drawn.
    public static let chatPushBody = PartLine(
        into: .chat, kind: .cardBody, screens: [], needs: "coding")

    /// In a coding chat's details, how much its copy has changed and the
    /// way to the whole change: "ChatCodeDetails". The details are their own
    /// route beside the chat. The copy's change is read through coding.
    public static let chatCopyDetails = PartLine(
        into: .runDetails, kind: .chatDetails, screens: ["ChatCodeDetails"], needs: "coding")
}
