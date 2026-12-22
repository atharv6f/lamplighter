// "Try another model" as one value: the models on this Mac the owner can
// try, the last comparison of the one picked with the model in use, measure
// by measure, and the comparison while it runs. The contract runs the whole
// comparison, the day of steady use included, as one piece of long work, so
// the page has one control that starts it.

import LinkRecords
import Words

/// The page "Try another model".
public struct ModelTestState: Sendable, Equatable {
    /// The models the owner can pick.
    public let choices: [ModelTestChoice]
    /// The model picked, by its place in `choices`: nil with none to pick.
    public let picked: Int?
    /// The last comparison of the model picked.
    public let comparison: ModelTestComparison
    /// Whether the comparison may be started now.
    public let run: MaySend
    /// Where the act that starts it is.
    public let act: ActState
    /// The comparison this page started, while it runs and once it ended.
    public let work: SettingsWork<ModelComparison>?
    /// Whether "Stop" may be pressed while it runs.
    public let stop: MaySend
}

/// A model the owner can pick: drawn by its plain name when its settings
/// give one, and kept by its name in the settings for the presses.
public struct ModelTestChoice: Sendable, Equatable {
    /// The name, drawn.
    public let shown: RecordText
    let name: String
}

/// The last comparison of the model picked, as the read has it.
public enum ModelTestComparison: Sendable, Equatable {
    /// The comparisons are on their way.
    case loading
    /// The comparisons could not be read.
    case couldNotRead
    /// The model picked was never compared.
    case none
    /// Its last comparison.
    case shown(ModelTestShown)
}

/// One comparison, measure by measure.
public struct ModelTestShown: Sendable, Equatable {
    /// The model in use it was compared with.
    public let against: RecordText
    /// When it ran, in the owner's zone.
    public let when: AppWords
    /// One row a measure.
    public let rows: [ModelTestRow]
    /// How many hard requirements it met, of how many: "3 of 4".
    public let requirements: AppWords
    /// The answer of the rule fixed before it ran.
    public let verdict: ShownValue
}

/// One measure of a comparison.
public struct ModelTestRow: Sendable, Equatable {
    /// What was measured.
    public let measure: ShownValue
    /// The tried model's figure.
    public let tried: ModelTestFigure
    /// The model in use's figure.
    public let inUse: ModelTestFigure
}

/// A figure with its unit: no number is "Not run yet".
public struct ModelTestFigure: Sendable, Equatable {
    /// The number, written as the app writes numbers.
    public let number: AppWords?
    /// The unit, as the service gave it.
    public let unit: RecordText
}

/// What the page is built from beyond its presses.
public struct ModelTestInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The models, as the base read holds them.
    public let models: ReadState<ModelListReturns>
    /// The comparisons, as the page's read holds them.
    public let compared: ReadState<ModelComparedReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The long work the store holds.
    public let operations: [OperationId: LinkOperation]
    /// The zone times are drawn in.
    public let zone: DrawingZone

    /// Gathers the inputs.
    public init(
        state: WatcherState, models: ReadState<ModelListReturns>,
        compared: ReadState<ModelComparedReturns>, facts: LinkFacts?,
        operations: [OperationId: LinkOperation], zone: DrawingZone
    ) {
        self.state = state
        self.models = models
        self.compared = compared
        self.facts = facts
        self.operations = operations
        self.zone = zone
    }
}

/// The page from its inputs and its presses.
@MainActor public func modelTestState(_ inputs: ModelTestInputs, presses: ModelTestPresses)
    -> ModelTestState
{
    let names = modelNames(inputs)
    let picked = presses.picked ?? newestCompared(inputs) ?? names.first
    let started = presses.compare?.result?.operation.id
    let work = started.flatMap { inputs.operations[$0] }.map(SettingsWork<ModelComparison>.init)
    var stop: MaySend = .leftOut
    if case .running = work {
        stop = inputs.state.maySend(Calls.operationCancel.row, offered: inputs.facts)
    }
    return ModelTestState(
        choices: names.map {
            ModelTestChoice(shown: modelShown(named: $0, in: inputs.models), name: $0)
        },
        picked: picked.flatMap { names.firstIndex(of: $0) },
        comparison: comparison(of: picked, inputs),
        run: picked == nil
            ? .leftOut : inputs.state.maySend(Calls.modelCompare.row, offered: inputs.facts),
        act: presses.compare?.state ?? .ready, work: work, stop: stop)
}

/// The models the owner can try: those on this Mac, then any compared
/// before that the settings no longer list, each once.
private func modelNames(_ inputs: ModelTestInputs) -> [String] {
    var names: [String] = []
    if case .loaded(let answer) = inputs.models {
        names += answer.models.filter(\.onThisMac).map(\.name)
    }
    if case .loaded(let answer) = inputs.compared {
        names += answer.comparisons.map(\.model)
    }
    var seen = Set<String>()
    return names.filter { seen.insert($0).inserted }
}

private func newestCompared(_ inputs: ModelTestInputs) -> String? {
    guard case .loaded(let answer) = inputs.compared else { return nil }
    return answer.comparisons.first?.model
}

private func comparison(of picked: String?, _ inputs: ModelTestInputs) -> ModelTestComparison {
    switch inputs.compared {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        // The comparisons come newest first, so the first is the last run.
        guard let last = answer.comparisons.first(where: { $0.model == picked }) else {
            return .none
        }
        return .shown(
            ModelTestShown(
                against: modelShown(named: last.against, in: inputs.models),
                when: dayAndTime(last.ranAt.date, in: inputs.zone),
                rows: last.rows.map(row),
                requirements: "\(last.requirementsMet) of \(last.requirements)",
                verdict: ModelTestWords.verdict(last.verdict)))
    }
}

private func row(_ row: ComparisonRow) -> ModelTestRow {
    let unit = RecordText(row.unit)
    return ModelTestRow(
        measure: ModelTestWords.measure(row.measure),
        tried: ModelTestFigure(number: row.tried.map(modelTestFigure), unit: unit),
        inUse: ModelTestFigure(number: row.inUse.map(modelTestFigure), unit: unit))
}

/// A figure as the page writes it: a whole number with commas, and
/// otherwise rounded to one place after the point.
func modelTestFigure(_ figure: Double) -> AppWords {
    let tenths = Int((figure * 10).rounded())
    guard tenths % 10 != 0 else { return countWords(tenths / 10) }
    let sign: AppWords = tenths < 0 ? "-" : ""
    return sign + "\(countWords(abs(tenths) / 10)).\(abs(tenths) % 10)"
}
