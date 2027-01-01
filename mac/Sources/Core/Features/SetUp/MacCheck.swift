// The step that looks for a model on this Mac: what each of the three apps
// has, and the one model worth suggesting. It looks only after the owner
// pressed "Check".

import LinkRecords
import Words

/// What a house on the street says under its app's name.
public enum MacCheckLine: Sendable, Equatable {
    /// The app is not on this Mac, or not open, or has no model.
    case words(AppWords)
    /// The model it has.
    case model(RecordText)
}

/// One of the three apps, as a house.
public struct MacCheckHouse: Sendable, Equatable {
    /// The app.
    public let app: ModelApp
    /// What was found there. Nil before the owner asked, and while it looks.
    public let line: MacCheckLine?
    /// Whether the model to use is this app's, which lights the house.
    public let isLit: Bool
}

/// The model the check found and would use.
public struct FoundModel: Sendable, Equatable {
    /// Its name without its size, as in "You already have Qwen4".
    public let short: RecordText
    /// What picking it does.
    public let pick: ModelPick
}

/// Where the check is.
public enum MacCheckStage: Sendable, Equatable {
    /// The owner has not said yes yet, so nothing was looked at.
    case asking
    /// It is looking.
    case looking
    /// The service gave no answer.
    case couldNotRead
    /// A model that can be used.
    case found(FoundModel)
    /// No model, but this app is on the Mac and does not say what it has, for
    /// this reason.
    case unseen(ModelApp, WhyUnseen)
    /// No model that can be used.
    case nothing
}

/// Why an app on this Mac does not say which models it has.
public enum WhyUnseen: Sendable, Equatable {
    /// It is not open.
    case closed
    /// It is still starting.
    case starting
    /// It asks for a token of its own.
    case needsToken
    /// It answers in a way this version cannot read.
    case notReadable

    init?(_ state: ModelAppState) {
        switch state {
        case .ready: return nil
        case .closed: self = .closed
        case .loading: self = .starting
        case .needsToken: self = .needsToken
        default: self = .notReadable
        }
    }

    /// Whether it may pass by itself, so the app is looked at again.
    public var mayPass: Bool { self == .closed || self == .starting }
}

/// The step as one value.
public struct MacCheckState: Sendable, Equatable {
    /// Where it is.
    public let stage: MacCheckStage
    /// The three apps, in the order they stand on the street.
    public let houses: [MacCheckHouse]
    /// The line at the foot of the window.
    public let foot: AppWords
}

/// The apps that are looked in, in the order they stand on the street.
private let appsLookedIn: [ModelApp] = [.ollama, .lmStudio, .llamaCpp]

/// A model smaller than this is too weak to suggest. The owner can still pick
/// it later, among the models of the settings.
private let leastSuggestedBytes = 5_000_000_000

/// Builds the step. `asked` is whether the owner pressed "Check", and `state`
/// the service's: right after "Get started" it is still on its way.
public func macCheckState(
    asked: Bool, state: WatcherState, apps: ReadState<ModelOnAppsReturns>,
    memory: ReadState<ModelSuggestReturns>,
    models: ReadState<ModelListReturns>
) -> MacCheckState {
    guard asked else { return waiting(.asking) }
    if apps.hasFailed || memory.hasFailed || models.hasFailed {
        return waiting(state.isOnItsWay ? .looking : .couldNotRead)
    }
    guard let apps = apps.answer?.apps, let memory = memory.answer?.memoryBytes,
        let models = models.answer
    else { return waiting(.looking) }
    if let main = models.mainModel, main.onThisMac {
        return found(main: main, apps: apps, memory: memory)
    }
    let best = bestModel(in: apps, memory: memory)
    let stage: MacCheckStage =
        if let best {
            .found(
                FoundModel(
                    short: RecordText(shortModelName(best.model.shownName)),
                    pick: best.model.pick(in: best.app)))
        } else if let (app, why) = firstUnseen(in: apps) {
            .unseen(app, why)
        } else {
            .nothing
        }
    return MacCheckState(
        stage: stage,
        houses: appsLookedIn.map { house($0, in: apps, best: best) },
        foot: SetUpWords.hasMemory(memory, isEnough: best?.model.sizeBytes != nil))
}

private func waiting(_ stage: MacCheckStage) -> MacCheckState {
    MacCheckState(
        stage: stage, houses: appsLookedIn.map { MacCheckHouse(app: $0, line: nil, isLit: false) },
        foot: SetUpWords.whatIsChecked)
}

/// The step where the settings have a main model on this Mac already, as on a
/// Mac that was set up before.
private func found(main: Model, apps: [AppOnThisMac], memory: Int) -> MacCheckState {
    MacCheckState(
        stage: .found(
            FoundModel(short: RecordText(shortModelName(main.shownName)), pick: .named(main.name))
        ),
        houses: appsLookedIn.map { app in
            let itsModel = apps.first { $0.app == app }?.models.first { $0.model == main.name }
            return house(app, in: apps, best: itsModel.map { (app, $0) })
        },
        foot: SetUpWords.hasMemory(memory, isEnough: false))
}

/// The first app that does not say what it has. One that may yet say it by
/// itself comes before one that never will.
private func firstUnseen(in apps: [AppOnThisMac]) -> (ModelApp, WhyUnseen)? {
    let unseen = appsLookedIn.compactMap { app in
        apps.first { $0.app == app }.flatMap { WhyUnseen($0.state) }.map { (app, $0) }
    }
    return unseen.first { $0.1.mayPass } ?? unseen.first
}

private func house(
    _ app: ModelApp, in apps: [AppOnThisMac], best: (app: ModelApp, model: AppModel)?
) -> MacCheckHouse {
    if let best, best.app == app {
        return MacCheckHouse(app: app, line: .model(RecordText(best.model.shownName)), isLit: true)
    }
    guard let found = apps.first(where: { $0.app == app }) else {
        return MacCheckHouse(app: app, line: .words(SetUpWords.notInstalled), isLit: false)
    }
    let line: MacCheckLine =
        if let any = found.models.first {
            .model(RecordText(any.shownName))
        } else if let why = WhyUnseen(found.state) {
            .words(SetUpWords.unseenShort(why))
        } else {
            .words(SetUpWords.noModels)
        }
    return MacCheckHouse(app: app, line: line, isLit: false)
}

/// The model to suggest among all that are here: Qwen4 before any other, as
/// the one Lamplighter was tried with most, then the largest that this Mac's
/// memory can hold.
private func bestModel(in apps: [AppOnThisMac], memory: Int) -> (app: ModelApp, model: AppModel)? {
    let usable = apps.flatMap { app in app.models.map { (app: app.app, model: $0) } }.filter {
        $0.model.unfit == nil && fits($0.model.sizeBytes, in: memory)
    }
    func rank(_ model: AppModel) -> (Int, Int) {
        (model.shownName.lowercased().hasPrefix("qwen4") ? 1 : 0, model.sizeBytes ?? 0)
    }
    return usable.max { rank($0.model) < rank($1.model) }
}

/// Whether a model of this size runs in this memory with room for a chat and
/// the Mac's own work: a third more than its file. A size the app does not
/// say is taken to fit, since the owner put it there.
private func fits(_ size: Int?, in memory: Int) -> Bool {
    guard let size else { return true }
    return size >= leastSuggestedBytes && size + size / 3 <= memory
}

/// A model's name up to its size: "Qwen4" for "Qwen4 35B". A name with no
/// size stays whole.
func shortModelName(_ name: String) -> String {
    let words = name.split(separator: " ")
    guard
        let size = words.firstIndex(where: { word in
            guard let last = word.last, last == "B" || last == "b" else { return false }
            return Double(word.dropLast()) != nil
        }), size > words.startIndex
    else { return name }
    return words[..<size].joined(separator: " ")
}

extension ModelApp {
    /// The name on its house's sign.
    public var sign: AppWords { SetModelsWords.app.known(self) ?? "" }
}
