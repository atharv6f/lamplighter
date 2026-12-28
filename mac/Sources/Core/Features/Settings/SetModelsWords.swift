// The models page's words. A row is its label and what it holds: a line under
// it stands only where the owner could not guess what the row does, or where
// something cannot be used, with why.

import LinkRecords
import Words

/// The models page's words.
public enum SetModelsWords {
    /// The page's title.
    public static let title: AppWords = "Models"
    /// The first group's label.
    public static let newChats: AppWords = "New chats"
    /// The model that chats and jobs start on.
    public static let main: AppWords = "Main model"
    /// How much the models of new chats think.
    public static let thinking: AppWords = "Thinking"
    /// How long the answers in new chats are.
    public static let answers: AppWords = "Answers"
    /// The model that takes over.
    public static let backup: AppWords = "Backup model"
    /// Under it.
    public static let backupDetail: AppWords = "Used if the main model can't finish"
    /// The same while the main model is on this Mac and the backup isn't.
    public static let backupAsks: AppWords = "Lamplighter asks before using it"
    /// A use with no model.
    public static let none: AppWords = "None"
    /// Opens the list for a use that has a model.
    public static let change: AppWords = "Change"
    /// Opens it for one that has none.
    public static let choose: AppWords = "Choose"

    /// The second group's label.
    public static let accounts: AppWords = "Accounts"
    /// How an account is used.
    public static let apiKey: AppWords = "API key"
    /// The same, for a server that asks for none.
    public static let noKey: AppWords = "No API key"
    /// How the owner's ChatGPT plan is used.
    public static let plan: AppWords = "ChatGPT plan"
    /// In its place, once that sign-in has ended.
    public static let signedOut: AppWords = "Signed out"
    /// Opens the sheet that signs in to it again.
    public static let signIn: AppWords = "Sign in"
    /// In its place, for a key the company refuses.
    public static let rejected: AppWords = "Key rejected"
    /// Opens the sheet that adds an account.
    public static let addAccount: AppWords = "Add an account"
    /// Takes an account's key out of the Keychain.
    public static let remove: AppWords = "Remove"
    /// The card before a removal, under the account's own row.
    public static func removeCard(_ account: AccountTitle) -> AppWords {
        switch account {
        case .words(let company): "Remove your \(company) key from the Keychain?"
        case .record: "Remove this key from the Keychain?"
        }
    }
    /// While the removal runs.
    public static let removing: AppWords = "Removing…"
    /// The card before the sign-in to a ChatGPT plan is ended.
    public static let signOutCard: AppWords = "Sign out of ChatGPT?"
    /// Its yes.
    public static let signOut: AppWords = "Sign out"
    /// While that runs.
    public static let signingOut: AppWords = "Signing out…"
    /// Before the name of the newest model of an account just added.
    public static let useBefore: AppWords = "Use"
    /// After it.
    public static let useAfter: AppWords = "as your main model?"
    /// Leaves the main model as it is.
    public static let notNow: AppWords = "Not now"
    /// Makes the newest model the main one.
    public static let switchTo: AppWords = "Switch"

    /// The third group's label.
    public static let onThisMac: AppWords = "On this Mac"
    /// Opens the sheet that adds a model.
    public static let addModel: AppWords = "Add a model"
    /// Stops a download.
    public static let cancel: AppWords = "Cancel"
    /// Opens a model's menu.
    public static let more: AppWords = "More about this model"
    /// Gives a model another name.
    public static let rename: AppWords = "Rename"
    /// What VoiceOver calls the field it is renamed in.
    public static let modelName: AppWords = "Model name"
    /// Deletes a downloaded model.
    public static let delete: AppWords = "Delete"
    /// Starts a failed download again.
    public static let tryAgain: AppWords = "Try again"
    /// The question before a model's file is deleted.
    public static let deleteCard: AppWords = "Delete this model from your Mac?"
    /// A model whose app is not open.
    public static let notRunning: AppWords = "Not running"
    /// A model its app no longer has.
    public static let notFound: AppWords = "Not found"
    /// A download that waits for the network.
    public static let waiting: AppWords = "Waiting for the network"
    /// A download that failed with a reason this app does not know.
    public static let failed: AppWords = "Couldn't download"

    /// What runs a model on this Mac.
    public static let app = WordTable<ModelApp>([
        .ollama: "Ollama",
        .lmStudio: "LM Studio",
        .llamaCpp: "llama.cpp",
        .lamplighter: "Downloaded",
    ])

    /// Why a model cannot be used.
    public static let unfit = WordTable<UnfitReason>([
        .notOnThisMac: "Runs on another computer",
        .noTools: "Can't use tools",
        .smallWindow: "Context window too small",
        .tooBig: "Too big for this Mac",
        .needsAccount: "Needs a Hugging Face account",
    ])

    /// Why a download failed.
    public static let problem = WordTable<DownloadProblem>([
        .noSpace: "Not enough disk space",
        .gone: "No longer on Hugging Face",
        .needsAccount: "Needs a Hugging Face account",
        .damaged: "The download was damaged",
        .disk: "Couldn't save it to the disk",
        .fault: "Couldn't download",
    ])

    /// Where a download stands: its row draws how much is here instead.
    public static let downloadState = WordTable<DownloadState>(
        neverShown: "A download's row says how much of it is here, or why it stopped")
    /// What an app on this Mac says of itself: only its models are drawn.
    public static let appState = WordTable<ModelAppState>(
        neverShown: "The page lists models; an app with none to give has no row")
    /// What a model is used for: each use has its own row.
    public static let use = WordTable<ModelUse>(
        neverShown: "Each use is a row of its own, with its own label")
}
