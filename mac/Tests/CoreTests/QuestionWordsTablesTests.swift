// The questions' wording tables cover their lists, and an answer that cannot
// be pressed says why only where the card has something to say.

import Core
import LinkRecords
import Testing

@Test func eachQuestionTableCoversItsWholeList() {
    #expect(Set(QuestionWords.ending.words.keys) == Set(QuestionEnding.known))
    #expect(Set(QuestionWords.answer.words.keys) == Set(Answer.known))
    #expect(QuestionWords.actionClass.neverShown != nil)
    #expect(QuestionWords.confirmLevel.neverShown != nil)
    #expect(QuestionWords.strongReason.neverShown != nil)
}

@Test func anAnswerThatCannotBePressedSaysWhyWhereThereIsSomethingToSay() {
    for quiet in [AnswerControl.enabled, .notArmed, .notOpen, .leftOut] {
        #expect(QuestionWords.why(quiet) == nil)
    }
    #expect(
        QuestionWords.why(.disabled(.disabled(.safeMode)))?.text.hasPrefix("Safe mode.") == true)
    #expect(QuestionWords.why(.disabled(.disabled(.catchingUp)))?.text == "Catching up")
    #expect(QuestionWords.why(.notWhole)?.text == "Scroll to the end first.")
    #expect(QuestionWords.why(.closed) != nil)
    #expect(QuestionWords.why(.nothingTicked) == nil)
    #expect(QuestionWords.why(.needsThisMacsKey) != QuestionWords.why(.cannotConfirmHere))
}
