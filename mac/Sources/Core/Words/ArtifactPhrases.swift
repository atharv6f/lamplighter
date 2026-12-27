// The app's words for the steps that make, change and look for the things a
// chat makes for the owner to keep.

import Words

/// What the tools for the owner's own documents, sheets and the like do.
let artifactPhrases: [String: StepPhrase] = {
    let types: [(name: String, one: AppWords, counted: StepPhrase.Counted)] = [
        ("document", "a document", ("document", "documents")),
        ("slides", "slides", ("set of slides", "sets of slides")),
        ("sheet", "a sheet", ("sheet", "sheets")),
        ("page", "a page", ("page", "pages")),
        ("whiteboard", "a whiteboard", ("whiteboard", "whiteboards")),
    ]
    var phrases = [
        // The model asks how one is written before it writes one.
        "asked_how_to_make": StepPhrase(
            doneOne: "Got ready to make it", pastVerb: "Got ready to make", manyVerb: "Got ready",
            manyCalls: ("time", "times"), atWork: "Getting ready", kind: .read),
        // Until it is saved, a change doesn't say what it is of.
        "changed_artifact": StepPhrase(
            doneOne: "Made a change", pastVerb: "Changed", manyVerb: "Made",
            manyCalls: ("change", "changes"), atWork: "Making a change", kind: .edit),
        "read_artifact": StepPhrase(
            doneOne: "Read what was made earlier", pastVerb: "Read", manyVerb: "Read",
            manyCalls: ("thing made earlier", "things made earlier"),
            atWork: "Reading what was made earlier", kind: .read),
        "searched_artifacts": StepPhrase(
            doneOne: "Looked for what was made earlier", pastVerb: "Looked for",
            manyVerb: "Ran", manyCalls: ("search", "searches"),
            atWork: "Looking for what was made earlier", atWorkOnAsked: "Looking for",
            kind: .search),
    ]
    for type in types {
        phrases["made_\(type.name)"] = StepPhrase(
            doneOne: "Made " + type.one, pastVerb: "Made", manyVerb: "Made",
            manyCalls: type.counted, atWork: "Making " + type.one, atWorkOnAsked: "Making",
            kind: .edit)
        phrases["changed_\(type.name)"] = StepPhrase(
            doneOne: "Changed " + type.one, pastVerb: "Changed", manyVerb: "Changed",
            manyCalls: type.counted, atWork: "Changing " + type.one, kind: .edit)
    }
    return phrases
}()
