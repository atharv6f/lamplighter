// Adding a model to this Mac: what the owner looks for on Hugging Face, and
// what can be downloaded of it. With nothing typed it is a short list of
// models that fit this Mac. A model file the owner has already is added by a
// step, which may read what they picked where the service may not.

import LinkRecords
import Observation
import Words

/// The sheet that adds a model, as one value.
public struct ModelAddState: Sendable, Equatable {
    /// What was found.
    public let found: ModelAddFound
    /// Whether "Download" may be pressed now.
    public let mayDownload: Bool
    /// Where "Choose a file…" is.
    public let file: ModelFileStage
}

/// Where adding a file the owner picked is.
public enum ModelFileStage: Sendable, Equatable {
    /// Not drawn: this page may not add one.
    case leftOut
    /// It can be pressed.
    case ready
    /// The file is being added, which takes long only from another disk.
    case adding
    /// It was not added, with why.
    case failed(StepSaying)
}

/// What a search on Hugging Face found.
public enum ModelAddFound: Sendable, Equatable {
    /// It is on its way.
    case looking
    /// Hugging Face did not answer, or the service did not.
    case couldNotLook
    /// The models found, best first.
    case listed([ModelAddRow])
    /// There are none, with why when a link was pasted.
    case nothing(AppWords)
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
    file: ModelFileStage, state: WatcherState, facts: LinkFacts?
) -> ModelAddState {
    let coming = Set((downloads.answer?.downloads ?? []).map(\.name))
    let found: ModelAddFound
    switch search {
    case .notAsked, .loading: found = .looking
    case .failed: found = .couldNotLook
    case .loaded(let answer) where answer.offers.isEmpty:
        found = .nothing(ModelAddWords.whyNone(answer.whyNone))
    case .loaded(let answer): found = .listed(answer.offers.map { row($0, coming: coming) })
    }
    return ModelAddState(
        found: found, mayDownload: state.maySend(Calls.modelDownload.row, offered: facts).sends,
        file: file)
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
    /// The path of the last model added, as the lists of models name it.
    public private(set) var added: String?
    @ObservationIgnored private let addStep: SettingsStepPress
    @ObservationIgnored private var isCanceled = false

    /// The presses of a sheet drawn from a source with this act runner and
    /// this step runner, with words typed already, as in a picture.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, typed: String = ""
    ) {
        self.typed = typed
        asked = typed
        download = acts?.control(for: Calls.modelDownload)
        addStep = SettingsStepPress(.modelAdd, steps: steps, from: source)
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

    /// Where adding a file is.
    public func fileStage(_ state: WatcherState) -> ModelFileStage {
        guard case .drawn(let stage) = addStep.control(state) else { return .leftOut }
        return switch stage {
        case .atRest, .asking, .ended(.done): .ready
        case .running: .adding
        case .ended(let outcome) where isCanceled || outcome.saying == nil: .ready
        case .ended(let outcome): .failed(ModelAddWords.whyNotAdded(outcome))
        }
    }

    /// The owner picked a model's file. True once it is among the models.
    public func add(file path: String) async -> Bool {
        isCanceled = false
        added = nil
        await addStep.run([.pickedFile(path)])
        guard case .ended(.done(let result)) = addStep.stage else { return false }
        if case .string(let name)? = result["name"] { added = name }
        return true
    }

    /// The owner pressed "Cancel" while a file is copied, or closed the sheet.
    public func cancelFile() async {
        isCanceled = true
        await addStep.stop()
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
    /// Nothing was found, and for a link why.
    static func whyNone(_ problem: LinkProblem?) -> AppWords {
        switch problem {
        case .noGguf?: "This model has no GGUF version, so it can't run on this Mac"
        case .notChat?: "Not a chat model"
        case .noSuch?: "No model at this link"
        default: "No models found"
        }
    }

    /// The search got no answer.
    public static let couldNotLook: AppWords = "Couldn't reach Hugging Face"
    /// Looks again.
    public static let tryAgain: AppWords = "Try again"

    /// Opens the Mac's file panel, for a model file the owner has.
    public static let chooseFile: AppWords = "Choose a file…"
    /// While it is added.
    public static let adding: AppWords = "Adding…"

    /// Why a file was not added: this app's own words for the reasons it
    /// knows, and what the step said for any other.
    static func whyNotAdded(_ outcome: StepOutcome) -> StepSaying {
        guard case .failed(let failure) = outcome else {
            return outcome.saying ?? .words(notAdded)
        }
        let words =
            whyNot[failure.reason]
            ?? SetModelsWords.unfit.words[UnfitReason(rawValue: failure.reason)]
        return words.map(StepSaying.words) ?? failure.saying
    }

    private static let notAdded: AppWords = "Couldn't add this file"
    private static let whyNot: [String: AppWords] = [
        "not_a_model": "Not a chat model",
        "not_first": "Choose this model's first file",
        "part_missing": "Part of this model is missing",
        "name_taken": "You have another model with this file name",
        "no_space": "Not enough disk space",
        "disk": "Couldn't save it to the disk",
    ]
}
