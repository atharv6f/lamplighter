// The call book: numbering, an answer out of order, an unknown number, no
// answer, and a late answer.

import Core
import Testing

@Test func callsAreNumberedFromOneAndAnswersMatchInAnyOrder() {
    var book = CallBook()
    #expect(book.begin("link.hello", at: 0) == 1)
    #expect(book.begin("status.get", at: 0) == 2)
    #expect(book.begin("session.list", at: 0) == 3)
    #expect(book.answer(3) == .waited("session.list"))
    #expect(book.answer(1) == .waited("link.hello"))
    #expect(book.answer(2) == .waited("status.get"))
}

@Test func anAnswerToANumberNoCallHadIsABreachAndASecondAnswerIsNot() {
    var book = CallBook()
    _ = book.begin("status.get", at: 0)
    #expect(book.answer(2) == .neverSent)
    #expect(book.answer(0) == .neverSent)
    #expect(book.answer(1) == .waited("status.get"))
    #expect(book.answer(1) == .answeredBefore)
}

@Test func helloIsDueInFiveSecondsAndAnyOtherCallInThirty() {
    var book = CallBook()
    _ = book.begin("link.hello", at: 100)
    _ = book.begin("status.get", at: 100)
    #expect(book.nextDue == 105)
    #expect(book.overdue(at: 104.9) == [])
    #expect(book.overdue(at: 105) == [OverdueCall(number: 1, method: "link.hello")])
    #expect(book.nextDue == 130)
    #expect(book.overdue(at: 200) == [OverdueCall(number: 2, method: "status.get")])
    #expect(book.nextDue == nil)
}

@Test func anAnswerAfterItsTimeRanOutIsLate() {
    var book = CallBook()
    _ = book.begin("status.get", at: 0)
    _ = book.overdue(at: 30)
    #expect(book.answer(1) == .late("status.get"))
    #expect(book.answer(1) == .answeredBefore)
}
