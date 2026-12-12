// The connections area's own words: the words of its values and of its states
// that the shared wording does not have. Where the canvas draws words, these
// are the canvas's; the rest are the app's own for states it does not draw.

import Words

/// The connections area's words.
public enum ConnectionsWords {
    // The connections page.
    /// The page's title.
    public static let title: AppWords = "Connections"
    /// The line under the title.
    public static let lead: AppWords =
        "The accounts Lamplighter can reach, and what it may do in each."
    /// An empty list.
    public static let noConnectors: AppWords = "Lamplighter has no connector yet."
    /// The control of a connector whose tools wait for the owner's look.
    public static let review: AppWords = "Review"
    /// The control of a connector that is not signed in.
    public static let connect: AppWords = "Connect"
    /// Over the rows for web sites, repositories and working copies.
    public static let withinReach: AppWords = "Also within reach"

    // One connector's page.
    /// A connector that offers no tool.
    public static let noTools: AppWords = "It offers no tool."
    /// Under the tools.
    public static let toolsFoot: AppWords =
        "After a change here you look the tools over once more, and only then can Lamplighter use them."
    /// A tool the connector no longer offers.
    public static let notOffered: AppWords = "Not offered"
    /// Over the sign-in.
    public static let signInLabel: AppWords = "Sign-in"
    /// Ends a sign-in.
    public static let signOut: AppWords = "Sign out"
    /// Starts a sign-in.
    public static let signIn: AppWords = "Sign in"
    /// Asks the service whether the connector answers.
    public static let checkIt: AppWords = "Check that it works"
    /// Starts a new sign-in over one that is kept.
    public static let signInAgain: AppWords = "Sign in again"

    // The review.
    /// Over the tools that changed.
    public static let whatChanged: AppWords = "What changed"
    /// Over a new tool's own words.
    public static let ownWordsOfTheNewTool: AppWords = "The server's own words for the new tool"
    /// Where a tool's words came from.
    public static let serversDescription: AppWords = "The server's description of its tool"
    /// Over the tools that did not change.
    public static let unchanged: AppWords = "Unchanged"
    /// Approves the tools as the review shows them.
    public static let approve: AppWords = "Approve these tools"
    /// Opens the words approved before and the words now.
    public static let readBothWordings: AppWords = "Read both wordings"
    /// The words of a tool as the owner approved them.
    public static let approvedWording: AppWords = "The wording you approved"
    /// The words of a tool as the server gives them now.
    public static let wordingNow: AppWords = "The wording now"

    // A sign-in.
    /// While the sign-in's window is open.
    public static let windowOpen: AppWords =
        "A window is open for you to sign in. Lamplighter never sees or types a password."
    /// Ends the window's command.
    public static let stopWaiting: AppWords = "Stop waiting"
    /// A sign-in the service has not heard of, with the link down.
    public static let notToldYet: AppWords = "Lamplighter has not been told yet."
    /// Tells it.
    public static let tellItNow: AppWords = "Tell it now"

    // The web sites page.
    /// The page's title.
    public static let sitesTitle: AppWords = "Web sites"
    /// The line under the title.
    public static let sitesLead: AppWords =
        "The web sites the browser may read. On a site that keeps a sign-in, Lamplighter reads as you."
    /// The control drawn off.
    public static let addSite: AppWords = "Add a web site"
    /// Why it is off.
    public static let notFromTheAppYet: AppWords = "This cannot be done from the app yet"
    /// An empty list.
    public static let noSites: AppWords = "The browser may read no web site yet."
}
