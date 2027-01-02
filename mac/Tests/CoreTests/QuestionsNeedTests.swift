// What stands over a chat's message box because the owner is asked something,
// what is left of it in the talk once it is over, and a ready answer's press.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let chat = SessionId(rawValue: "s1")
private let day = ItemId(rawValue: "c1")

/// Something only the owner knows, with two ready answers.
private func choice(_ id: String = "c1", ending: String? = nil) -> String {
    let end = ending.map { #""ending": "\#($0)", "ended_at": "2026-12-09T22:16:00Z","# } ?? ""
    let answers = ["Tuesday", "Wednesday"].map { madeUpWords($0, source: "model") }
    return #"""
        {"kind": "choice", "id": "\#(id)", "session": "s1", "run": "r1", \#(end)
         "at": "2026-12-09T22:15:10Z", "question": \#(madeUpWords("Which day?", source: "model")),
         "answers": [\#(answers.joined(separator: ","))]}
        """#
}

private func handed(_ address: String, search: String? = nil) throws -> HandedItem {
    let words = search.map { #", "search": \#(madeUpWords($0, source: "model"))"# } ?? ""
    return try chatRecord(
        #"""
        {"kind": "handed", "id": "h1", "run": "r1", "at": "2026-12-09T22:15:10Z",
         "what": \#(madeUpWords("Pay the made-up bill", source: "model")),
         "opens": "\#(address)"\#(words)}
        """#)
}

/// The chat, with what it asks the owner now.
private func session(asks choice: String?) throws -> Session {
    let field = choice.map { #""choice": \#($0), "state""# } ?? #""state""#
    return try chatRecord(sessionJSON().replacingOccurrences(of: #""state""#, with: field))
}

private let now = Date(timeIntervalSince1970: 1_796_825_704)

@MainActor private func store(
    _ items: [String] = [], asks choice: String? = nil, asking: [Question] = []
) throws -> Store {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 100, questions: asking))
    store.applyRead(SessionGetReturns(session: try session(asks: choice), atPos: 100))
    _ = store.openTimeline(of: chat)
    store.applyNewestPage(
        SessionTimelineReturns(
            items: try items.map { try chatRecord($0) },
            runs: [try chatRecord(runJSON(fields: endedDone))], earlier: nil, atPos: 100),
        of: chat)
    return store
}

@MainActor private func rows(_ store: Store, sends: [MessageRow] = []) -> [ChatRow] {
    let page = chatPage(
        ChatInputs(
            session: chat, sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: sends, leftAlone: []), store: store)
    guard case .shown(let state) = page else { return [] }
    return state.rows
}

@MainActor @Test func aQuestionForAYesComesBeforeAChoice() throws {
    let asked = MadeUp.question("q1", session: "s1")
    let other = MadeUp.question("q0", session: "s2")
    #expect(
        questionsNeed(of: chat, store: try store(asks: choice(), asking: [asked]), now: now)
            == .question(asked))
    let alone = questionsNeed(of: chat, store: try store(asks: choice(), asking: [other]), now: now)
    guard case .choice(let shown) = alone else {
        Issue.record("The choice is not over the box")
        return
    }
    #expect(shown.id == day)
    #expect(questionsNeed(of: chat, store: try store([]), now: now) == nil)
}

@MainActor @Test func aChoiceStandsOverTheBoxOnlyWhileNothingAnswersIt() throws {
    // The chat's own record says what is open, so a question further back than
    // the page of the talk that was read still has its card.
    #expect(questionsNeed(of: chat, store: try store([choice(ending: "typed")]), now: now) == nil)
    let open = try store(asks: choice())
    #expect(questionsNeed(of: chat, store: open, now: now) != nil)
    #expect(questionsNeed(of: chat, store: open, now: now) { $0 == day } == nil)
    // An answer that waits in the inbox, from here or from another window.
    let waiting = messageJSON("m1", "Tuesday", run: nil).replacingOccurrences(
        of: #""kept""#, with: #""answers": "c1", "kept""#)
    let held = Store()
    held.applySnapshot(
        MadeUp.snapshot(
            head: 100,
            waiting: [
                try chatRecord(
                    #"{"message": \#(waiting), "session": \#(sessionJSON())}"#)
            ]))
    held.applyRead(SessionGetReturns(session: try session(asks: choice()), atPos: 100))
    #expect(questionsNeed(of: chat, store: held, now: now) == nil)
}

@MainActor @Test func whatWasAskedReadsAsWordsOfTheModelOnceItIsOver() throws {
    #expect(rows(try store([choice()])).map(\.id) == ["run:r1"])
    let over = rows(
        try store([choice(ending: "answered"), messageJSON("m1", "Tuesday", run: "r2")]))
    #expect(over.map(\.id) == ["reply:c1", "run:r1", "message:m1"])
    guard case .reply(let words)? = over.first else { return }
    #expect(words.text.text == "Which day?" && words.text.source == .model)
}

@MainActor @Test func aReadyAnswerStandsUnderWhatWasAsked() throws {
    let answer = messageJSON("m1", "Tuesday", run: "r2").replacingOccurrences(
        of: #""kept""#, with: #""answers": "c1", "kept""#)
    let shown = rows(try store([choice(ending: "answered"), answer]))
    #expect(shown.map(\.id) == ["run:r1", "message:m1"])
    guard case .message(let row)? = shown.last else { return }
    #expect(row.asked?.text == "Which day?" && row.asked?.source == .model)
    // Taken back, it answers nothing, so the question is said by itself again.
    let taken = messageJSON("m1", "Tuesday", run: nil, takenBack: true).replacingOccurrences(
        of: #""kept""#, with: #""answers": "c1", "kept""#)
    let without = rows(try store([choice(ending: "taken_back"), taken]))
    #expect(without.map(\.id).contains("reply:c1"))
}

@MainActor @Test func severalMarkedAnswersReadAsOneMessage() throws {
    let answer = messageJSON("m1", "And the bill", run: "r2").replacingOccurrences(
        of: #""kept""#,
        with: #""answers": "c1", "picked": [\#(madeUpWords("Tuesday", source: "model"))], "kept""#)
    guard case .message(let row)? = rows(try store([choice(ending: "answered"), answer])).last
    else {
        Issue.record("The answer is gone")
        return
    }
    let said = row.said.compactMap { if case .saved(let text) = $0 { text.text } else { nil } }
    #expect(said == ["Tuesday", "And the bill"])
    let edit = MessageEdit(try chatRecord(answer), since: nil)
    #expect(edit.text == "Tuesday\nAnd the bill")
}

@MainActor @Test func whatOnlyTheOwnerCanFinishStaysInTheTalk() throws {
    let item = #"""
        {"kind": "handed", "id": "h1", "run": "r1", "at": "2026-12-09T22:15:10Z",
         "what": \#(madeUpWords("Pay the made-up bill")), "opens": "https://pay.example.com/a?b=1"}
        """#
    #expect(rows(try store([item])).map(\.id) == ["handed:h1", "run:r1"])
}

@Test func theWholeAddressIsShownWhenItIsMoreThanTheSite() throws {
    let site = try #require(handedPage(try handed("https://pay.example.com/")))
    #expect(site.host == "pay.example.com" && site.wholeAddress == nil && site.press == "Open")
    let more = try #require(handedPage(try handed("https://pay.example.com/a?b=1")))
    #expect(more.wholeAddress == "https://pay.example.com/a?b=1")
    let plain = try #require(handedPage(try handed("http://pay.example.com")))
    #expect(plain.wholeAddress == "http://pay.example.com")
    let search = try #require(
        handedPage(try handed("https://find.example.com/?q=bill", search: "bill")))
    #expect(search.search?.text == "bill" && search.press == "Search the web")
    // An address that hides where it goes has no press at all.
    #expect(handedPage(try handed("https://bank.example.com@else.example.com/")) == nil)
}

/// A chat's sends, and the far end that answers them.
@MainActor private func sendRig() throws -> (acts: ActRig, sends: ChatSends) {
    let acts = ActRig()
    acts.link.store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 1))
    _ = acts.link.store.openTimeline(of: chat)
    acts.link.store.applyNewestPage(MadeUp.timelinePage([], at: 1), of: chat)
    return (acts, ChatSends(session: chat, acts: acts.runner, store: acts.link.store) {})
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadyAnswerNamesTheChoiceAndGoesOnce() async throws
{
    let (acts, sends) = try sendRig()
    let farEnd = await acts.link.connect()
    async let sent: Void = sends.send("Tuesday", to: day)
    let call = await sentCall(farEnd)
    guard case .object(let params)? = call["params"] else { return }
    #expect(params["text"] == .string("Tuesday") && params["answers"] == .string("c1"))
    // The card is gone from the press on, and a second press sends nothing.
    #expect(sends.isAnswered(day))
    await sends.send("Wednesday", to: day)
    #expect(sends.sends.count == 1)
    await farEnd.write(
        resultLine(
            callNumber(call),
            SessionSendReturns(message: ItemId(rawValue: "m9"), kept: false, atPos: 5)))
    await sent
    #expect(sends.isAnswered(day))
    // From here on the service's records decide. The answer was taken back, so
    // the chat still asks, and the card must stand again.
    let store = acts.link.store
    store.applyRead(SessionGetReturns(session: try session(asks: choice()), atPos: 9))
    store.applyNewestPage(
        MadeUp.timelinePage(
            [try chatRecord(messageJSON("m9", "Tuesday", run: nil, takenBack: true))], at: 9),
        of: chat)
    let need = questionsNeed(of: chat, store: store, now: now) { sends.isAnswered($0) }
    #expect(need != nil)
}

// The card's own answer: marked, typed, or both.

@MainActor @Test(.timeLimit(.minutes(1))) func wordsOfTheirOwnGoAsAMessageAndCloseTheCard()
    async throws
{
    let (acts, sends) = try sendRig()
    let farEnd = await acts.link.connect()
    let answer = sends.answer(to: try chatRecord(choice()))
    // The page makes the card anew each time it is drawn.
    #expect(sends.answer(to: try chatRecord(choice())) === answer)
    #expect(!answer.canSend)
    answer.typed = "  Not this week "
    async let sent: Void = answer.send()
    let call = await sentCall(farEnd)
    guard case .object(let params)? = call["params"] else { return }
    // The service takes only the ready answers as an answer.
    #expect(params["text"] == .string("Not this week") && params["answers"] == nil)
    #expect(sends.isAnswered(day))
    await farEnd.write(
        refusalLine(
            callNumber(call), madeUpRefusal("not_open", kind: .conflict, effect: .none)))
    await sent
    // Nothing was saved: the card is back with the words, and only the card.
    #expect(!sends.isAnswered(day) && sends.givenBack == nil)
    #expect(sends.answer(to: try chatRecord(choice())).typed == "  Not this week ")
}

@MainActor @Test(.timeLimit(.minutes(1))) func severalAnswersAreMarkedAndGoTogether() async throws {
    let (acts, sends) = try sendRig()
    let farEnd = await acts.link.connect()
    let several = choice().replacingOccurrences(
        of: #""answers""#, with: #""several": true, "answers""#)
    let answer = sends.answer(to: try chatRecord(several))
    await answer.press(1)
    await answer.press(0)
    await answer.press(0)
    // A second press takes the mark away.
    #expect(answer.marked == [1])
    await answer.press(0)
    #expect(answer.marked == [0, 1] && sends.sends.isEmpty)
    answer.typed = "And Friday"
    async let sent: Void = answer.send()
    let call = await sentCall(farEnd)
    guard case .object(let params)? = call["params"] else { return }
    #expect(params["picked"] == .array([.string("Tuesday"), .string("Wednesday")]))
    #expect(params["text"] == .string("And Friday") && params["answers"] == .string("c1"))
    // On its way it reads as it will once it is saved.
    guard case .message(let row)? = rows(acts.link.store, sends: sends.rows).last else {
        Issue.record("The answer is not on its way")
        return
    }
    #expect(row.said.count == 3)
    await farEnd.write(
        resultLine(
            callNumber(call),
            SessionSendReturns(message: ItemId(rawValue: "m9"), kept: false, atPos: 5)))
    await sent
}

@Test func aQuestionSaysItsPlaceOnlyAmongOthers() throws {
    let place = { (number: Int, of: Int) in
        choice().replacingOccurrences(
            of: #""answers""#, with: #""number": \#(number), "of": \#(of), "answers""#)
    }
    #expect(choiceNumber(try chatRecord(place(1, 2))) == "1 of 2")
    #expect(choiceNumber(try chatRecord(place(1, 1))) == nil)
    #expect(choiceNumber(try chatRecord(choice())) == nil)
}

@MainActor @Test func aRunThatOnlyAskedLeavesNoEmptyReply() throws {
    let empty = replyJSON("a1").replacingOccurrences(of: "made-up reply", with: "")
    #expect(rows(try store([choice(), empty], asks: choice())).map(\.id) == ["run:r1"])
    let page = rows(try store([choice(ending: "answered"), empty]))
    #expect(page.map(\.id) == ["reply:c1", "run:r1"])
    // What "Copy" takes is then the question.
    guard case .runLine(let line)? = page.last else { return }
    #expect(line.reply?.text.text == "Which day?")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerThatWasNotSavedBringsTheCardBack()
    async throws
{
    let (acts, sends) = try sendRig()
    let farEnd = await acts.link.connect()
    async let sent: Void = sends.send("Tuesday", to: day)
    let call = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(call), madeUpRefusal("not_open", kind: .conflict, effect: .none)))
    await sent
    #expect(!sends.isAnswered(day))
    // The words are Lamplighter's, so they never land in the owner's composer.
    #expect(sends.givenBack == nil)
    #expect(sends.refused != nil)
}

// An app the chat needs.

/// What the chat asked for, and the message the service sent once it was there.
private func appAsk(ending: String? = nil) -> String {
    choice(ending: ending)
        .replacingOccurrences(of: "Which day?", with: "I need Slack for this.")
        .replacingOccurrences(
            of: #""answers":"#,
            with: #""app": {"service": "slack", "title": "Slack"}, "answers":"#)
}

private let connected = messageJSON("m2", "Slack is connected now. Go on with what I asked.")
    .replacingOccurrences(of: #""source": "you""#, with: #""source": "harness""#)
    .replacingOccurrences(of: #""sent_from""#, with: #""answers": "c1", "sent_from""#)

@MainActor @Test func anAppThatIsConnectedIsALineAndNoMessageOfTheOwners() throws {
    let shown = rows(try store([appAsk(ending: "connected"), connected]))
    guard case .reply(let why)? = shown.first else {
        Issue.record("the reason is gone")
        return
    }
    #expect(why.text.text == "I need Slack for this.")
    let line = ChatRow.connected(
        ItemId(rawValue: "m2"), [.record(RecordText("Slack")), .words("'s connected.")])
    #expect(shown.contains(line))
    #expect(!shown.contains { if case .message = $0 { true } else { false } })
}

@MainActor @Test func anAppPutOffHasNoCardUntilItsTime() throws {
    let later = MadeUp.attention(
        "connect:c1",
        with: [
            "kind": .string("connect"), "session": .string("s1"),
            "put_off_until": .string("2026-12-20T09:00:00Z"),
        ])
    let held = Store()
    held.applySnapshot(MadeUp.snapshot(head: 1, attention: [later]))
    held.applyRead(SessionGetReturns(session: try session(asks: appAsk()), atPos: 100))
    let until = later.putOffUntil!.date
    #expect(questionsNeed(of: chat, store: held, now: until.addingTimeInterval(-60)) == nil)
    #expect(questionsNeed(of: chat, store: held, now: until) != nil)
}

@MainActor @Test func aConnectedLineWhoseAskIsFurtherBackSaysTheServicesWords() throws {
    let shown = rows(try store([connected]))
    let divider = shown.contains {
        if case .divider(_, let words) = $0 { words.source == .harness } else { false }
    }
    #expect(divider)
}
