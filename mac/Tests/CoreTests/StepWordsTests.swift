// The app's own words for a run's steps: from the label the service built,
// with the tool's own name for a label this app does not know, and a run's
// changes from the action ledger's count.

import LinkRecords
import Testing
import Words

@testable import Core

/// The labels as a run's steps count them, one step for each time a label is
/// given.
private func counts(_ labels: String...) -> [StepCount] {
    Set(labels).sorted { labels.firstIndex(of: $0)! < labels.firstIndex(of: $1)! }
        .map { label in StepCount(label: label, count: labels.filter { $0 == label }.count) }
}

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

@Test func aLabelThisAppDoesNotKnowIsTheToolsNameReadAsWords() {
    #expect(
        StepWords.done(label: "made_up_label", tool: "made_up_tool")
            == .tool(RecordText("Made up tool")))
    #expect(
        StepWords.atWork(label: "made_up_label", tool: "made_up_tool")
            == .tool(RecordText("Made up tool")))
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

@Test func aSearchOfTheWebAndOfPastChatsIsSaidWithWhatItLookedFor() {
    #expect(StepWords.beforeAsked(label: "searched_web") == "Searched the web for")
    #expect(StepWords.atWorkOnAsked(label: "researched_web") == "Researching:")
    #expect(StepWords.beforeAsked(label: "searched_chats") == "Searched past chats for")
    #expect(
        StepWords.done(label: "searched_web", tool: "web_search", calls: 3)
            == .words("Ran 3 web searches"))
    #expect(StepWords.kind(label: "searched_web") == .web)
}

@Test func aFactIsSaidToBeRememberedOnlyOnceItIsInUse() {
    #expect(StepWords.beforeAsked(label: "remembered_fact") == "Remembered:")
    #expect(StepWords.beforeAsked(label: "held_fact") == "Waits for your OK in Memory:")
    #expect(StepWords.beforeAsked(label: "saved_no_fact") == "Didn't save:")
    #expect(
        StepWords.done(label: "held_fact", tool: "remember", calls: 2)
            == .words("Put forward 2 facts for your OK"))
    #expect(StepWords.kind(label: "held_fact") == .memory)
}

@Test func aRunsChangesAreTheLedgersCountInTheWordsOfTheirLabel() {
    #expect(StepWords.changed(1, kinds: counts("wrote_file")).map(\.words) == ["1 file written"])
    #expect(StepWords.changed(3, kinds: counts("ran_command")).map(\.words) == ["Ran 3 commands"])
    #expect(
        StepWords.changed(14, kinds: counts("edited_file", "ran_command")).map(\.words) == [
            "14 changes"
        ])
    #expect(StepWords.changed(2, kinds: counts("made_up_label")).map(\.words) == ["2 changes"])
    #expect(StepWords.changed(3, kinds: counts("ran_command")).map(\.kind) == [.run])
}

@Test func aFileEditedTwiceIsOneFile() {
    func said(_ changes: Int, steps: Int, files: Int?) -> [AppWords] {
        let edits = StepCount(label: "edited_file", count: steps, things: files)
        return StepWords.changed(changes, kinds: [edits]).map(\.words)
    }
    #expect(said(2, steps: 2, files: 1) == ["1 file edited"])
    #expect(said(2, steps: 2, files: 2) == ["2 files edited"])
    #expect(said(1, steps: 1, files: nil) == ["1 file edited"])
    // One step does not say its file, or is not held here.
    #expect(said(2, steps: 2, files: nil) == ["Made 2 edits"])
    #expect(said(3, steps: 2, files: 2) == ["Made 3 edits"])
}

@Test func changesOfSeveralKindsAreNamedWhenTheyAddUpToTheLedgersCount() {
    #expect(
        StepWords.changed(2, kinds: counts("added_event", "saved_email_draft")).map(\.words)
            == ["1 event added", "1 draft saved"])
    #expect(
        StepWords.changed(3, kinds: counts("added_event", "edited_file", "edited_file")).map(
            \.words)
            == ["1 event added", "Made 2 edits"])
    #expect(
        StepWords.changed(2, kinds: counts("added_event", "saved_email_draft")).map(\.kind)
            == [.calendar, .mail])
    // One change has no step here to say what it was.
    #expect(
        StepWords.changed(3, kinds: counts("added_event", "saved_email_draft")).map(\.words) == [
            "3 changes"
        ])
    #expect(
        StepWords.changed(2, kinds: counts("added_event", "made_up_label")).map(\.words) == [
            "2 changes"
        ])
}

@Test func stepsInTheOwnersAccountsAreSaidInPlainWords() {
    #expect(
        StepWords.done(label: "read_email", tool: "gmail__get_thread", calls: 2)
            == .words("Read 2 emails"))
    #expect(StepWords.beforeAsked(label: "searched_mail") == "Searched Gmail for")
    #expect(
        StepWords.atWork(label: "checked_calendar", tool: "calendar__list_events")
            == .words("Checking Calendar"))
    #expect(StepWords.kind(label: "saved_email_draft") == .mail)
    #expect(StepWords.kind(label: "added_event") == .calendar)
    #expect(StepWords.kind(label: "sent_slack_message") == .account)
}

@Test func openingAnAccountIsSaidWithTheAccountsName() {
    // The step's target is the account, so its line reads "Opened GitHub".
    #expect(StepWords.verb(label: "opened_account") == "Opened")
    #expect(
        StepWords.done(label: "opened_account", tool: "open_github")
            == .words("Opened an account"))
    #expect(
        StepWords.done(label: "opened_account", tool: "open_github", calls: 2)
            == .words("Opened 2 accounts"))
    #expect(StepWords.kind(label: "opened_account") == .account)
}

@Test func failedAndRefusedChangesAreCountedAsActsOfTheirLabel() {
    #expect(StepWords.failed(6, of: 40, labels: ["edited_file"]) == "6 of 40 edits didn't happen")
    #expect(
        StepWords.failed(1, of: 2, labels: ["edited_file", "wrote_file"])
            == "1 of 2 changes didn't happen")
    #expect(StepWords.refused(14, labels: ["edited_file"]) == "14 edits blocked")
    #expect(StepWords.refused(1, labels: ["ran_command"]) == "1 command blocked")
}

@Test func aCloserLookAtAnImageHasItsOwnWords() {
    #expect(StepWords.done(label: "zoomed_image", tool: "zoom") == .words("Zoomed in on 1 image"))
    #expect(
        StepWords.done(label: "zoomed_image", tool: "zoom", calls: 2)
            == .words("Zoomed in on 2 images"))
}

@Test func aLookAtAPageHasItsOwnWords() {
    #expect(StepWords.done(label: "looked_at_page", tool: "look") == .words("Looked at 1 page"))
    #expect(
        StepWords.done(label: "looked_at_page", tool: "look", calls: 2)
            == .words("Looked at 2 pages"))
}

@Test func whatAChatMadeIsNamedByItsType() {
    #expect(StepWords.done(label: "made_document", tool: "m") == .words("Made a document"))
    #expect(StepWords.done(label: "made_slides", tool: "m") == .words("Made slides"))
    #expect(
        StepWords.done(label: "changed_sheet", tool: "c", calls: 2) == .words("Changed 2 sheets"))
    for label in ["asked_how_to_make", "changed_artifact", "read_artifact", "searched_artifacts"] {
        #expect(stepPhrases[label] != nil)
    }
}
