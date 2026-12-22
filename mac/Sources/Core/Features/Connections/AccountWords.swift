// The words of connecting an account: signing in, choosing what Lamplighter
// may do there, and the page of an account that is connected. The steps of a
// sign-in are the service's own words, since they depend on what each
// company asks for.

import Words

/// The words of connecting an account.
public enum AccountWords {
    // The two steps at the top while an account is being connected.
    /// The first step.
    public static let signInStep: AppWords = "Sign in"
    /// The second step.
    public static let chooseStep: AppWords = "Choose what it can do"

    // Signing in.
    /// Opens the page a step is done on.
    public static func openPage(_ company: AppWords?) -> AppWords {
        company.map { "Open \($0)" } ?? "Open the page"
    }
    /// The sign-in's button.
    public static func signIn(_ company: AppWords?) -> AppWords {
        company.map { "Sign in with \($0)" } ?? "Sign in"
    }
    /// The button of a sign-in with a token, which opens no browser.
    public static let connect: AppWords = "Connect"
    /// The field for a client's id, by the name Google and Slack give it.
    public static let clientId: AppWords = "Client ID"
    /// The field for a client's secret, by the name Google gives it.
    public static let clientSecret: AppWords = "Client secret"
    /// The field for a token.
    public static let token: AppWords = "Token"
    /// The field for the day a token ends.
    public static let tokenEnds: AppWords = "Expires on"
    /// Under the steps.
    public static let keptInKeychain: AppWords = "Your sign-in is saved in your Mac's Keychain"
    /// Under the steps of a sign-in with a token.
    public static let tokenKeptInKeychain: AppWords =
        "The token is saved in your Mac's Keychain"

    // While a sign-in runs.
    /// Over the wait for the browser.
    public static let finishInBrowser: AppWords = "Continue in your browser"
    /// Under it.
    public static let comeBack: AppWords =
        "This page updates when you're done. If you closed the tab, stop and sign in again."
    /// Over the wait for a token to be tried.
    public static let tryingToken: AppWords = "Checking the token…"
    /// Over the wait for the tools, after a sign-in.
    public static let readingTools: AppWords = "Loading tools…"
    /// Ends the wait.
    public static let stop: AppWords = "Stop"
    /// A sign-in that did not work.
    public static let notSignedIn: AppWords = "The sign-in didn't finish"
    /// A sign-in that worked, with a service that does not take it.
    public static let noAnswer: AppWords = "You're signed in, but there's a problem"
    /// A sign-in pressed in the trial copy, which starts nothing on the Mac.
    public static let notInTrial: AppWords =
        "You can't sign in from the trial copy. Use the main app."
    /// A sign-in the service has not heard of.
    public static let notTold: AppWords = "You're signed in, but Lamplighter isn't running"
    /// Tells it, or asks an account that did not answer once more.
    public static let tryAgain: AppWords = "Try again"

    // Choosing.
    /// Over what only reads.
    public static let lookUps: AppWords = "Look things up"
    /// Over what changes something.
    public static let changes: AppWords = "Make changes"
    /// Under the changes, when it holds for all of them.
    public static let asksFirst: AppWords =
        "You'll be asked before each change, unless one of your rules allows it."
    /// Beside the buttons.
    public static let changeLater: AppWords = "You can change this later"
    /// Leaves the choice for later.
    public static let notNow: AppWords = "Not now"
    /// Approves what is switched on.
    public static let allow: AppWords = "Allow"
    /// Approves with everything switched off, which would allow nothing.
    public static let nothingOn: AppWords = "Turn on at least one"
    /// How many tools a row has.
    public static func tools(_ count: Int) -> AppWords {
        count == 1 ? "1 tool" : "\(count) tools"
    }
    /// An account that offers no tool.
    public static let noTools: AppWords = "No tools available"
    /// An account whose tools could not be read before the first choice.
    public static let notAnswering: AppWords =
        "It isn't responding, so there's nothing to choose from yet. Try again in a few minutes."

    // A connected account.
    /// Beside the title of an account that works.
    public static let connected: AppWords = "Connected"
    /// Over the example.
    public static let tryIt: AppWords = "Try asking"
    /// Starts a chat with the example in its box.
    public static let ask: AppWords = "Ask this"
    /// Over the sign-in.
    public static let signInLabel: AppWords = "Sign-in"
    /// Tries the sign-in.
    public static let check: AppWords = "Check"
    /// Signs in once more.
    public static let signInAgain: AppWords = "Sign in again"
    /// Signs in once more with a new token.
    public static let replaceToken: AppWords = "Replace token"
    /// An account whose server is down.
    public static let down: AppWords = "It isn't responding right now"
    /// An account in a state this app does not know.
    public static let unknownState: AppWords = "Update the app to see this account's status"
    /// An account that is not there any more.
    public static let notHere: AppWords = "This account isn't connected"

    // Disconnecting.
    /// Opens the question.
    public static let disconnect: AppWords = "Disconnect"
    /// Takes the question back.
    public static let keep: AppWords = "Cancel"
    /// What disconnecting does.
    public static let disconnectDoes: AppWords =
        "You'll be signed out, and what you allowed will be cleared."

    // An account that needs a new sign-in.
    /// Over an account that was signed out, or whose sign-in was refused.
    public static let signedOut: AppWords = "You need to sign in again"
    /// Under it.
    public static let choicesKept: AppWords =
        "It can't be used until then. What you allowed before is still saved."
}
