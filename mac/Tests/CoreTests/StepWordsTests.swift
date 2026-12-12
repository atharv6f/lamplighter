// The app's own words for a run's steps: from the label the service built,
// with the tool's own name for a label this app does not know, and a run's
// changes from the action ledger's count.

import Core
import LinkRecords
import Testing

@Test func aDoneStepIsNamedByItsLabelAndItsCount() {
    #expect(StepWords.done(label: "searched_files", tool: "find") == .words("Searched files"))
    #expect(StepWords.done(label: "read_file", tool: "read") == .words("Read 1 file"))
    #expect(StepWords.done(label: "read_file", tool: "read", calls: 12) == .words("Read 12 files"))
    #expect(
        StepWords.done(label: "read_web_page", tool: "fetch", calls: 2)
            == .words("Read 2 web pages"))
    #expect(StepWords.toolCalls(3) == "Made 3 tool calls")
}

@Test func manyCallsAreCountedAsWhatIsKnownOfThem() {
    // Three searches say nothing of how many files were searched, and
    // three edits may be of one file.
    #expect(
        StepWords.done(label: "searched_files", tool: "find", calls: 3)
            == .words("Ran 3 searches"))
    #expect(StepWords.done(label: "edited_file", tool: "edit", calls: 3) == .words("Made 3 edits"))
    #expect(
        StepWords.done(label: "wrote_file", tool: "write", calls: 2) == .words("Made 2 writes"))
    #expect(
        StepWords.done(label: "ran_command", tool: "run", calls: 2) == .words("Ran 2 commands"))
}

@Test func aLabelThisAppDoesNotKnowIsTheToolsOwnName() {
    #expect(
        StepWords.done(label: "made_up_label", tool: "made_up_tool")
            == .tool(RecordText("made_up_tool", look: .mono)))
    #expect(
        StepWords.atWork(label: "made_up_label", tool: "made_up_tool")
            == .tool(RecordText("made_up_tool", look: .mono)))
    #expect(StepWords.verb(label: "made_up_label") == nil)
    #expect(StepWords.size(label: "made_up_label", size: 3) == nil)
}

@Test func aStepAtWorkAndItsSizeAreSaidInTheLabelsWords() {
    #expect(StepWords.atWork(label: "edited_file", tool: "edit") == .words("Editing"))
    #expect(StepWords.verb(label: "searched_files") == "Searched")
    #expect(StepWords.size(label: "searched_files", size: 12) == "12 files")
    #expect(StepWords.size(label: "ran_command", size: 1) == "1 command")
    #expect(StepWords.found(label: "searched_files", size: 12) == "12 found")
    #expect(StepWords.found(label: "read_file", size: 12) == nil)
    #expect(StepWords.found(label: "searched_files", size: nil) == nil)
}

@Test func aRunsChangesAreTheLedgersCountInTheWordsOfTheirLabel() {
    #expect(StepWords.changed(9, labels: ["edited_file"]) == "9 files edited")
    #expect(StepWords.changed(1, labels: ["wrote_file"]) == "1 file written")
    #expect(StepWords.changed(3, labels: ["ran_command"]) == "Ran 3 commands")
    #expect(StepWords.changed(14, labels: ["edited_file", "ran_command"]) == "14 changes")
    #expect(StepWords.changed(2, labels: ["made_up_label"]) == "2 changes")
    #expect(StepWords.changed(0, labels: ["edited_file"]) == "Nothing changed")
}

@Test func failedAndRefusedChangesAreCountedAsActsOfTheirLabel() {
    #expect(StepWords.failed(6, of: 40, labels: ["edited_file"]) == "6 of 40 edits did not happen")
    #expect(
        StepWords.failed(1, of: 2, labels: ["edited_file", "wrote_file"])
            == "1 of 2 changes did not happen")
    #expect(StepWords.refused(14, labels: ["edited_file"]) == "14 edits refused")
    #expect(StepWords.refused(1, labels: ["ran_command"]) == "1 command refused")
}
