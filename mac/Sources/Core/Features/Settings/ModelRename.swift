// Giving a model on this Mac another name on the models page. The name is
// only what the app shows. A model the settings do not name yet is written
// there first, as it is when it is picked, since that is where its name is
// kept.

import Foundation
import LinkRecords
import Observation

/// What a row's "Rename" starts from.
public struct ModelNames: Sendable, Equatable {
    /// The model.
    public let model: ModelPick
    /// Its own name.
    public let own: String
    /// The name the owner gave it, if any.
    public let given: String?

    /// The model with its names.
    public init(model: ModelPick, own: String, given: String?) {
        self.model = model
        self.own = own
        self.given = given
    }
}

/// The rename of the models page, kept while the page is open.
@MainActor @Observable public final class ModelRename {
    /// The model whose name is a field now.
    public private(set) var renaming: ModelPick?
    /// What is typed in that field.
    public var typed = "" {
        // The service takes no longer name.
        didSet { if typed.count > Self.longest { typed = String(typed.prefix(Self.longest)) } }
    }
    /// The act that gives the name. None on a source that takes no act.
    public let act: ActControl<ModelRenameParams, ModelRenameReturns>?
    /// Writes the model into the settings, when they do not name it yet.
    public var adding: SetModelsPresses { pick.adding }
    /// The name on its way. Nil gives the model its own name back.
    @ObservationIgnored private var name: String?
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private lazy var pick = OwnModelPick(acts: acts, loader: loader) {
        [weak self] model in
        if let model { await self?.send(to: model) }
    }

    private static let longest = 60

    /// The rename on a page drawn from a source with this loader and this
    /// act runner.
    public init(acts: ActRunner?, loader: ReadLoader) {
        self.acts = acts
        self.loader = loader
        act = acts?.control(for: Calls.modelRename)
    }

    /// "Rename" in a row's menu: the name becomes a field holding it.
    public func begin(_ names: ModelNames) {
        renaming = names.model
        typed = names.given ?? names.own
    }

    /// Return in the field. An empty name gives the model its own back, and
    /// the same name sends nothing. The field closes once the service took
    /// the name, and a name that did not go stays in it.
    public func save(_ names: ModelNames) async {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        name = text.isEmpty || text == names.own ? nil : text
        guard name != names.given else {
            renaming = nil
            return
        }
        await pick.pick(names.model, standard: nil)
    }

    /// The settings name the model now, perhaps after the service's card
    /// asked about it.
    public func added() async {
        await pick.added()
    }

    private func send(to model: String) async {
        // It may have had no name in the settings when the field opened.
        renaming = .named(model)
        await act?.press(ModelRenameParams(model: model, shownAs: name))
        if act?.result != nil { renaming = nil }
    }

    /// Escape in the field: the name stays as it was.
    public func cancel() {
        renaming = nil
        leave()
    }

    /// The owner left the page.
    public func leave() {
        adding.leave()
        act?.leave()
    }
}
