// The trial copy's row on the developer settings page: when a press starts
// it, and why it could not be opened.

import LinkRecords
import Ports
import Testing

@testable import Core

private func trialRow(_ trial: TrialState?) -> DeveloperTrialRow {
    developerTrialRow(trial)
}

@Test func theTrialRowStartsTheCopyOnlyWhileItIsNotBeingOpened() {
    #expect(trialRow(.off) == .opens)
    #expect(trialRow(.off).startsOnPress)
    #expect(trialRow(.opening) == .opening)
    #expect(!trialRow(.opening).startsOnPress)
    #expect(trialRow(.linked) == .opening)
    #expect(!trialRow(.linked).startsOnPress)
    // A press after a failure tries again.
    #expect(trialRow(.couldNotOpen(.notLinked)).startsOnPress)
    // A trial copy, or a picture, cannot open one.
    #expect(trialRow(nil) == .notFromHere)
    #expect(!trialRow(nil).startsOnPress)
}

@Test func eachWayTheTrialCopyCouldNotOpenIsSaid() {
    let failed = StepFailure(
        reason: "made-up", message: "made-up message", ending: .exited(code: 1))
    let silent = StepFailure(reason: "made-up", message: nil, ending: .exited(code: 1))
    let unread = StepFailure(reason: StepReason.badOutput, message: nil, ending: .exited(code: 0))
    let cases: [(TrialProblem, DeveloperTrialProblem)] = [
        (.step(.failed(failed)), .didNotStart(.message(RecordText("made-up message")))),
        // A failure with no message of its own still says why, in the app's
        // words for how the command ended.
        (.step(.failed(silent)), .didNotStart(.words("It ended with exit code 1."))),
        (.step(.failed(unread)), .didNotStart(.words("It gave an answer this app cannot read."))),
        (.step(.notRun(.couldNotStart)), .didNotStart(.words("The command could not be started."))),
        (.step(.done([:])), .didNotLink),
        (.noSocket, .didNotLink),
        (.socketFolder(.writable), .unsafeFolder),
        (.notLinked, .didNotLink),
    ]
    for (problem, said) in cases {
        #expect(trialRow(.couldNotOpen(problem)) == .couldNotOpen(said))
    }
}
