// The words of connecting an account: signing in, saying what Lamplighter may
// do there, and the page of an account that is connected. The steps of a
// sign-in are the service's own words, since they depend on what each
// company asks for.

import LinkRecords
import Words

/// The words of connecting an account.
public enum AccountWords {
    // Adding an account.
    /// The page's title.
    public static let add: AppWords = "Add an account"
    /// Over the choice of whose account it is, where a key is kept already.
    public static let whose: AppWords = "Whose account is it?"
    /// Somebody's whose key is not kept.
    public static let someoneElses: AppWords = "Another person or account"
    /// An app that isn't on offer.
    public static let notOffered: AppWords = "Lamplighter can't connect to this app"
    /// Goes back with nothing added.
    public static let cancel: AppWords = "Cancel"

    // Signing in.
    /// The title of a sign-in that is one press.
    static let signInTitle: AppWords = "Sign in"
    /// Who asks for the password.
    static func browserOpens(_ company: AppWords?) -> AppWords {
        let page: AppWords = company.map { "\($0)'s own page" } ?? "the sign-in page"
        return "Your browser opens " + page + ". Lamplighter never sees your password."
    }
    /// Before the steps that make a key, which are asked for once.
    static func firstTime(_ company: AppWords) -> AppWords {
        "The first time, " + company
            + " also asks you to make a key of your own. It takes about five minutes."
    }
    /// The same where it is an app and no key, as at Slack.
    static func firstTimeApp(_ company: AppWords) -> AppWords {
        "The first time, " + company
            + " also asks you to make an app of your own. It takes about five minutes."
    }
    /// Opens the page a step is done on.
    public static func openPage(_ company: AppWords?) -> AppWords {
        company.map { "Open \($0)" } ?? "Open the page"
    }
    /// The Mac did not open it.
    public static let pageNotOpened: AppWords = "The page didn't open. Try again."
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
    /// Under the steps, where a secret is typed.
    public static let keptInKeychain: AppWords = "Saved in your Mac's Keychain"

    // While a sign-in runs.
    /// Over the wait for the browser.
    public static let finishInBrowser: AppWords = "Continue in your browser"
    /// Under it.
    public static let comeBack: AppWords = "If you closed the tab, stop and sign in again."
    /// Under that, where a new key was made: only its own account gets in.
    static let useTheKeysAccount: AppWords =
        "If Google says access is blocked, stop and sign in again with the Google account you made the key with."
    /// The same where the key of an account that is there is used.
    static let pickAnotherAccount: AppWords =
        "If Google says access is blocked, you picked a different account. Stop, then pick Another person or account."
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

    // Saying what it may do.
    /// The page's title, for an account signed in to for the first time.
    public static let whatMayItDo: AppWords = "What may it do?"
    /// Before the name's field.
    public static let callIt: AppWords = "Call it"
    /// Over what only reads.
    public static let lookUps: AppWords = "Look things up"
    /// Over what changes something.
    public static let changes: AppWords = "Make changes"
    /// Approves the answers as they are picked.
    public static let allow: AppWords = "Allow"
    /// Why that can't be pressed with every answer at Never.
    public static let nothingAllowed: AppWords = "Pick Allow or Ask for at least one"
    /// The same with no name.
    public static let noName: AppWords = "Give it a name"
    /// How many tools a row has.
    public static func tools(_ count: Int) -> AppWords {
        count == 1 ? "1 tool" : "\(count) tools"
    }
    /// Opens the words behind a tool this app does not know, or one that
    /// changed.
    public static let details: AppWords = "Details"
    /// An account that offers no tool.
    public static let noTools: AppWords = "No tools available"
    /// An account whose server is down.
    public static let notAnswering: AppWords = "It isn't responding"

    // A connected account.
    /// Over when it is used.
    public static let usesIt: AppWords = "Lamplighter uses it"
    /// Opens the field for its name.
    public static let rename: AppWords = "Rename"
    /// What VoiceOver says of that field.
    public static let accountName: AppWords = "Account name"
    /// What VoiceOver says of its round mark, which opens the pictures.
    public static let changeIcon: AppWords = "Change icon"
    /// Goes back from a picture to the first letter of its name.
    public static let useLetter: AppWords = "Use letter"
    /// What VoiceOver calls each picture an account can have.
    public static let symbols: [AccountSymbol: AppWords] = [
        .briefcase: "Briefcase", .house: "House", .buildings: "Buildings",
        .school: "Graduation cap", .person: "Person", .people: "People",
        .heart: "Heart", .bank: "Bank", .bag: "Shopping bag", .plane: "Plane",
        .code: "Code", .flask: "Flask", .book: "Book", .palette: "Palette",
        .music: "Music", .camera: "Camera", .wrench: "Wrench", .leaf: "Leaf",
        .star: "Star", .flag: "Flag", .shield: "Shield", .bolt: "Lightning",
        .globe: "Globe", .lamp: "Lamp",
    ]
    /// What VoiceOver calls each colour it can have.
    public static let colours: [AccountColour: AppWords] = [
        .olive: "Olive", .plum: "Plum", .amber: "Amber", .teal: "Teal",
        .blue: "Blue", .rust: "Rust",
    ]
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
    /// An account in a state this app does not know.
    public static let unknownState: AppWords = "Update the app to see this account's status"
    /// An account that is not there any more.
    public static let notHere: AppWords = "This account isn't connected"

    // Disconnecting.
    /// Opens the question.
    public static let disconnect: AppWords = "Disconnect"
    /// What disconnecting does.
    public static let disconnectDoes: AppWords =
        "This signs you out and clears what you allowed."

    // An account that needs a new sign-in.
    /// Over an account that was signed out, or whose sign-in was refused.
    public static let signedOut: AppWords = "You need to sign in again"
    /// The same on the account's row, in a list.
    static let signedOutRow: AppWords = "Signed out"
    /// A server of the owner's own that was never signed in to.
    static let neverSignedIn: AppWords = "Not signed in"

    // An account's row in a list.
    /// Adds one more account of the app.
    public static let addOne: AppWords = "Add"
}
