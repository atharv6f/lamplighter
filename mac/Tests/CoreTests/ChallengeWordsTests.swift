// The app's words on a challenge's card: why a strong one needs more, when
// it runs out, and why the confirming control takes no press.

import Core
import Foundation
import LinkRecords
import Testing

private func challenge(_ level: ConfirmLevel, why: StrongReason? = nil) -> Challenge {
    Challenge(
        id: ChallengeId(rawValue: "made-up-challenge"), level: level, why: why,
        statement: [], accepts: [.presence],
        expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))
}

@Test func onlyAStrongChallengeSaysWhyItNeedsMore() {
    #expect(ChallengeWords.why(challenge(.press, why: .cannotUndo)) == nil)
    #expect(
        ChallengeWords.why(challenge(.strong, why: .cannotUndo))
            == "This cannot be undone, so it needs the stronger confirmation.")
    #expect(
        ChallengeWords.why(challenge(.strong, why: StrongReason(rawValue: "made_up")))
            == "This needs the stronger confirmation.")
}

@Test func aStrongChallengesControlSaysItTakesTouchID() {
    #expect(ChallengeWords.confirm(challenge(.press)) == "Confirm")
    #expect(ChallengeWords.confirm(challenge(.strong)) == "Confirm, with Touch ID")
    // A version put in use may take a skill away: the reason says the change,
    // never that Lamplighter can do more.
    #expect(
        ChallengeWords.why(challenge(.strong, why: .addsPower))
            == "This changes what Lamplighter may do from now on, so it needs the stronger confirmation."
    )
}

@Test func theCardSaysWhenTheChallengeRunsOut() {
    let words = ChallengeWords.runsOut(
        challenge(.press), in: DrawingZone(ownerZone: "UTC", orThisMacs: "UTC"))
    #expect(words.text.hasPrefix("Confirm by 10:16 PM"))
    #expect(words.text.hasSuffix(", or nothing is sent."))
}

@Test func theCardSaysWhyItsControlTakesNoPress() {
    #expect(ChallengeWords.why(ConfirmingControl.enabled) == nil)
    #expect(ChallengeWords.why(ConfirmingControl.notArmed) == nil)
    #expect(
        ChallengeWords.why(ConfirmingControl.linesNotWhole)
            == "Read all of it before you confirm.")
    #expect(
        ChallengeWords.why(ConfirmingControl.needsThisMacsKey)
            == "This needs this Mac's key, which is set up in Settings.")
}
