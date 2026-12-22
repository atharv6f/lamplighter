// The questions, modes and code area's route lines and part lines. The gate reads them with
// every other area's; a route with no line here says it needs a newer
// Lamplighter.

/// The questions, modes and code area's lines.
public enum QuestionsRoutes {
    /// Its route lines.
    public static let lines: [RouteLine] = []
    /// Its part lines.
    public static let parts: [PartLine] = [
        homeMode, homeRepos, homeStarts, homeCentre, chatAsk, chatOutside, chatRefused, chatMode,
        chatHelpers, chatReviewStart, chatCopyNote, chatPushBody, chatCopyDetails,
    ]

    /// The mode chip in the home page's composer. It needs the modes; the
    /// chip is drawn once the owner's default mode is read.
    public static let homeMode = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "modes")

    /// The chip in the home page's composer that picks the repositories the
    /// new chat works in. They are listed, and the chat is started, by coding.
    public static let homeRepos = PartLine(
        into: .home, kind: .homeComposer, screens: [], needs: "coding")

    /// The pill under the home page's composer that chooses "Review a pull
    /// request", which starts through coding.
    public static let homeStarts = PartLine(
        into: .home, kind: .homeStart, screens: [], needs: "coding")

    /// That start once chosen, drawn in the home page's centre: "MainReview".
    public static let homeCentre = PartLine(
        into: .home, kind: .homeCentre, screens: ["MainReview"], needs: "coding")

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

    /// Over a chat's composer, the helpers at work for it, each with the
    /// card of the question it asks: "ChatReader", the browser reader
    /// asking before a page that can act as the owner.
    public static let chatHelpers = PartLine(
        into: .chat, kind: .chatAboveComposer, screens: ["ChatReader"], needs: "sessions")

    /// A review's first message, which the service writes, drawn as the
    /// review's start line: "ChatReview".
    public static let chatReviewStart = PartLine(
        into: .chat, kind: .chatItem, screens: ["ChatReview"], needs: "sessions")

    /// Beside a chat's name, the copy of a repository its runs work in. The
    /// copies are listed by coding.
    public static let chatCopyNote = PartLine(
        into: .chat, kind: .chatHeadNote, screens: [], needs: "coding")

    /// A push's body on its question's card in a chat, "ChatCode": the
    /// files, the start of the change, and "See all of it". A push comes
    /// only from coding.
    public static let chatPushBody = PartLine(
        into: .chat, kind: .cardBody, screens: ["ChatCode"], needs: "coding")

    /// In a coding chat's details, how much its copy has changed and the
    /// way to the whole change: "ChatCodeDetails". The details are their own
    /// route beside the chat. The copy's change is read through coding.
    public static let chatCopyDetails = PartLine(
        into: .runDetails, kind: .chatDetails, screens: ["ChatCodeDetails"], needs: "coding")
}
