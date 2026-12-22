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
    /// Under an empty list: how a connector is added, in the folder the
    /// drawn service reads. The app cannot add one, since a connector is a
    /// file in the owner's own folder, which only the owner changes.
    public static func addingAConnector(_ folder: AppWords) -> AppWords {
        "A connector is a file in this Lamplighter's connectors folder, \(folder), unless own_dir in its settings names another folder. Lamplighter's code has one for each of Gmail, Calendar, Notion, Slack and GitHub in src/lamplighter/app/connector_files. Copy one there, and it shows here for you to review."
    }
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
    /// Under the list: where a site is added, since the app cannot add one.
    public static let addingASite: AppWords =
        "A web site is added in Lamplighter's settings file, not here. Once it is there, it shows in this list."
    /// An empty list.
    public static let noSites: AppWords = "The browser may read no web site yet."

    // The repositories page and its form.
    /// The page's title.
    public static let reposTitle: AppWords = "Repositories"
    /// The line under the title.
    public static let reposLead: AppWords =
        "The repositories Lamplighter may code in and review. It works in a copy of one, and never in your own folder."
    /// Opens the form for a new repository, and is its title.
    public static let addRepo: AppWords = "Add a repository"
    /// The form's title for a repository the owner has.
    public static let changeRepo: AppWords = "Change a repository"
    /// The form's save for a new repository.
    public static let addRepoShort: AppWords = "Add repository"
    /// Opens the form for a repository the owner has.
    public static let change: AppWords = "Change"
    /// Removes a repository.
    public static let remove: AppWords = "Remove"
    /// An empty list.
    public static let noRepos: AppWords = "No repository yet, so no chat can code."
    /// The push token's row.
    public static let pushToken: AppWords = "Token for pushing to GitHub"
    /// Its line when the Keychain has it.
    public static let pushTokenKept: AppWords =
        "In your Keychain. A push signs in with it, and only after your yes."
    /// Its line when the Keychain does not have it.
    public static let pushTokenNotKept: AppWords =
        "Not in your Keychain. A push fails until you add it in Settings, Secrets."
    /// Its line when the service does not list its secrets.
    public static let pushTokenNotKnown: AppWords =
        "Not known: this Lamplighter does not list its secrets."
    /// The push token's row in the form.
    public static let pushTokenShort: AppWords = "Push token"
    /// The folder's row.
    public static let yourFolder: AppWords = "Your folder"
    /// Its line.
    public static let yourFolderLine: AppWords =
        "Lamplighter reads it to make copies, and never writes in it."
    /// Opens the file panel.
    public static let chooseFolder: AppWords = "Choose a folder"
    /// A folder the service could not read.
    public static let folderNotRead: AppWords = "Lamplighter could not read this folder."
    /// Over what the service said of a folder or a change.
    public static let serviceSays: AppWords = "What Lamplighter found"
    /// The name's row.
    public static let nameLabel: AppWords = "Name"
    /// Its line.
    public static let nameLine: AppWords = "What you pick when you start a coding chat"
    /// In the empty name field: an example of one.
    public static let nameExample: AppWords = "site-tools"
    /// The branch's row.
    public static let defaultBranch: AppWords = "Default branch"
    /// Over the remote.
    public static let onGitHub: AppWords = "On GitHub, if it is there"
    /// The remote's row.
    public static let remoteLabel: AppWords = "Remote"
    /// Its line.
    public static let remoteLine: AppWords = "For a push, and to review a pull request"
    /// In the empty remote field: an example of one.
    public static let remoteExample: AppWords = "git@github.com:you/site-tools.git"
    /// Over the tests.
    public static let tests: AppWords = "Tests"
    /// The command's row.
    public static let commandLabel: AppWords = "Command"
    /// Its line.
    public static let commandLine: AppWords = "Run in the copy, to judge a change"
    /// In the empty command field: an example of one.
    public static let commandExample: AppWords = "make test"
    /// Under the tests: how the command is read.
    public static let commandSplitAtSpaces: AppWords =
        "The command is split at each space, so no part of it can hold a space."
    /// The time limit's row.
    public static let stopThemAfter: AppWords = "Stop them after"
    /// Beside the greyed save while no folder is chosen.
    public static let chooseTheFolderFirst: AppWords = "Choose the repository's folder first."
    /// Beside the greyed save while the name is empty.
    public static let giveItAName: AppWords = "Give it a name to add it."

    /// A time limit, in minutes.
    public static func minutes(_ count: Int) -> AppWords {
        count == 1 ? "1 minute" : "\(count) minutes"
    }

    // The working copies page.
    /// The page's title.
    public static let copiesTitle: AppWords = "Working copies"
    /// The line under the title.
    public static let copiesLead: AppWords =
        "Lamplighter never works in your own checkout of a repository. Each coding task gets a copy, which waits here until you carry on in it or discard it."
    /// Until the service knows which chat holds each copy.
    public static let holdersNotKnown: AppWords =
        "Lamplighter does not know yet which chat holds each copy, so none can be carried on or discarded."
    /// An empty list.
    public static let noCopies: AppWords = "No working copy."
    /// Opens a held copy's change.
    public static let seeTheChange: AppWords = "See the change"
    /// Opens the field for a new chat in a copy.
    public static let carryOn: AppWords = "Carry on"
    /// Opens a copy's change, where it is discarded.
    public static let discard: AppWords = "Discard"
    /// The new chat's first message.
    public static let firstMessage: AppWords = "What should Lamplighter do next in it?"
    /// Makes the new chat private.
    public static let privateChat: AppWords = "Private chat"
    /// Sends the first message.
    public static let send: AppWords = "Send"

    // A copy's change.
    /// After the copy's name in the title.
    public static let theChange: AppWords = ", the change"
    /// The line under the title.
    public static let changeLead: AppWords =
        "The copy's newest save against where it started. Every character you could not see is spelled out."
    /// Where the change's text came from.
    public static let theChangeLabel: AppWords = "The change, as the copy holds it"
    /// Above the discard.
    public static let discardLine: AppWords =
        "Discarding removes the copy, every save of it and its branches. To confirm, you type the copy's name again."
    /// The field the name is typed in.
    public static let copysName: AppWords = "The copy's name"
    /// Discards the copy.
    public static let discardThisCopy: AppWords = "Discard this copy"
}
