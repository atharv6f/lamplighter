// Adding a model to this Mac: what the owner looks for on Hugging Face, and
// what can be downloaded of it. With nothing typed it is a short list of
// models that fit this Mac.

import LinkRecords
import Observation
import Words

/// The sheet that adds a model, as one value.
public struct ModelAddState: Sendable, Equatable {
    /// What was found.
    public let found: ModelAddFound
    /// Whether "Download" may be pressed now.
    public let mayDownload: Bool
}

/// What a search on Hugging Face found.
public enum ModelAddFound: Sendable, Equatable {
    /// It is on its way.
    case looking
    /// Hugging Face did not answer, or the service did not.
    case couldNotLook
    /// The models found, best first. Empty for none.
    case listed([ModelAddRow])
}

/// One model found.
public struct ModelAddRow: Sendable, Equatable {
    /// Its name.
    public let name: RecordText
    /// What it takes on the disk.
    public let size: AppWords
    /// Why it cannot be used, or that it is here already. Such a row has no
    /// "Download".
    public let why: AppWords?
    /// Its repository on Hugging Face.
    public let repo: String
    /// Its first file there.
    public let file: String
}

/// The sheet from what the search gave and the downloads going on.
public func modelAddState(
    _ search: ReadState<ModelSearchReturns>, downloads: ReadState<ModelDownloadsReturns>,
    state: WatcherState, facts: LinkFacts?
) -> ModelAddState {
    let coming = Set((downloads.answer?.downloads ?? []).map(\.name))
    let found: ModelAddFound
    switch search {
    case .notAsked, .loading: found = .looking
    case .failed: found = .couldNotLook
    case .loaded(let answer): found = .listed(answer.offers.map { row($0, coming: coming) })
    }
    return ModelAddState(
        found: found, mayDownload: state.maySend(Calls.modelDownload.row, offered: facts).sends)
}

private func row(_ offer: ModelOffer, coming: Set<String>) -> ModelAddRow {
    let why: AppWords? =
        if offer.here {
            ModelAddWords.here
        } else if coming.contains(offer.name) {
            ModelAddWords.coming
        } else {
            offer.unfit.map { SetModelsWords.unfit.words[$0] ?? ModelAddWords.cannotUse }
        }
    return ModelAddRow(
        name: RecordText(offer.label), size: modelSizeWords(bytes: offer.sizeBytes), why: why,
        repo: offer.repo, file: offer.file)
}

/// The presses of the sheet that adds a model, kept while it is open.
@MainActor @Observable public final class ModelAddPresses {
    /// What the owner typed.
    public var typed: String
    /// What was last looked for: what was typed, once the owner stopped.
    public private(set) var asked: String
    /// The act that starts a download. None on a source that takes no act.
    public let download: ActControl<ModelDownloadParams, ModelDownloadReturns>?

    /// The presses of a sheet drawn from a source with this act runner, with
    /// words typed already, as in a picture.
    public init(acts: ActRunner?, typed: String = "") {
        self.typed = typed
        asked = typed
        download = acts?.control(for: Calls.modelDownload)
    }

    /// The owner stopped typing: what they typed is looked for. The words go
    /// to Hugging Face, so half of a word is not sent.
    public func stoppedTyping() {
        asked = typed
    }

    /// The owner pressed "Download" on a model. True once its download
    /// started.
    public func get(_ row: ModelAddRow) async -> Bool {
        await download?.press(ModelDownloadParams(repo: row.repo, file: row.file))
        return download?.state == .done
    }
}

/// The sheet's words.
public enum ModelAddWords {
    /// The sheet's title.
    public static let title: AppWords = "Add a model"
    /// Closes the sheet with nothing downloaded.
    public static let cancel: AppWords = "Cancel"
    /// In the field while it is empty.
    public static let search: AppWords = "Search Hugging Face or paste a link"
    /// Downloads a model.
    public static let download: AppWords = "Download"
    /// A model that is here already.
    public static let here: AppWords = "On this Mac"
    /// A model on its way already.
    public static let coming: AppWords = "Downloading"
    /// A model that cannot be used, for a reason this app does not know.
    public static let cannotUse: AppWords = "Can't be used"
    /// While the search is on its way.
    public static let looking: AppWords = "Searching…"
    /// Nothing was found.
    public static let nothing: AppWords = "No models found"
    /// The search got no answer.
    public static let couldNotLook: AppWords = "Couldn't reach Hugging Face"
    /// Looks again.
    public static let tryAgain: AppWords = "Try again"
}
