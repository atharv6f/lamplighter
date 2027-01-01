// The app's words on a challenge's card: why the confirming control takes no press.

import Core
import Testing

@Test func theCardSaysWhyItsControlTakesNoPress() {
    #expect(ChallengeWords.why(ConfirmingControl.enabled) == nil)
    #expect(ChallengeWords.why(ConfirmingControl.notArmed) == nil)
    #expect(
        ChallengeWords.why(ConfirmingControl.linesNotWhole)
            == "Scroll to the end first.")
    #expect(
        ChallengeWords.why(ConfirmingControl.needsThisMacsKey)
            == "This needs this Mac's key, which is set up in Settings.")
}
