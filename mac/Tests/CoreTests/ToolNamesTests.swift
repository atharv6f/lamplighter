// A tool is named in plain words on an owner page: Lamplighter's own tools
// by the app's words, any other by its own name read as words.

import Core
import Testing

@Test func lamplightersOwnToolsHaveTheAppsWords() {
    #expect(ToolNames.name("read_pages") == .words("Read web pages"))
    #expect(ToolNames.name("browser_open") == .words("Open a page"))
    #expect(ToolNames.name("shell") == .words("Run a command"))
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

@Test func aModelIsNamedByItsNameReadAsWords() {
    #expect(modelName("local") == RecordText("Local"))
    #expect(modelName("qwen4") == RecordText("Qwen4"))
}
