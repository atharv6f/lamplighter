// The models page as one value: the models on this Mac with whether each
// answers, the paid model's switch and its key, and which model does the
// work that is not private. With only the model on this Mac chosen, the
// page is "SetModelsLocal": the money and the key are taken out, not
// greyed out.

import LinkRecords
import Words

/// The models page.
public struct SetModelsState: Sendable, Equatable {
    /// The page's models and choice, as the read has them.
    public let shown: SetModelsShown
    /// Whether "Try another model" is drawn: its page opens.
    public let tryAnother: Bool
}

/// The models and the choice, as the read has them.
public enum SetModelsShown: Sendable, Equatable {
    /// The models are on their way.
    case loading
    /// The models could not be read.
    case couldNotRead
    /// The models, and what the owner can change.
    case listed(SetModelsListed)
}

/// The page once the models are read.
public struct SetModelsListed: Sendable, Equatable {
    /// The models on this Mac, in the service's order.
    public let onThisMac: [SetModelsLocal]
    /// Whether a paid model does any work: the switch "Use a paid model".
    /// Off is the page "SetModelsLocal".
    public let usesPaid: Bool
    /// Whether the paid model's key is in the Keychain: nil with no paid
    /// model in the settings.
    public let keySet: Bool?
    /// Whether "Replace" on the key's row is drawn: the page that adds a
    /// secret opens and the source may put one.
    public let replaceKey: Bool
    /// What the work that is not private uses: nil when the routes were
    /// written by hand into something else.
    public let choice: RouteChoice?
    /// Whether the switch and the choice may be changed now.
    public let choose: MaySend
    /// Where the last choice's act is.
    public let act: ActState
}

/// One model on this Mac.
public struct SetModelsLocal: Sendable, Equatable {
    /// Its plain name, or its name in the settings when they give none.
    public let name: RecordText
    /// Whether its server answers now, and since when it has not.
    public let answer: SetModelsAnswer
}

/// Whether a model on this Mac answers.
public enum SetModelsAnswer: Sendable, Equatable {
    /// It answers now.
    case answering
    /// It does not, since this time of the day when the service says.
    case notAnswering(since: AppWords?)
    /// The service has not said.
    case notKnown
}

/// What the models page is built from beyond its presses.
public struct SetModelsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The models, as the base read holds them.
    public let models: ReadState<ModelListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The zone times are drawn in.
    public let zone: DrawingZone
    /// Whether the gate opens "Try another model".
    public let modelTestOpens: Bool
    /// Whether the page that adds a secret opens and the source may put one.
    public let secretAddOpens: Bool

    /// Gathers the inputs.
    public init(
        state: WatcherState, models: ReadState<ModelListReturns>, facts: LinkFacts?,
        zone: DrawingZone, modelTestOpens: Bool, secretAddOpens: Bool
    ) {
        self.state = state
        self.models = models
        self.facts = facts
        self.zone = zone
        self.modelTestOpens = modelTestOpens
        self.secretAddOpens = secretAddOpens
    }
}

/// The models page from its inputs and the act that changes the choice.
@MainActor public func setModelsState(_ inputs: SetModelsInputs, presses: SetModelsPresses)
    -> SetModelsState
{
    let shown: SetModelsShown
    switch inputs.models {
    case .notAsked, .loading: shown = .loading
    case .failed: shown = .couldNotRead
    case .loaded(let answer):
        let paid = answer.models.first { !$0.onThisMac }
        shown = .listed(
            SetModelsListed(
                onThisMac: answer.models.filter(\.onThisMac).map { local($0, inputs.zone) },
                usesPaid: answer.choice != .thisMacOnly,
                keySet: paid.map { $0.keySet == true },
                replaceKey: paid != nil && inputs.secretAddOpens,
                choice: answer.choice,
                choose: inputs.state.maySend(Calls.modelChoose.row, offered: inputs.facts),
                act: presses.choose?.state ?? .ready))
    }
    return SetModelsState(shown: shown, tryAnother: inputs.modelTestOpens)
}

private func local(_ model: Model, _ zone: DrawingZone) -> SetModelsLocal {
    let answer: SetModelsAnswer
    switch model.up {
    case true?: answer = .answering
    case false?: answer = .notAnswering(since: model.downSince.map { clockTime($0.date, in: zone) })
    case nil: answer = .notKnown
    }
    return SetModelsLocal(name: modelShown(model), answer: answer)
}
