// What every page says the same way: why a control is off in a state, when
// an act's screen reads again, a chat's name, and what a step that did not
// do its work says.

@testable import Core
import LinkRecords
import Ports
import TestKit
import Words
import Testing

@Test func aControlSaysWhyTheStateTurnsItOff() {
    #expect(WatcherState.starting.controlsOffWords == "Waiting for Lamplighter to start")
    #expect(WatcherState.catchingUp.controlsOffWords == "Catching up")
    #expect(
        WatcherState.reading.controlsOffWords
            == "Lamplighter is checking runs that were cut off, so that nothing is done twice.")
    #expect(
        WatcherState.safeMode.controlsOffWords
            == "Safe mode. Lamplighter takes your messages but does no work.")
}

@Test func aScreenReadsAgainOnlyWhenItsActsEndSaysSo() {
    let readsAgain: [RefusalShows] = [
        .changedSinceShown, .readAgainAndMessage, .notKnownWhetherDone, .doneThenFailed,
    ]
    let staysAsIs: [RefusalShows] = [
        .message, .messageAndTryAgain, .startAgain, .workGoingOn, .didNotWork,
    ]
    for shows in readsAgain {
        let state = ActState.refused(ActRefusal(refusal: nil, shows: shows, isFault: false))
        #expect(state.screenReadsAgain, "\(shows)")
    }
    for shows in staysAsIs {
        let state = ActState.refused(ActRefusal(refusal: nil, shows: shows, isFault: false))
        #expect(!state.screenReadsAgain, "\(shows)")
    }
    #expect(ActState.ended(.forgotten).screenReadsAgain)
    for state: ActState in [.ready, .sending, .notConfirmed, .done, .ended(.cancelled)] {
        #expect(!state.screenReadsAgain, "\(state)")
    }
}

@Test func aChatIsNamedByItsNameElseItsFirstWords() {
    let words = MarkedText(text: "made-up first words", source: .you, unseen: [], cut: false)
    #expect(
        chatName(MadeUp.session("s1", with: ["name": .string("made-up name")]))
            == .named(RecordText("made-up name")))
    #expect(
        chatName(
            MadeUp.session(
                "s2",
                with: [
                    "first_words": .object([
                        "text": .string("made-up first words"), "source": .string("you"),
                        "unseen": .array([]), "cut": .bool(false),
                    ])
                ])) == .firstWords(words))
    #expect(chatName(MadeUp.session("s3", with: [:])) == .unnamed)
    // A job's chat is named by its job, and by your own name for it first.
    let job = Json.object([
        "job": .string("morning-notes"), "kept_here": .bool(false), "rehearsal": .bool(false),
    ])
    let said = Json.object([
        "text": .string("Read my made-up notes."), "source": .string("you"),
        "unseen": .array([]), "cut": .bool(false),
    ])
    #expect(
        chatName(MadeUp.session("s4", with: ["job": job, "first_words": said]))
            == .named(RecordText("Morning notes")))
    #expect(
        chatName(MadeUp.session("s5", with: ["job": job, "name": .string("mine")]))
            == .named(RecordText("mine")))
}

@Test(arguments: [
    ("When is garlic planted, in other wor", true, "When is garlic planted, in other…"),
    ("When is garlic planted?", false, "When is garlic planted?"),
    ("Supercalifragilistic", true, "Supercalifragilistic…"),
])
func aLongFirstMessageNamesItsChatUpToAWholeWord(words: String, cut: Bool, shown: String) {
    let session = MadeUp.session(
        "s1",
        with: [
            "first_words": .object([
                "text": .string(words), "source": .string("you"), "cut": .bool(cut),
                // One inside the words, and one where they were cut.
                "unseen": .array([
                    .object(["start": .int(1), "end": .int(2), "name": .string("MADE UP")]),
                    .object([
                        "start": .int(words.count - 1), "end": .int(words.count),
                        "name": .string("MADE UP"),
                    ]),
                ]),
            ])
        ])
    guard case .firstWords(let name) = chatName(session) else {
        Issue.record("not named by its first words")
        return
    }
    #expect(name.text == shown)
    #expect(name.unseen.allSatisfy { $0.end <= shown.count })
}

@Test func aFailedStepShowsItsMessageElseTheAppsWordsForItsEnding() {
    let said = StepFailure(reason: "made_up", message: "made-up message", ending: .exited(code: 1))
    #expect(said.saying == .message(RecordText("made-up message")))
    let cases: [(StepFailure, AppWords)] = [
        (
            StepFailure(reason: "made_up", message: nil, ending: .exited(code: 3)),
            "It ended with exit code 3."
        ),
        (
            StepFailure(reason: "made_up", message: nil, ending: .exited(code: 0)),
            "It failed and did not say why."
        ),
        (
            StepFailure(reason: "made_up", message: nil, ending: .signalled(9)),
            "It was ended by signal 9."
        ),
        (StepFailure(reason: "made_up", message: nil, ending: .stopped), "It was stopped."),
        (
            StepFailure(reason: StepReason.tookTooLong, message: nil, ending: .tookTooLong),
            "It took too long and was stopped."
        ),
        (
            StepFailure(reason: StepReason.badOutput, message: nil, ending: .exited(code: 0)),
            "It gave an answer this app cannot read."
        ),
    ]
    for (failure, words) in cases {
        #expect(failure.saying == .words(words), "\(failure)")
    }
    #expect(StepOutcome.done([:]).saying == nil)
    #expect(StepOutcome.failed(said).saying == .message(RecordText("made-up message")))
}

@Test func aStepThatDidNotRunSaysWhyInTheAppsWords() {
    #expect(
        StepOutcome.notRun(.argumentDoesNotFit).saying
            == .words("This name cannot be passed to a command"))
    for fault: StepRefusal in [.notFromThisSource, .otherForm, .secretDoesNotFit] {
        #expect(fault.words == "This did not work.")
    }
    #expect(
        StepRefusal.unsafeCommand(.folderWritable("/Users/made-up")).words
            == "Another account may change a folder above the command, so nothing was run.")
    #expect(
        StepRefusal.unsafeCommand(.commandMissing).words
            == "Nothing is at the command's path, so nothing was run.")
}
