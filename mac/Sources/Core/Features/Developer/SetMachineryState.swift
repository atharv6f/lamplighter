// "How the machinery ran": for each model, its calls, the time spent waiting
// for it and its speed, the share of text a paid model read from its cache,
// the wait for the first word of the model on this Mac, and the runs that
// ended for repeating themselves or had older text cut.

import LinkRecords
import Words

/// The days the page counts.
public enum SetMachineryPeriod: Sendable, CaseIterable {
    case today, lastSevenDays, lastThirtyDays

    /// The period's words in its menu.
    public var words: AppWords {
        switch self {
        case .today: "Today"
        case .lastSevenDays: "The last 7 days"
        case .lastThirtyDays: "The last 30 days"
        }
    }

    /// The read's params: how many days back the service counts.
    public var params: MachineryGetParams {
        switch self {
        case .today: MachineryGetParams(days: 1)
        case .lastSevenDays: MachineryGetParams(days: 7)
        case .lastThirtyDays: MachineryGetParams(days: 30)
        }
    }
}

/// What the page draws.
public struct SetMachineryState: Sendable, Equatable {
    /// One group for each model the period used, the models on this Mac
    /// first.
    public let models: [SetMachineryModel]
    /// The wait for the first word of the model on this Mac, when it was
    /// measured.
    public let firstWord: SetMachineryFirstWord?
    /// Runs ended for repeating themselves.
    public let repeats: AppWords
    /// Times older text was cut or summarised.
    public let cuts: AppWords
}

/// One model's share of the period.
public struct SetMachineryModel: Sendable, Equatable {
    /// Whether it runs on this Mac.
    public let onThisMac: Bool
    /// The model's name, as the service gives it.
    public let name: RecordText
    /// "58 calls".
    public let calls: AppWords
    /// The time spent waiting for it: "3 min 32 s".
    public let waited: AppWords
    /// Tokens received for each second waited: "31 tokens a second". Nil
    /// when no time was spent.
    public let speed: AppWords?
    /// For a paid model, the share of the text it was sent that it read from
    /// its cache: "91%". Nil for the model on this Mac, which has no cache
    /// price, and when nothing was sent.
    public let cached: AppWords?
}

/// The wait for the model on this Mac's first word.
public struct SetMachineryFirstWord: Sendable, Equatable {
    /// Now: "About 1.2 seconds".
    public let now: AppWords
    /// When it was first measured, when the service knows.
    public let atFirst: AppWords?
}

/// The page, from the read's answer and the models the settings list. A
/// model the list names is on this Mac as the list says; one it does not
/// name, or any while the list is not read, is on this Mac when its calls
/// had no price.
public func setMachineryState(
    _ answer: MachineryGetReturns, listed: ReadState<ModelListReturns> = .notAsked
) -> SetMachineryState {
    var onThisMac: [String: Bool] = [:]
    if case .loaded(let list) = listed {
        for model in list.models { onThisMac[model.name] = model.onThisMac }
    }
    let models = answer.models.map { model in
        setMachineryModel(model, onThisMac: onThisMac[model.model] ?? (model.cost == nil))
    }
    return SetMachineryState(
        models: models.filter(\.onThisMac) + models.filter { !$0.onThisMac },
        firstWord: answer.firstWordSeconds.map { now in
            SetMachineryFirstWord(
                now: "About " + seconds(now),
                atFirst: answer.firstWordSecondsAtFirst.map {
                    "About " + seconds($0) + " when it was first measured"
                })
        },
        repeats: countWords(answer.repeats), cuts: countWords(answer.cuts))
}

private func setMachineryModel(_ model: ModelDay, onThisMac: Bool) -> SetMachineryModel {
    SetMachineryModel(
        onThisMac: onThisMac, name: RecordText(model.model),
        calls: countWords(model.calls) + (model.calls == 1 ? " call" : " calls"),
        waited: developerDuration(model.seconds),
        speed: model.seconds > 0
            ? "\(countWords(Int((Double(model.tokensOut) / model.seconds).rounded()))) tokens a second"
            : nil,
        cached: !onThisMac && model.tokensIn > 0
            ? "\(Int((Double(model.tokensCached) * 100 / Double(model.tokensIn)).rounded()))%"
            : nil)
}

/// A wait in seconds to one decimal: "1.2 seconds".
private func seconds(_ value: Double) -> AppWords {
    let tenths = Int((value * 10).rounded())
    return "\(countWords(tenths / 10)).\(tenths % 10) seconds"
}

/// A time spent, in whole seconds: "42 s", "3 min 32 s", "2 h 5 min".
func developerDuration(_ value: Double) -> AppWords {
    let total = Int(value.rounded())
    let hours = total / 3_600
    let minutes = total % 3_600 / 60
    if hours > 0 { return "\(countWords(hours)) h \(minutes) min" }
    if minutes > 0 { return "\(minutes) min \(total % 60) s" }
    return "\(total) s"
}
