// "How the machinery ran": for the period picked, each model's speed and the
// time spent in it, the share of text a paid model read from its cache, the
// model on this Mac's first word, and the runs ended for repeating.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// How the machinery ran.
struct SetMachineryPage: View {
    let context: ScreenContext
    @State private var period = SetMachineryPeriod.today

    var body: some View {
        let loader = context.source.loader
        let params = period.params
        PlacePage(
            SetMachineryWords.title, back: { DeveloperBack(navigation: context.navigation) },
            lead: {
                HStack(spacing: Space.inCard) {
                    Phrase(SetMachineryWords.lead, .lead)
                    Spacer(minLength: 16)
                    periodPicker
                }
                .zIndex(1)
            }
        ) {
            Held({
                let listed = loader.state(Calls.modelList, ModelListParams())
                return loader.state(Calls.machineryGet, params).developerMapped {
                    setMachineryState($0, listed: listed)
                }
            }) { state in
                DeveloperReadView(state) {
                    Task { await loader.tryAgain(Calls.machineryGet, params) }
                } content: { machinery in
                    SetMachineryGroups(machinery: machinery)
                }
            }
        }
        .holdingRead(Calls.machineryGet, params, in: loader)
        .holdingRead(Calls.modelList, ModelListParams(), in: loader)
    }

    private var periodPicker: some View {
        DeveloperPicker {
            Text(verbatim: period.words.text)
        } entries: { close in
            ForEach(SetMachineryPeriod.allCases, id: \.self) { each in
                DeveloperPickEntry(chosen: each == period) {
                    period = each
                    close()
                } words: {
                    Phrase(each.words, .pairValue)
                }
            }
        }
    }
}

/// The groups: each model on this Mac, each paid model, then the runs.
private struct SetMachineryGroups: View {
    let machinery: SetMachineryState

    var body: some View {
        ForEach(Array(machinery.models.enumerated()), id: \.offset) { index, model in
            RowGroup(model.onThisMac ? SetMachineryWords.onThisMac : SetMachineryWords.paid) {
                SetMachineryRow(SetMachineryWords.model) {
                    RecordTextView(model.name, role: .said)
                }
                if model.onThisMac, let speed = model.speed {
                    SetMachineryRow(SetMachineryWords.speed) { Phrase(speed, .said) }
                }
                if let cached = model.cached {
                    SetMachineryRow(
                        SetMachineryWords.cached, detail: SetMachineryWords.cachedDetail
                    ) {
                        Phrase(cached, .said)
                    }
                }
                SetMachineryRow(SetMachineryWords.timeSpent, detail: model.calls) {
                    Phrase(model.waited, .said)
                }
                // The first word is the model on this Mac's, said once.
                if model.onThisMac, index == 0, let firstWord = machinery.firstWord {
                    SetMachineryRow(SetMachineryWords.firstWord, detail: firstWord.atFirst) {
                        Phrase(firstWord.now, .said)
                    }
                }
            }
        }
        RowGroup(SetMachineryWords.runs) {
            SetMachineryRow(SetMachineryWords.repeats, detail: SetMachineryWords.repeatsDetail) {
                Phrase(machinery.repeats, .said)
            }
            SetMachineryRow(SetMachineryWords.cuts, detail: SetMachineryWords.cutsDetail) {
                Phrase(machinery.cuts, .said)
            }
        }
    }
}

/// A row: what it measures, perhaps a line under it, and the value at its
/// right.
private struct SetMachineryRow<Value: View>: View {
    let title: AppWords
    let detail: AppWords?
    let value: Value

    init(_ title: AppWords, detail: AppWords? = nil, @ViewBuilder value: () -> Value) {
        self.title = title
        self.detail = detail
        self.value = value()
    }

    var body: some View {
        if let detail {
            ListRow {
                Text(verbatim: title.text)
            } detail: {
                Text(verbatim: detail.text)
            } trailing: {
                value
            }
        } else {
            ListRow {
                Text(verbatim: title.text)
            } trailing: {
                value
            }
        }
    }
}

/// The page's words.
private enum SetMachineryWords {
    static let title: AppWords = "How the machinery ran"
    static let lead: AppWords =
        "For people who like to see it. None of this is needed to get work done."
    static let onThisMac: AppWords = "The model on this Mac"
    static let paid: AppWords = "The paid model"
    static let model: AppWords = "Model"
    static let speed: AppWords = "Speed"
    static let cached: AppWords = "Cache hit rate"
    static let cachedDetail: AppWords =
        "The share of the text it was sent that it had read before. A paid model charges less"
        + " for it, and the model on this Mac answers sooner."
    static let timeSpent: AppWords = "Time spent in it"
    static let firstWord: AppWords = "First word after a cold start"
    static let runs: AppWords = "Runs"
    static let repeats: AppWords = "Ended for repeating itself"
    static let repeatsDetail: AppWords =
        "A model that makes the same call with the same result is warned at the third time and"
        + " stopped at the next."
    static let cuts: AppWords = "Requests that had older text cut"
    static let cutsDetail: AppWords = "Each cut is saved, with what was removed."
}
