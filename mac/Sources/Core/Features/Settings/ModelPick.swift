// The one list of models, as the owner picks from it: those on this Mac, then
// the models of each account. The Models page opens it for the main model and
// for the backup, and the menu beside the send button for one chat.
//
// An account can offer hundreds of models. All of them are there to scroll to,
// and what is typed looks through them.

import Foundation
import LinkRecords
import Words

/// A model picked from the list, by what the service calls it.
public enum ModelPick: Sendable, Hashable {
    /// A model the settings name already.
    case named(String)
    /// A model of an app on this Mac, or a file on it.
    case onThisMac(ModelApp, String)
    /// A model of an account: the account's name, then the model's.
    case ofAccount(String, String)
    /// No model, which only the backup may have.
    case none
}

/// One model on the list.
public struct ModelPickRow: Sendable, Hashable {
    /// Its name, or nil for "None".
    public let name: RecordText?
    /// Where it is, in a list whose groups do not say so: on this Mac, or the
    /// account, for a name that two of them have.
    public var place: AccountTitle?
    /// Why it would not answer now, for a model on this Mac.
    public let away: AppWords?
    /// What it did badly when it was tested, for a model on this Mac.
    public var weak: AppWords?
    /// Whether it is the one in use now.
    public let isChosen: Bool
    /// What picking it does.
    public let pick: ModelPick
}

/// The models of one account, or those on this Mac.
public struct ModelPickGroup: Sendable, Hashable {
    /// The account's company, or "On this Mac". None over "None".
    public let title: AccountTitle?
    /// Its models, newest first.
    public let rows: [ModelPickRow]
}

/// The list as it is drawn.
public struct ModelPickList: Sendable, Equatable {
    /// Its groups, each with a model or more.
    public let groups: [ModelPickGroup]
    /// Whether it is long enough to need its search box.
    public let isLong: Bool
}

/// What the list is made from: what the service says of the models.
struct ModelSources {
    let models: ModelListReturns
    let providers: [ModelProvider]
    /// The apps on this Mac that run models, or nil until they were asked.
    let apps: [AppOnThisMac]?
    let downloads: [ModelDownload]
    /// The tests of the models on this Mac.
    let tests: [LocalModelTest]

    /// What the apps offer, by app.
    var offered: [(app: ModelApp, model: AppModel)] {
        (apps ?? []).flatMap { app in app.models.map { (app.app, $0) } }
    }

    /// Why a model that no app offers now would not answer, or nil when
    /// nothing says so.
    func whyAway(_ model: Model) -> AppWords? {
        if let runs = model.app, runs != .lamplighter, let apps {
            switch apps.first(where: { $0.app == runs })?.state {
            case nil, .closed?: return SetModelsWords.notRunning
            // It runs, and no longer has the model.
            case .ready?: return SetModelsWords.notFound
            default: break
            }
        }
        return model.up == false ? SetModelsWords.notRunning : nil
    }
}

/// The list for one use, looked through with what the owner typed.
func modelPickList(for use: ModelUse, from sources: ModelSources, typed: String) -> ModelPickList {
    let chosen = sources.models.model(for: use)
    // The main model cannot be its own backup.
    let left = use == .backup ? sources.models.main : nil
    let groups = everyGroup(sources).map { $0.leaving(out: left.map { [$0] } ?? []) }
    let words = typed.lowercased().split(separator: " ")
    let shown = groups.compactMap { $0.shown(words: words, chosen: chosen) }
    let none = ModelPickRow(
        name: nil, away: nil, isChosen: chosen == nil, pick: .none)
    let first = use == .backup && words.isEmpty ? [ModelPickGroup(title: nil, rows: [none])] : []
    return ModelPickList(
        groups: first + shown,
        isLong: groups.reduce(0) { $0 + $1.models.count } > longestWithoutSearch)
}

/// Every model, for the menu beside the send button: those the owner uses
/// most, then the others of this Mac and of each account. `mostUsed` has the
/// names of models in the settings, the most used first.
func answerModels(chosen: String, mostUsed: [String], _ sources: ModelSources) -> ModelPickList {
    let groups = everyGroup(sources)
    let offers = groups.flatMap { group in group.models.map { (group: group, model: $0) } }
    let models = sources.models
    let offered = Set(offers.compactMap(\.model.inSettings))
    // One in use is shown also while it would not answer.
    let inUse = [chosen, models.main, models.backup]
    let shown = models.models.filter { $0.canAnswer || inUse.contains($0.name) }.map(\.name)
    var names: [String] = []
    // The main model and its backup are there for someone with no chats yet.
    for name in mostUsed + [models.main, models.backup].compactMap(\.self) {
        guard names.count < mostUsedShown, shown.contains(name), !names.contains(name)
        else { continue }
        names.append(name)
    }
    // One that only the settings name would be nowhere else.
    names += shown.filter { !names.contains($0) && !offered.contains($0) }
    let first = names.compactMap { name -> ModelPickRow? in
        guard let model = models.listed(name) else { return nil }
        let offer = offers.first { $0.model.inSettings == name }
        let label = offer?.model.label ?? model.shownName
        let isShared = offers.filter { $0.model.label == label }.count > 1
        return ModelPickRow(
            name: RecordText(label),
            place: model.onThisMac
                ? .words(ModelPickWords.onThisMac) : isShared ? offer?.group.title : nil,
            away: offer?.model.away ?? (model.onThisMac ? sources.whyAway(model) : nil),
            weak: offer?.model.weak, isChosen: name == chosen, pick: .named(name))
    }
    let others = groups.compactMap { group in
        group.leaving(out: names).shown(words: [], chosen: chosen)
    }
    return ModelPickList(
        groups: (first.isEmpty ? [] : [ModelPickGroup(title: nil, rows: first)]) + others,
        isLong: offers.count > longestWithoutSearch)
}

/// The model an account's owner is asked about once the account is added: its
/// newest, unless that is the main model already.
func newestModel(of account: String, _ sources: ModelSources) -> ModelPickRow? {
    let offers = accountGroups(sources).first { $0.account == account }
    guard let newest = offers?.models.first,
        newest.inSettings == nil || newest.inSettings != sources.models.main
    else { return nil }
    return newest.row(chosen: nil)
}

/// The models on this Mac that can be picked, those that are here before
/// those on their way.
func modelsOnThisMac(_ sources: ModelSources) -> [ModelPickRow] {
    onThisMacGroup(sources).models.map { $0.row(chosen: nil) }
}

/// A list of this many models is read at a glance.
private let longestWithoutSearch = 4
/// How many models the menu has over the others, for being used most.
private let mostUsedShown = 5

/// One model that can be picked, before it is known which are shown.
private struct Offer {
    let label: String
    /// Its name in the settings, once it has been used.
    let inSettings: String?
    var away: AppWords?
    var weak: AppWords?
    let pick: ModelPick

    func row(chosen: String?) -> ModelPickRow {
        ModelPickRow(
            name: RecordText(label), away: away, weak: weak,
            isChosen: inSettings != nil && inSettings == chosen, pick: pick)
    }
}

/// The models of one account or of this Mac.
private struct Offers {
    let title: AccountTitle
    /// The title, to look through.
    let text: String
    /// The account's name. Nil for this Mac.
    var account: String?
    let models: [Offer]

    /// The same without these models of the settings.
    func leaving(out names: [String]) -> Offers {
        Offers(
            title: title, text: text, account: account,
            models: models.filter { model in
                model.inSettings.map { !names.contains($0) } ?? true
            })
    }

    /// What is drawn of them: every one that holds each word typed. Nil for
    /// none.
    func shown(words: [Substring], chosen: String?) -> ModelPickGroup? {
        let shown = models.filter { model in
            let text = "\(model.label) \(self.text)".lowercased()
            return words.allSatisfy(text.contains)
        }
        return shown.isEmpty
            ? nil : ModelPickGroup(title: title, rows: shown.map { $0.row(chosen: chosen) })
    }
}

/// The groups, in the order they are drawn. This Mac's few models come before
/// an account's many.
private func everyGroup(_ sources: ModelSources) -> [Offers] {
    [onThisMacGroup(sources)] + accountGroups(sources)
}

private func accountGroups(_ sources: ModelSources) -> [Offers] {
    sources.providers.map { provider in
        Offers(
            title: provider.titleInList,
            text: "\(provider.label) \(provider.isPlan ? ChatGptPlan.company.text : "")",
            account: provider.name,
            models: provider.models.map { model in
                Offer(
                    label: model.label, inSettings: model.model,
                    pick: model.model.map(ModelPick.named) ?? .ofAccount(provider.name, model.name))
            })
    }
}

private func onThisMacGroup(_ sources: ModelSources) -> Offers {
    let names = NamesOnThisMac(sources)
    let found = sources.offered.filter { $0.model.unfit == nil }.map { app, model in
        Offer(
            label: names.of(model, in: app), inSettings: model.model,
            weak: sources.tests.of(ModelOnThisMac(app: app, name: model.name))?.weak,
            pick: model.pick(in: app))
    }
    // A model can be picked while it downloads: a chat waits for it.
    let coming = sources.downloads.filter { $0.state != .failed }.map { model in
        Offer(
            label: model.label, inSettings: model.model, pick: model.pick)
    }
    let others = namedOnly(sources).map { model in
        Offer(
            label: names.ofSettings(model), inSettings: model.name,
            away: sources.whyAway(model),
            weak: model.servedByScripts.flatMap(sources.tests.of)?.weak,
            pick: .named(model.name))
    }
    return Offers(
        title: .words(ModelPickWords.onThisMac), text: ModelPickWords.onThisMac.text,
        models: found + others + coming)
}

extension ModelProvider {
    /// Its title in a list, where the plan stands beside the same company's key.
    var titleInList: AccountTitle { isPlan ? .words(ModelPickWords.plan) : title }
}

extension AppModel {
    /// What picking it does: the settings may name it already.
    func pick(in app: ModelApp) -> ModelPick {
        model.map(ModelPick.named) ?? .onThisMac(app, name)
    }
}

extension ModelDownload {
    /// What picking it does: the settings may name it already.
    var pick: ModelPick { model.map(ModelPick.named) ?? .onThisMac(.lamplighter, name) }
}

/// The models on this Mac that only the settings name: one whose app is not
/// open, or one Lamplighter starts itself. One that was never downloaded, or
/// was deleted, is not on this Mac.
func namedOnly(_ sources: ModelSources) -> [Model] {
    let shown = Set(
        sources.offered.compactMap(\.model.model) + sources.downloads.compactMap(\.model))
    return sources.models.models.filter {
        $0.onThisMac && $0.canAnswer && !shown.contains($0.name)
    }
}

/// The names of the models on this Mac. Two may have one name, such as a file
/// and the same model in Ollama: each then has after it where it is from.
struct NamesOnThisMac {
    private let shared: Set<String>

    init(_ sources: ModelSources) {
        let all =
            sources.offered.map(\.model.shownName)
            + namedOnly(sources).map(\.shownName) + sources.downloads.map(\.label)
        shared = Set(Dictionary(grouping: all) { $0 }.filter { $0.value.count > 1 }.keys)
    }

    /// The name of a model an app offers.
    func of(_ model: AppModel, in app: ModelApp) -> String {
        told(model.shownName, from: SetModelsWords.app.known(app)?.text)
    }

    /// The name of a model that only the settings name, by its name there.
    func ofSettings(_ model: Model) -> String {
        told(model.shownName, from: model.name)
    }

    private func told(_ name: String, from place: String?) -> String {
        guard shared.contains(name), let place else { return name }
        return "\(name) (\(place))"
    }
}

/// The list's own words.
public enum ModelPickWords {
    /// Over the models on this Mac.
    public static let onThisMac: AppWords = "On this Mac"
    /// Over the models of the owner's ChatGPT plan.
    public static let plan: AppWords = "OpenAI (ChatGPT plan)"
    /// The backup's first choice.
    public static let none: AppWords = "None"
    /// In the search box while it is empty.
    public static let search: AppWords = "Find a model"
    /// The list of models, as VoiceOver names it.
    public static let models: AppWords = "Models"
    /// When no model holds what was typed.
    public static let nothingFound: AppWords = "No models found"
}
