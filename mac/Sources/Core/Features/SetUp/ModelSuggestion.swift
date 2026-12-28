// The model to suggest for this Mac's memory, and what is said about it.

import LinkRecords

/// What the step suggests, by this Mac's memory.
public enum ModelSuggestion: Sendable, Equatable {
    /// The memory is on its way.
    case looking
    /// It could not be read.
    case couldNotRead
    /// The model Lamplighter was tried with most, which needs a large Mac.
    case large(SuggestedModel)
    /// A smaller model, for a Mac with less memory.
    case small(SuggestedModel, memory: Int)
    /// This Mac has less memory than any model needs.
    case none(memory: Int, least: Int)
    /// The service downloads no model, as the trial copy.
    case notHere
}

/// The least memory for which the step speaks of the model as its own choice.
/// Under it, an account at a company answers better, and the step says so.
private let largeMacBytes = 48 * 1024 * 1024 * 1024

/// The suggestion from the read of this Mac's memory, by a service in this
/// state.
public func modelSuggestion(_ read: ReadState<ModelSuggestReturns>, state: WatcherState)
    -> ModelSuggestion
{
    if read.hasFailed { return state.isOnItsWay ? .looking : .couldNotRead }
    guard let answer = read.answer else { return .looking }
    guard let model = answer.suggested else {
        return answer.memoryBytes < answer.leastMemoryBytes
            ? .none(memory: answer.memoryBytes, least: answer.leastMemoryBytes) : .notHere
    }
    return answer.memoryBytes >= largeMacBytes
        ? .large(model) : .small(model, memory: answer.memoryBytes)
}

/// What the step says, and what its first button does.
public struct ModelSuggestionPage: Sendable, Equatable {
    /// What Lamplighter says.
    public let says: [MemoryPiece]
    /// The smaller line under it.
    public let detail: [MemoryPiece]?
    /// The model the first button takes. Nil where none is suggested, and
    /// ChatGPT comes first.
    public let model: SuggestedModel?

    /// The words of the first button.
    public var take: [MemoryPiece]? {
        model.map {
            let name = RecordText($0.short)
            return $0.here ? SetUpWords.use(name) : SetUpWords.download(name)
        }
    }
}

extension ModelSuggestion {
    /// The step's words, or nil while there is nothing to say yet.
    public var page: ModelSuggestionPage? {
        switch self {
        case .looking, .couldNotRead: nil
        case .large(let model):
            ModelSuggestionPage(
                says: SetUpWords.iWouldUse(RecordText(model.short)),
                detail: [
                    .words(
                        model.here
                            ? SetUpWords.isHere
                            : SetUpWords.isADownload(modelSizeWords(bytes: model.sizeBytes)))
                ],
                model: model)
        case .small(let model, let memory):
            ModelSuggestionPage(
                says: [.words(SetUpWords.adorable(memory))],
                detail: model.here
                    ? SetUpWords.fitsAndIsHere(RecordText(model.short))
                    : SetUpWords.fits(
                        RecordText(model.short), size: modelSizeWords(bytes: model.sizeBytes)),
                model: model)
        case .none(let memory, let least):
            ModelSuggestionPage(
                says: [.words(SetUpWords.sitThisOut)],
                detail: [.words(SetUpWords.tooLittle(memory, least: least))], model: nil)
        case .notHere:
            ModelSuggestionPage(says: [.words(SetUpWords.needAModel)], detail: nil, model: nil)
        }
    }
}
