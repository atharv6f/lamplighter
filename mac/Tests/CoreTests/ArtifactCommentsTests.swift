// The owner's comments on an artifact: what a press in the page may do, the
// cards and marks its comments give, the comments among a chat's rows, and
// each press on a card.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")
private let chat = SessionId(rawValue: "s1")

private func part(_ number: Int) -> PartId {
    PartId(rawValue: "p-" + String(repeating: "0", count: 11) + String(number))
}

/// An artifact with this many parts.
private func shown(parts: Int = 2) throws -> ShownArtifact {
    let text = (1...parts).map {
        #"{"id":"\#(part($0).rawValue)","kind":"text","name":"","settings":{},"body":{}}"#
    }
    return ShownArtifact(
        artifact: Artifact(
            id: id, type: .document, title: "Picnic plan", private: false, outside: false,
            version: 7),
        version: 7,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 12, spacing: .normal, corners: 6),
        parts: try JSONDecoder().decode(
            [ArtifactPart].self, from: Data("[\(text.joined(separator: ","))]".utf8)))
}

private func press(_ part: String?, _ label: String = "What to bring", words: String = "")
    -> SaidPress
{
    SaidPress(part: part, label: label, words: words, before: "a ", after: " b")
}

private func at(_ minute: Int) -> Time {
    Time(Date(timeIntervalSince1970: 1_796_854_504 + Double(minute) * 60))
}

private func text(_ words: String, _ source: TextSource = .you) -> MarkedText {
    MarkedText(text: words, source: source, unseen: [], cut: false)
}

/// A comment whose lines are in these states, a minute apart.
private func comment(
    _ name: String, _ states: CommentState..., on place: Int? = 1, from minute: Int = 0,
    changed: Bool = false, parts: [Int] = []
) -> LinkRecords.Comment {
    LinkRecords.Comment(
        id: CommentId(rawValue: name), artifact: id, part: place.map(part),
        label: place == nil ? nil : "What to bring", session: chat, changed: changed,
        parts: parts.map(part),
        lines: states.enumerated().map { place, state in
            let mine = [.waiting, .undone, .kept].contains(state)
            return CommentLine(
                number: place + 1, at: at(minute + place), by: mine ? .you : .lamplighter,
                state: state,
                text: text("\(state.rawValue) \(place + 1)", mine ? .you : .model))
        })
}

@Test func aPressIsTakenOnlyOnAPartTheArtifactHas() throws {
    let artifact = try shown()
    let pressed = try #require(
        PressedPart(press(part(2).rawValue, " What \n to  bring "), in: artifact))
    #expect(pressed.part == part(2))
    #expect(pressed.version == 7)
    #expect(pressed.label == RecordText("What to bring"))
    #expect(pressed.marked == nil)
    #expect(PressedPart(press("p-0000000000ff"), in: artifact) == nil)
    #expect(PressedPart(press("<script>"), in: artifact) == nil)
    #expect(PressedPart(press(nil), in: artifact) == nil)
}

@Test func theWordsMarkedGoAlongAndAreNeverTooLong() throws {
    let artifact = try shown()
    let id = part(1).rawValue
    let some = try #require(PressedPart(press(id, words: "bread"), in: artifact))
    #expect(some.marked == MarkedWords(before: "a ", words: "bread", after: " b"))
    let long = String(repeating: "x", count: 5_000)
    let much = try #require(PressedPart(press(id, long, words: long), in: artifact))
    #expect(much.marked?.words.count == PressedPart.mostMarked)
    #expect(much.label == RecordText(String(repeating: "x", count: 59) + "…"))
}

@Test func onAPageOfOnePartTheThingPressedIsWhatTheCommentIsAbout() throws {
    let pressed = try #require(PressedPart(press(nil, "Rent"), in: shown(parts: 1)))
    #expect(pressed.part == part(1))
    #expect(pressed.marked == MarkedWords(before: "", words: "Rent", after: ""))
}

@Test func onlyWhatTheScriptCanSayIsHeard() {
    #expect(
        SaidByPage(
            #"{"say":"pressed","press":{"part":null,"label":"a","words":"","before":"","after":""}}"#
        )
            == .pressed(SaidPress(part: nil, label: "a", words: "", before: "", after: "")))
    #expect(SaidByPage(#"{"say":"let_go"}"#) == .letGo)
    #expect(SaidByPage(#"{"say":"began"}"#) == .began)
    #expect(SaidByPage(#"{"say":"place","top":-12}"#) == .place(-12))
    #expect(SaidByPage(#"{"say":"place","top":null}"#) == .place(nil))
    #expect(SaidByPage(#"{"say":"scrolled","to":"x"}"#) == .scrolled("x"))
    #expect(SaidByPage(#"{"say":"pressed"}"#) == nil)
    #expect(SaidByPage(#"{"say":"send"}"#) == nil)
    #expect(SaidByPage("pressed") == nil)
}

@Test func theCardsAreTheOpenCommentsWithThoseThatAskFirst() {
    let cards = CommentCards([
        comment("working", .waiting, on: 1),
        comment("done", .waiting, .done, on: 2, changed: true, parts: [2, 3]),
        comment("kept", .waiting, .done, .kept, changed: true, parts: [4]),
        comment("undone", .waiting, .done, .undone),
        comment("asks", .waiting, .asks),
        comment("again", .waiting, .done, .undone, .waiting, on: nil),
    ])
    #expect(cards.cards.map(\.id.rawValue) == ["asks", "done", "working", "again"])
    #expect(cards.done.map(\.id.rawValue) == ["done"])
    #expect(cards.working == [part(1).rawValue])
    #expect(cards.changed == [part(2), part(3)].map(\.rawValue))
    // The Undo before a reply says nothing on the card, and the next press
    // still names the last line.
    #expect(cards.cards[3].lines.map(\.state) == [.waiting, .done, .waiting])
    #expect(cards.cards[3].last == 4)
}

@Test func eachThingWrittenIsARowWithItsOwnAnswer() {
    let rows = commentRows(comment("c", .waiting, .asks, .waiting, .done, .undone, .waiting))
    #expect(rows.map(\.words) == [1, 3, 6].map { .saved(text("waiting \($0)")) })
    #expect(
        rows.map(\.answer) == [text("asks 2", .model), text("done 4", .model), nil])
    #expect(rows.map(\.undone) == [false, true, false])
    #expect(Set(rows.map(\.id)).count == 3)
}

@Test func aCommentStandsBeforeTheNextMessageAndNeverInAnAnswer() {
    func message(_ id: String, send: Int? = nil) -> ChatRow {
        .message(
            MessageRow(
                id: id, text: .typed(RecordText(id)), images: [], files: [], moment: .saved,
                skill: nil, about: nil, send: send))
    }
    func line(_ id: String) -> ChatRow { .divider(ItemId(rawValue: id), text(id)) }
    let rows = [message("m1"), line("l1"), line("l2"), message("m2"), message("sending", send: 1)]
    let times = ["message:m1": at(10), "message:m2": at(20)]
    let comments = [5, 11, 25].flatMap { commentRows(comment("c\($0)", .waiting, from: $0)) }
    let all = withComments(comments, in: rows, times: times, holdsStart: true)
    #expect(
        all.map(\.id) == [
            "comment:c5:1", "message:m1", "line:l1", "line:l2", "comment:c11:1", "message:m2",
            "comment:c25:1", "message:sending",
        ])
    // One from before the first row read waits for the page it belongs to.
    let later = withComments(comments, in: rows, times: times, holdsStart: false)
    #expect(later.first?.id == "message:m1")
    #expect(later.count == all.count - 1)
}

/// A chat with comments, on a link with a service the test plays.
@MainActor private struct Beside {
    let acts = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    let comments: ChatComments
    let beside: CommentedArtifact

    init() async {
        farEnd = await acts.link.connect()
        comments = ChatComments(session: chat, acts: acts.runner, loader: acts.link.loader)
        beside = CommentedArtifact(
            of: OpenArtifact(id, loader: acts.link.loader), beside: comments,
            loader: acts.link.loader)
    }

    /// Answers the reads of the chat's comments and the artifact's.
    func holds(_ saved: [LinkRecords.Comment]) async {
        let loader = acts.link.loader
        async let first: Void = loader.open(Calls.sessionComments, comments.read)
        await answer(SessionCommentsReturns(comments: saved, rev: Rev(rawValue: "1"), atPos: 1))
        await first
        async let second: Void = loader.open(Calls.artifactComments, beside.read)
        await answer(ArtifactCommentsReturns(comments: saved, rev: Rev(rawValue: "1"), atPos: 1))
        await second
    }

    /// Answers the next call, and gives its method and params.
    @discardableResult func answer(_ returns: some Encodable) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), returns))
        guard case .object(var params)? = call["params"] else { return [:] }
        params["method"] = call["method"]
        return params
    }

    func refuse(_ reason: String) async {
        let call = await sentCall(farEnd)
        await farEnd.write(refusalLine(callNumber(call), madeUpRefusal(reason, kind: .conflict)))
    }

    func card(_ name: String) throws -> CommentCard {
        try #require(beside.cards.cards.first { $0.id.rawValue == name })
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentGoesToThePartPressedAndShowsAtOnce()
    async throws
{
    let rig = await Beside()
    rig.comments.press(press(part(2).rawValue, words: "bread"), in: try shown())
    #expect(rig.beside.marks.contains(#""pressed":"\#(part(2).rawValue)""#))
    async let sent = rig.comments.send("Shorter")
    let call = await sentCall(rig.farEnd)
    #expect(rig.comments.pressed == nil)
    #expect(rig.comments.rows.map(\.onItsWay) == [.sending])
    #expect(rig.comments.rows.map(\.label) == [RecordText("What to bring")])
    guard case .object(let params)? = call["params"], case .string(let made)? = params["comment"]
    else {
        Issue.record("no comment was sent")
        return
    }
    #expect(made.wholeMatch(of: /c-[0-9a-f]{12}/) != nil)
    #expect(params["part"] == .string(part(2).rawValue))
    #expect(params["version"] == .int(7))
    #expect(params["session"] == .string("s1"))
    let saved = comment(made, .waiting, on: 2)
    await rig.farEnd.write(
        resultLine(callNumber(call), ArtifactCommentReturns(comment: saved, atPos: 2)))
    #expect(await sent == nil)
    #expect(rig.comments.rows.map(\.onItsWay) == [nil])
    // The service's own record takes its row's place.
    await rig.holds([saved])
    #expect(rig.comments.rows.map(\.words) == [.saved(text("waiting 1"))])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentThatWasNotTakenComesBackWithItsPart()
    async throws
{
    let rig = await Beside()
    rig.comments.press(press(part(1).rawValue), in: try shown())
    let part = rig.comments.pressed
    async let sent = rig.comments.send("Shorter")
    await rig.refuse("no_such")
    #expect(await sent == "Shorter")
    #expect(rig.comments.pressed == part)
    #expect(rig.comments.rows.isEmpty)
    #expect(rig.comments.refused != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePartIsLetGo() async throws {
    let rig = await Beside()
    let artifact = try shown()
    rig.comments.press(press(part(1).rawValue), in: artifact)
    rig.comments.press(press("p-0000000000ff"), in: artifact)
    #expect(rig.comments.pressed == nil)
    rig.comments.press(press(part(1).rawValue), in: artifact)
    rig.beside.heard(#"{"say":"let_go"}"#)
    #expect(rig.comments.pressed == nil)
    rig.comments.press(press(part(1).rawValue), in: artifact)
    rig.comments.closed(ArtifactId(rawValue: "a-00000000000b"))
    #expect(rig.comments.pressed != nil)
    rig.comments.closed(id)
    #expect(rig.comments.pressed == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUndoThatWouldLoseALaterChangeAsksFirst()
    async throws
{
    let rig = await Beside()
    let saved = comment("c1", .waiting, .done, changed: true)
    await rig.holds([saved])
    let card = try rig.card("c1")
    async let pressed: Void = rig.comments.undo(card)
    let first = await rig.answer(
        ArtifactCommentUndoReturns(comment: saved, changedUpTo: 9, atPos: 2))
    await pressed
    #expect(first["after"] == .int(2))
    #expect(first["up_to"] == nil)
    #expect(rig.comments.question?.card == card)
    async let both: Void = rig.comments.undoBoth()
    let second = await rig.answer(
        ArtifactCommentUndoReturns(
            comment: comment("c1", .waiting, .done, .undone), changedUpTo: nil, atPos: 3))
    await both
    #expect(second["up_to"] == .int(9))
    #expect(rig.comments.question == nil)
    #expect(rig.comments.busy.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func undoAllGoesFromTheNewestAndStopsAtAQuestion()
    async throws
{
    let rig = await Beside()
    let saved = ["c1", "c2", "c3"].map { comment($0, .waiting, .done, changed: true) }
    await rig.holds(saved)
    async let pressed: Void = rig.comments.undoAll(rig.beside.cards.done)
    let first = await rig.answer(
        ArtifactCommentUndoReturns(comment: saved[2], changedUpTo: nil, atPos: 2))
    let second = await rig.answer(
        ArtifactCommentUndoReturns(comment: saved[1], changedUpTo: 9, atPos: 2))
    await pressed
    #expect(first["comment"] == .string("c3"))
    #expect(second["comment"] == .string("c2"))
    #expect(rig.comments.question?.card.id.rawValue == "c2")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLatePressSaysWhyItDidNothing() async throws {
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .asks)])
    let card = try rig.card("c1")
    async let replied = rig.comments.reply(card, "Bread")
    await rig.refuse("changed_since_shown")
    #expect(await replied == false)
    #expect(rig.comments.problems[card.id]?.message?.text == "made-up words")
    async let again = rig.comments.reply(card, "Bread")
    let sent = await rig.answer(
        ArtifactCommentReplyReturns(comment: comment("c1", .waiting, .asks, .waiting), atPos: 2))
    #expect(await again)
    #expect(sent["text"] == .string("Bread"))
    #expect(rig.comments.problems.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneCardStandsBesideItsPartAndIsFollowed()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .done, on: 2, parts: [2])])
    #expect(rig.beside.besideItsPart?.id.rawValue == "c1")
    #expect(rig.beside.marks.contains(#""follow":"\#(part(2).rawValue)""#))
    rig.beside.heard(#"{"say":"place","top":140}"#)
    #expect(rig.beside.place == 140)
    rig.comments.show(CommentId(rawValue: "c1"))
    #expect(rig.beside.partToShow == part(2).rawValue)
}
