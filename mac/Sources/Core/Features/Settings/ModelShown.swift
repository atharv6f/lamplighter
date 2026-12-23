// A model as the owner reads it. The settings name a model in code, such as
// "local", and the settings file may give it a plain name to show, such as
// "Qwen4 35B". With none given, the code name is all there is to show. The
// owner may give a model on this Mac another name, which the app shows in
// place of its own. What answered a chat is told by the model's own name.

import LinkRecords

extension Model {
    /// Its plain name when its settings give one, else its name there.
    var ownName: String { label ?? name }

    /// The name the owner gave it, else its own.
    var shownName: String { shownAs ?? ownName }
}

extension AppModel {
    /// The name the owner gave it, else its own.
    var shownName: String { shownAs ?? label }
}

/// A model by the name the app shows for it.
func modelShown(_ model: Model) -> RecordText {
    RecordText(model.shownName)
}

/// A model that a record names by its name in the settings, drawn as
/// `modelShown` draws it when the models read holds it, else by that name:
/// a model the settings no longer list has no plain name to give.
func modelShown(named name: String, in models: ReadState<ModelListReturns>) -> RecordText {
    guard case .loaded(let answer) = models,
        let model = answer.models.first(where: { $0.name == name })
    else { return RecordText(name) }
    return modelShown(model)
}
