// A model as the owner reads it. The settings name a model in code, such as
// "local", and the settings file may give it a plain name to show, such as
// "Qwen4 35B". With none given, the code name is all there is to show.

import LinkRecords

/// A model by its plain name when its settings give one, else by its name
/// in the settings.
func modelShown(_ model: Model) -> RecordText {
    RecordText(model.label ?? model.name)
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
