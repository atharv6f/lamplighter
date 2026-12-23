// The connections area's own words: the words of its values and of its states
// that the shared wording does not have. Where the canvas draws words, these
// are the canvas's; the rest are the app's own for states it does not draw.

import Words

/// The connections area's words.
public enum ConnectionsWords {
    // The connections page.
    /// The page's title.
    public static let title: AppWords = "Connections"
    /// Over the accounts that are connected.
    public static let yourAccounts: AppWords = "Your accounts"
    /// A list with no account in it, and none to add.
    public static let noAccounts: AppWords = "No accounts yet"
    /// Over the ones that can be.
    public static let addAccount: AppWords = "Add an account"
    /// Over the web sites the browser can be signed in to.
    public static let websiteSignIns: AppWords = "Website sign-ins"
    /// Ends a site's sign-in.
    public static let signOut: AppWords = "Sign out"
    /// Starts one.
    public static let signIn: AppWords = "Sign in"

    // The review.
    /// Why the review is there.
    public static let reviewLead: AppWords =
        "Its tools have changed, so it can't be used until you allow them"
    /// Over the tools that changed.
    public static let whatChanged: AppWords = "What changed"
    /// Over the tools that did not change.
    public static let unchanged: AppWords = "Not changed"
    /// Where a tool's words came from.
    public static let serversDescription: AppWords = "The server's description"
    /// The words of a tool as the owner approved them.
    public static let approvedWording: AppWords = "The description you allowed"
    /// The words of a tool as the server gives them now.
    public static let wordingNow: AppWords = "The description now"
    /// What the server changed in a tool beside its description.
    public static let otherChanges: AppWords = "What else changed"
    /// Over a change the service sent only the start of.
    public static let changesCut: AppWords = "Too much changed to show all of it"

    // A sign-in.
    /// While a web site's sign-in window is open. Closing it is what saves
    /// the sign-in.
    public static let windowOpen: AppWords = "Sign in there, then close the window"
    /// Ends the window's command.
    public static let stopWaiting: AppWords = "Stop waiting"
    /// A sign-in the service has not heard of, with the link down.
    public static let notToldYet: AppWords = "Lamplighter has not been told yet."
    /// Tells it.
    public static let tellItNow: AppWords = "Tell it now"

    /// Over what the service said of a list or a change.
    public static let serviceSays: AppWords = "What Lamplighter found"

    // What chats changed in a repository.
    /// A copy whose chat was deleted.
    public static let aDeletedChat: AppWords = "Deleted chat"
    /// A review's copy whose chat is gone.
    public static let aReview: AppWords = "Review"
    /// A job's copy.
    public static let aJob: AppWords = "Job"
    // One copy's change.
    /// The page's title until the copy is read.
    public static let changes: AppWords = "Changes"
    /// Goes to the page before, a repository or a chat.
    public static let back: AppWords = "Back"
    /// Opens the chat that made the change.
    public static let openChat: AppWords = "Open the chat"
    /// Opens the box for a new chat's first message.
    public static let continueInNewChat: AppWords = "Continue in a new chat"
    /// The new chat's first message.
    public static let firstMessage: AppWords = "What should Lamplighter do next?"
    /// Makes the new chat private.
    public static let privateChat: AppWords = "Private chat"
    /// Beside that switch when it can't be turned off.
    public static let privateOnly: AppWords =
        "Private, because a private chat made some of these changes"
    /// Sends the first message.
    public static let send: AppWords = "Send"
    /// Why a copy can be neither continued nor deleted: a chat works in it.
    public static let copyInUse: AppWords = "A chat is working on these changes"
    /// The same, while the service still reads which chat works in which.
    public static let holdersNotKnown: AppWords =
        "These can't be continued or deleted until Lamplighter has finished starting"
    /// The same, for a copy that is not there any more.
    public static let copyGone: AppWords = "These changes were deleted"
    /// Where the change's text came from.
    public static let theChangeLabel: AppWords = "The change"
    /// Asks to delete the copy.
    public static let deleteChanges: AppWords = "Delete these changes"
    /// Before the copy's name, over the field it is typed in.
    public static let toDeleteType: AppWords = "This can't be undone. To delete them, type "
    /// The field.
    public static let copysName: AppWords = "Name of the copy"
    /// Deletes the copy.
    public static let delete: AppWords = "Delete"

    /// How many files a change holds.
    public static func filesChanged(_ count: Int) -> AppWords {
        count == 1 ? "1 file changed" : "\(count) files changed"
    }
}
