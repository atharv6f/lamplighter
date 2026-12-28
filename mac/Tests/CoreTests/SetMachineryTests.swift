// "How the machinery ran": the model on this Mac first, each model's speed
// and the share of text a paid model read from its cache, and times written
// the same way everywhere.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func machinery(models: String, firstWord: String = "") throws -> MachineryGetReturns {
    try developerRecord(
        #"{"models": [\#(models)], "repeats": 2, "cuts": 1204, "sizes": [], "agents": [],"#
            + #" "at_pos": 3\#(firstWord)}"#)
}

private let paid =
    #"{"model": "made-up-paid", "calls": 1, "seconds": 90, "tokens_in": 40000,"#
    + #" "tokens_cached": 36400, "tokens_out": 1800, "cost": 310000}"#
private let local =
    #"{"model": "made-up-local", "calls": 58, "seconds": 212, "tokens_in": 120000,"#
    + #" "tokens_cached": 114000, "tokens_out": 6572}"#

@Test func theModelOnThisMacComesFirstWithItsSpeed() throws {
    let state = setMachineryState(try machinery(models: paid + ", " + local))
    #expect(state.models.map(\.onThisMac) == [true, false])
    let mine = state.models[0]
    #expect(mine.name == RecordText("made-up-local"))
    #expect(mine.calls == "58 calls")
    #expect(mine.waited == "3 min 32 s")
    #expect(mine.speed == "31 tokens a second")
    // It costs nothing, and its share says how little it had to read again.
    #expect(mine.cached == "95%")
    let theirs = state.models[1]
    #expect(theirs.calls == "1 call")
    #expect(theirs.cached == "91%")
    #expect(state.repeats == "2")
    #expect(state.cuts == "1,204")
}

@Test func aModelTheSettingsPutOnThisMacIsOnThisMacWhateverItsPrice() throws {
    // The model on this Mac may save a price of nothing, which is a price.
    let freeLocal =
        #"{"model": "local", "calls": 4, "seconds": 8, "tokens_in": 900,"#
        + #" "tokens_cached": 0, "tokens_out": 120, "cost": 0}"#
    let listed = ModelListReturns(
        models: [Model(name: "local", onThisMac: true, priced: false, up: true, thinking: [])],
        routes: [:], movedUp: 0, rev: Rev(rawValue: "a"), atPos: 3)
    let state = setMachineryState(try machinery(models: freeLocal), listed: .loaded(listed))
    #expect(state.models.map(\.onThisMac) == [true])
    // It read all of it new, and that is said for this model too.
    #expect(state.models[0].cached == "0%")
    // With the list not read, its price is all there is to go by.
    #expect(setMachineryState(try machinery(models: freeLocal)).models[0].onThisMac == false)
}

@Test func aModelThatTookNoTimeHasNoSpeed() throws {
    let idle =
        #"{"model": "made-up-paid", "calls": 0, "seconds": 0, "tokens_in": 0,"#
        + #" "tokens_cached": 0, "tokens_out": 0, "cost": 0}"#
    let model = setMachineryState(try machinery(models: idle)).models[0]
    #expect(model.speed == nil)
    #expect(model.cached == nil)
    #expect(model.waited == "0 s")
}

@Test func theFirstWordIsSaidNowAndAtFirstWhenKnown() throws {
    let both = setMachineryState(
        try machinery(
            models: "",
            firstWord: #", "first_word_seconds": 1.24, "first_word_seconds_at_first": 2.06"#))
    #expect(
        both.firstWord
            == SetMachineryFirstWord(
                now: "About 1.2 seconds",
                atFirst: "About 2.1 seconds when it was first measured"))
    let nowOnly = setMachineryState(
        try machinery(models: "", firstWord: #", "first_word_seconds": 0.96"#))
    #expect(nowOnly.firstWord == SetMachineryFirstWord(now: "About 1.0 seconds", atFirst: nil))
    #expect(setMachineryState(try machinery(models: "")).firstWord == nil)
}

@Test func aTimeSpentIsWrittenInItsLargestUnits() {
    #expect(developerDuration(42) == "42 s")
    #expect(developerDuration(59.6) == "1 min 0 s")
    #expect(developerDuration(212) == "3 min 32 s")
    #expect(developerDuration(7_500) == "2 h 5 min")
}
