// The wording tables: a known value shows its words, an unknown one its own
// text in mono, and each shared table has words for every value of its list
// or says why the list is never shown.

import Core
import LinkRecords
import Testing
import Words

@Test func aKnownValueShowsItsWordsAndAnUnknownOneItsOwnText() {
    #expect(SharedWords.permissionMode.shown(.readOnly) == .words("Read only"))
    #expect(
        SharedWords.permissionMode.shown(PermissionMode(rawValue: "made_up_mode"))
            == .notKnown(RecordText("made_up_mode", look: .mono)))
}

/// Whether the table has words for exactly the values of its list, or is
/// marked never shown with a reason and no words.
private func covers<Value>(_ table: WordTable<Value>, _ known: [Value]) -> Bool {
    if let reason = table.neverShown { return table.words.isEmpty && !reason.text.isEmpty }
    return Set(table.words.keys) == Set(known) && table.words.values.allSatisfy { !$0.text.isEmpty }
}

@Test func eachSharedTableCoversItsWholeList() {
    #expect(covers(SharedWords.serviceState, ServiceState.known))
    #expect(covers(SharedWords.permissionMode, PermissionMode.known))
    #expect(covers(SharedWords.weekday, Weekday.known))
    #expect(covers(SharedWords.linkRole, LinkRole.known))
    #expect(covers(SharedWords.collectionName, CollectionName.known))
    #expect(covers(SharedWords.textSource, TextSource.known))
}

@Test func eachTableOfTheModelsPageCoversItsWholeList() {
    #expect(covers(SetModelsWords.app, ModelApp.known))
    #expect(covers(SetModelsWords.unfit, UnfitReason.known))
    #expect(covers(SetModelsWords.problem, DownloadProblem.known))
    #expect(covers(SetModelsWords.downloadState, DownloadState.known))
    #expect(covers(SetModelsWords.appState, ModelAppState.known))
    #expect(covers(SetModelsWords.use, ModelUse.known))
    #expect(covers(LocalModelTestWords.way, AnsweredAs.known))
    #expect(covers(AccountChoices.answer, AccountAnswer.known))
    #expect(covers(AccountChoices.use, AccountUse.known))
    #expect(covers(AccountChoices.why, AccountWhy.known))
    #expect(covers(LocalModelTestWords.state, LocalTestState.known))
    #expect(covers(LocalModelTestWords.weakness, ModelWeakness.known))
}

@Test func theLampsWordsAreTheCanvasOwn() {
    #expect(SharedWords.serviceState.shown(.reading) == .words("Checking open runs"))
    #expect(SharedWords.serviceState.shown(.serving) == .words("Running"))
}
