// A tool is named in plain words on an owner page: Lamplighter's own tools
// by the app's words, any other by its own name read as words. A model is
// named by the label the settings give it, or else its name read as words.

import Core
import LinkRecords
import Testing

@Test func lamplightersOwnToolsHaveTheAppsWords() {
    #expect(ToolNames.name("read_pages") == .words("Read web pages"))
    #expect(ToolNames.name("research_web") == .words("Research on the web"))
    #expect(ToolNames.name("browser_open") == .words("Open a page"))
    #expect(ToolNames.name("shell") == .words("Run a command"))
}

@Test func lamplightersOwnToolsAreFoundByAnyOfTheirWords() {
    #expect(ToolNames.ownTools(matching: "PAGE open").map(\.tool) == ["browser_open"])
    #expect(
        ToolNames.ownTools(matching: "fact").map(\.tool) == ["remember", "recall", "forget"])
    #expect(ToolNames.ownTools(matching: "made-up words").isEmpty)
    #expect(ToolNames.ownWords("gmail__send_mail") == nil)
}

@Test func anotherToolIsItsOwnNameReadAsWords() {
    #expect(ToolNames.name("search_mail") == .named(RecordText("Search mail")))
    #expect(ToolNames.name("gmail__send_mail") == .named(RecordText("Send mail")))
    #expect(ToolNames.name("list-issues") == .named(RecordText("List issues")))
    // A name with nothing but marks is shown as it came.
    #expect(ToolNames.name("__") == .named(RecordText("__")))
}

@Test func aStepOfALabelThisAppDoesNotKnowIsNamedByItsToolInPlainWords() {
    #expect(StepWords.done(label: "made_up", tool: "web_fetch") == .words("Fetch a web page"))
    #expect(
        StepWords.atWork(label: "made_up", tool: "star_message")
            == .tool(RecordText("Star message")))
}

@Test func aModelIsNamedByItsLabelOrElseItsNameReadAsWords() {
    let labelled = Model(
        name: "local", label: "Made-up Model 7B", onThisMac: true, priced: false, thinking: [])
    #expect(modelName(labelled) == RecordText("Made-up Model 7B"))
    #expect(
        modelName(Model(name: "local", onThisMac: true, priced: false, thinking: []))
            == RecordText("Local"))
    #expect(
        modelName(Model(name: "qwen4", label: "", onThisMac: true, priced: false, thinking: []))
            == RecordText("Qwen4"))
}

@Test func aModelNamedByARecordTakesTheLabelOfTheListedModelOfThatName() {
    let models = [
        Model(
            name: "frontier", label: "Made-up Cloud Model", onThisMac: false, priced: true,
            thinking: []),
        Model(name: "local", onThisMac: true, priced: false, thinking: []),
    ]
    #expect(modelName("frontier", among: models) == RecordText("Made-up Cloud Model"))
    #expect(modelName("local", among: models) == RecordText("Local"))
    #expect(modelName("gone", among: models) == RecordText("Gone"))
    #expect(modelName("frontier", among: []) == RecordText("Frontier"))
}

@Test func anArgumentIsNamedInWords() {
    #expect(ToolNames.argument("new_text") == RecordText("New text"))
    #expect(ToolNames.argument("url") == RecordText("URL"))
}
