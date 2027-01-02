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
func artifactShown(parts: Int = 2, type: ArtifactType = .document) throws -> ShownArtifact {
    let text = (1...parts).map {
        #"{"id":"\#(part($0).rawValue)","kind":"text","name":"","settings":{},"body":{}}"#
    }
    return ShownArtifact(
        artifact: Artifact(
            id: id, type: type, title: "Picnic plan", keptHere: false, outside: false,
            version: 7),
        version: 7,
        look: ArtifactLook(
            name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
            accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia",
            headingSize: 22, textSize: 12, spacing: .normal, corners: 6),
        parts: try JSONDecoder().decode(
            [ArtifactPart].self, from: Data("[\(text.joined(separator: ","))]".utf8)))
}

private func press(
    _ part: String?, _ label: String = "What to bring", words: String = "", at: String? = nil
) -> SaidPress {
    SaidPress(part: part, at: at, label: label, words: words, before: "a ", after: " b")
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
    changed: Bool = false, parts: [Int] = [], landedIn: Int? = nil, inChat: Bool = true,
    tab: PartId? = nil
) -> LinkRecords.Comment {
    LinkRecords.Comment(
        id: CommentId(rawValue: name), artifact: id, part: place.map(part), tab: tab,
        label: place == nil ? nil : "What to bring", session: chat,
        writtenInChat: inChat, changed: changed,
        parts: parts.map(part),
        lines: states.enumerated().map { place, state in
            let mine = [.waiting, .undone, .kept].contains(state)
            return CommentLine(
                number: place + 1, at: at(minute + place), by: mine ? .you : .lamplighter,
                state: state,
                text: text("\(state.rawValue) \(place + 1)", mine ? .you : .model),
                landedIn: state == .done ? landedIn : nil)
        })
}

@Test func anAnswerThatChangedTheArtifactHasItsCardUnderIt() {
    let made = commentRows(comment("c1", .waiting, .done, changed: true, landedIn: 8))
    #expect(made.map(\.changed?.id) == [id])
    #expect(made.first?.changed?.changedBy == .comment(CommentId(rawValue: "c1")))
    let none = [
        // It only answered, it is still at it, or the change was taken back.
        comment("c2", .waiting, .done), comment("c3", .waiting),
        comment("c4", .waiting, .done, .undone, landedIn: 8),
        // The line of one written at the part leads to the artifact already.
        comment("c5", .waiting, .done, changed: true, landedIn: 8, inChat: false),
    ]
    #expect(none.flatMap(commentRows).count == 4)
    #expect(none.flatMap(commentRows).allSatisfy { $0.changed == nil })
}

@Test func aPressIsTakenOnlyOnAPartTheArtifactHas() throws {
    let artifact = try artifactShown()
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
    let artifact = try artifactShown()
    let id = part(1).rawValue
    let some = try #require(PressedPart(press(id, words: "bread"), in: artifact))
    #expect(some.marked == MarkedWords(before: "a ", words: "bread", after: " b"))
    let long = String(repeating: "x", count: 5_000)
    let much = try #require(PressedPart(press(id, long, words: long), in: artifact))
    #expect(much.marked?.words == String(repeating: "x", count: 2_000))
    #expect(much.shownMarked == RecordText(much.marked?.words ?? ""))
    #expect(some.shownMarked == RecordText("bread"))
    #expect(much.label == RecordText(String(repeating: "x", count: 59) + "…"))
}

@Test func inAPageTheThingPressedIsWhatTheCommentIsAbout() throws {
    let page = try artifactShown(parts: 1, type: .page)
    let pressed = try #require(PressedPart(press(nil, "Rent", at: "main > p"), in: page))
    #expect(pressed.part == part(1))
    #expect(pressed.marked == MarkedWords(before: "", words: "Rent", after: "", at: "main > p"))
    #expect(pressed.shownMarked == nil)
    // No more goes along than the label shows.
    let long = String(repeating: "x", count: 100)
    let cut = try #require(PressedPart(press(nil, long, at: "p"), in: page))
    #expect(cut.label == RecordText((cut.marked?.words ?? "") + "…"))
    // A drawing says nothing, and is named all the same.
    let silent = try #require(PressedPart(press(nil, " ", at: "svg"), in: page))
    #expect(silent.label == RecordText("Something here"))
    #expect(silent.marked?.words == "")
    #expect(PressedPart(press(nil, "Rent"), in: page) == nil)
    let words = try #require(PressedPart(press(nil, "Rent", words: "Rent"), in: page))
    #expect(words.marked == MarkedWords(before: "a ", words: "Rent", after: " b"))
}

@Test func onlyWhatTheScriptCanSayIsHeard() {
    #expect(
        SaidByPage(
            #"{"say":"pressed","press":{"part":null,"label":"a","words":"","before":"","after":""}}"#
        )
            == .pressed(SaidPress(part: nil, label: "a", words: "", before: "", after: "")))
    #expect(SaidByPage(#"{"say":"let_go"}"#) == .letGo)
    #expect(SaidByPage(#"{"say":"began"}"#) == .began)
    let place = PlaceInPage(left: 1, top: -2, width: 3, height: 4)
    #expect(SaidByPage(#"{"say":"places","places":{"c1":[1,-2,3,4]}}"#) == .places(["c1": place]))
    #expect(SaidByPage(#"{"say":"places","places":{"c1":[1,2,3]}}"#) == nil)
    let over =
        #"{"say":"over","press":{"part":null,"at":"p","label":"a","words":"","before":"","after":""},"box":[1,-2,3,4]}"#
    let press = SaidPress(part: nil, at: "p", label: "a", words: "", before: "", after: "")
    #expect(SaidByPage(over) == .over(PartUnderPointer(press, at: place)))
    #expect(SaidByPage(#"{"say":"over"}"#) == .over(nil))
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
    // One on all of it has no place to mark.
    #expect(cards.cards.map { $0.mark?.isWorking } == [false, false, true, nil])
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
    // A delete from any of them names the whole comment by its first words.
    #expect(rows.map(\.first) == Array(repeating: text("waiting 1"), count: 3))
    #expect(Set(rows.map(\.id)).count == 3)
}

@Test func aCommentStandsBeforeTheNextMessageAndNeverInAnAnswer() {
    func message(_ id: String, send: Int? = nil) -> ChatRow {
        .message(
            MessageRow(
                id: id, text: .typed(RecordText(id)), picked: [], images: [], files: [], links: [],
                moment: .saved,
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

private let plan = PartId(rawValue: "p-0000000000a1")
private let map = PartId(rawValue: "p-0000000000a2")

/// A chat with comments, on a link with a service the test plays.
@MainActor private struct Beside {
    let acts = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    let comments: ChatComments
    let tabs: ArtifactTabs
    let beside: CommentedArtifact

    init() async {
        farEnd = await acts.link.connect()
        comments = ChatComments(
            session: chat, acts: acts.runner, loader: acts.link.loader,
            unsent: ChatDraft(text: "", attachments: nil))
        tabs = ArtifactTabs(id, loader: acts.link.loader, acts: nil)
        beside = CommentedArtifact(of: tabs, beside: comments, loader: acts.link.loader)
    }

    /// Answers the read of the artifact itself, which is then on the screen.
    func shows(_ type: ArtifactType) async throws {
        let made = try artifactShown(parts: 1, type: type)
        let loader = acts.link.loader
        async let first: Void = loader.open(Calls.artifactGet, tabs.open.read)
        await answer(
            ArtifactGetReturns(
                artifact: made.artifact, version: 7, look: made.look, tabs: [],
                parts: #"[{"id":"\#(part(1).rawValue)","kind":"text","parent":null,"name":"","#
                    + #""settings":{},"body":{}}]"#,
                nextOffset: nil, rev: Rev(rawValue: "1"), atPos: 1))
        await first
        await tabs.open.follow()
    }

    /// The artifact has two tabs, and shows the first.
    func hasTabs() async throws {
        async let read: Void = acts.link.loader.open(Calls.artifactGet, tabs.open.read)
        let given = try artifactShown()
        await answer(
            ArtifactGetReturns(
                artifact: given.artifact, version: given.version, look: given.look,
                tabs: [
                    ArtifactTab(id: plan, name: "Plan", type: .document),
                    ArtifactTab(id: map, name: "Map", type: .document),
                ],
                tab: plan,
                parts: #"[{"id":"\#(part(1).rawValue)","kind":"text","parent":"\#(plan.rawValue)","#
                    + #""name":"","settings":{},"body":{}}]"#,
                rev: Rev(rawValue: "1"), atPos: 1))
        await read
        await tabs.open.follow()
    }

    /// What the page says of the pointer.
    func pointer(_ part: PartId?) {
        guard let part else { return beside.heard(#"{"say":"over"}"#) }
        let press =
            #"{"part":"\#(part.rawValue)","label":"a","words":"","before":"","after":""}"#
        beside.heard(#"{"say":"over","press":\#(press),"box":[1,2,3,4]}"#)
    }

    /// Writes this at the first part and sends it, and gives the refusal once
    /// `meanwhile` is done.
    func refusedThere(_ words: String, meanwhile: () throws -> Void) async throws -> CommentId {
        comments.press(press(part(1).rawValue), in: try artifactShown())
        comments.write()
        comments.draft = words
        async let sent: Void = comments.sendFromThere()
        let call = await sentCall(farEnd)
        let name = try #require(comments.opened)
        try meanwhile()
        await farEnd.write(
            refusalLine(callNumber(call), madeUpRefusal("no_such", kind: .conflict)))
        await sent
        return name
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
    rig.comments.press(press(part(2).rawValue, words: "bread"), in: try artifactShown())
    #expect(rig.beside.marks.contains(#""key":"pressed","part":"\#(part(2).rawValue)""#))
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
    await sent
    #expect(rig.comments.rows.map(\.onItsWay) == [nil])
    // The service's own record takes its row's place.
    await rig.holds([saved])
    #expect(rig.comments.rows.map(\.words) == [.saved(text("waiting 1"))])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentThatWasNotTakenComesBackWithItsPart()
    async throws
{
    let rig = await Beside()
    rig.comments.press(press(part(1).rawValue), in: try artifactShown())
    let part = rig.comments.pressed
    var back: [String] = []
    rig.comments.takeBack = {
        back.append($0); return true
    }
    async let sent = rig.comments.send("Shorter")
    await rig.refuse("no_such")
    await sent
    #expect(back == ["Shorter"])
    #expect(rig.comments.pressed == part)
    #expect(rig.comments.rows.isEmpty)
    #expect(rig.comments.refused != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoChatNoPartIsPressed() async throws {
    let rig = await Beside()
    let comments = ChatComments(ofNoChat: rig.acts.link.loader)
    comments.press(press(part(1).rawValue), in: try artifactShown())
    #expect(!comments.canWrite)
    #expect(comments.pressed == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePartIsLetGo() async throws {
    let rig = await Beside()
    let artifact = try artifactShown()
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
    // The first one written changed the artifact last but one.
    let landed = ["c1": 8, "c2": 7, "c3": 9]
    let saved = ["c1", "c2", "c3"].map {
        comment($0, .waiting, .done, changed: true, landedIn: landed[$0])
    }
    await rig.holds(saved)
    async let pressed: Void = rig.comments.undoAll(rig.beside.cards.done)
    let first = await rig.answer(
        ArtifactCommentUndoReturns(comment: saved[2], changedUpTo: nil, atPos: 2))
    let second = await rig.answer(
        ArtifactCommentUndoReturns(comment: saved[0], changedUpTo: 9, atPos: 2))
    await pressed
    #expect(first["comment"] == .string("c3"))
    #expect(second["comment"] == .string("c1"))
    #expect(rig.comments.question?.card.id.rawValue == "c1")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLatePressSaysWhyItDidNothing() async throws {
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .asks)])
    let card = try rig.card("c1")
    rig.comments.replies[card.id] = "Bread"
    async let replied = rig.comments.reply(card)
    await rig.refuse("changed_since_shown")
    #expect(await replied == false)
    #expect(rig.comments.replies[card.id] == "Bread")
    #expect(rig.comments.problems[card.id]?.message?.text == "made-up words")
    async let again = rig.comments.reply(card)
    let sent = await rig.answer(
        ArtifactCommentReplyReturns(comment: comment("c1", .waiting, .asks, .waiting), atPos: 2))
    #expect(await again)
    #expect(sent["text"] == .string("Bread"))
    #expect(rig.comments.replies.isEmpty)
    #expect(rig.comments.problems.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachCommentIsMarkedAndItsPlaceIsKnown()
    async throws
{
    let rig = await Beside()
    await rig.holds([
        comment("c1", .waiting, .done, on: 2, parts: [2]), comment("c2", .waiting, on: 1),
    ])
    let c1 = CommentId(rawValue: "c1")
    #expect(rig.beside.marks.contains(#""key":"c1","part":"\#(part(2).rawValue)""#))
    rig.beside.heard(#"{"say":"places","places":{"c1":[0,140,10,10]}}"#)
    #expect(rig.beside.place(of: c1)?.top == 140)
    #expect(rig.beside.place(of: CommentId(rawValue: "c2")) == nil)
    rig.comments.show(c1, on: id)
    #expect(rig.beside.placeToShow?.contains(part(2).rawValue) == true)
    #expect(rig.comments.opened == c1)
    // Out of the way, nothing of them is marked. Going to one brings them back.
    rig.comments.hide(true)
    #expect(!rig.beside.marks.contains("c1"))
    #expect(rig.comments.opened == nil)
    rig.comments.open(c1)
    #expect(rig.beside.marks.contains("c1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsWrittenAtThePartOpensItsCardThereAtOnce()
    async throws
{
    let rig = await Beside()
    rig.comments.press(press(part(2).rawValue), in: try artifactShown())
    // A press in a document may be the start of typing there.
    #expect(!rig.comments.isWriting)
    rig.beside.write()
    #expect(rig.comments.isWriting)
    rig.comments.draft = "Shorter"
    async let sent: Void = rig.comments.sendFromThere()
    let call = await sentCall(rig.farEnd)
    guard case .object(let params)? = call["params"], case .string(let made)? = params["comment"]
    else {
        Issue.record("no comment was sent")
        return
    }
    #expect(params["written_in_chat"] == .bool(false))
    #expect(rig.comments.draft.isEmpty && !rig.comments.isWriting && rig.comments.pressed == nil)
    #expect(rig.comments.opened?.rawValue == made)
    #expect(try rig.card(made).onItsWay == .sending)
    #expect(try rig.card(made).lines.map(\.text.text) == ["Shorter"])
    let saved = comment(made, .waiting, on: 2, inChat: false)
    await rig.farEnd.write(
        resultLine(callNumber(call), ArtifactCommentReturns(comment: saved, atPos: 2)))
    await sent
    #expect(try rig.card(made).onItsWay == nil)
    await rig.holds([comment(made, .waiting, .asks, on: 2, inChat: false)])
    #expect(try rig.card(made).state == .asks)
    #expect(rig.beside.cards.cards.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatWasNotTakenComesBackIntoTheFieldAtThePart()
    async throws
{
    let rig = await Beside()
    rig.comments.takeBack = { _ in
        Issue.record("it went into the chat's own field")
        return true
    }
    rig.comments.press(press(part(1).rawValue), in: try artifactShown())
    rig.comments.write()
    rig.comments.draft = "Shorter"
    async let sent: Void = rig.comments.sendFromThere()
    await rig.refuse("no_such")
    await sent
    #expect(rig.comments.draft == "Shorter")
    #expect(rig.comments.isWriting && rig.comments.pressed?.part == part(1))
    #expect(rig.comments.refusedThere != nil && rig.comments.refused == nil)
    #expect(rig.beside.cards.cards.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressInAPageOpensTheFieldUnlessWordsAreMarked()
    async throws
{
    let rig = await Beside()
    let page = try artifactShown(parts: 1, type: .page)
    rig.comments.press(press(nil, "Rent", at: "p"), in: page)
    #expect(rig.comments.isWriting)
    rig.comments.draft = "Red"
    rig.comments.press(press(nil, "Rent", words: "Rent"), in: page)
    #expect(!rig.comments.isWriting)
    // What was typed is there again at the next part.
    rig.comments.write()
    #expect(rig.comments.draft == "Red")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyFromTheChatGoesUnderTheAnswerThere()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .asks)])
    let card = try #require(rig.comments.rows.first?.card)
    rig.comments.replies[card.id] = "Typed in the card"
    rig.comments.answer(card)
    #expect(rig.comments.takeTheNext)
    async let replied = rig.comments.reply("Rye")
    let sent = await rig.answer(
        ArtifactCommentReplyReturns(comment: comment("c1", .waiting, .asks, .waiting), atPos: 2))
    #expect(await replied)
    #expect(sent["text"] == .string("Rye") && sent["after"] == .int(2))
    #expect(!rig.comments.takeTheNext)
    #expect(rig.comments.replies[card.id] == "Typed in the card")
    rig.comments.answer(card)
    async let again = rig.comments.reply("Rye")
    await rig.refuse("changed_since_shown")
    #expect(await again == false)
    #expect(rig.comments.answering == card)
}

@Test func aCommentWrittenAtThePartIsOneRowThatSaysWhereItStands() {
    let rows = commentRows(comment("c", .waiting, .asks, .waiting, .done, inChat: false))
    #expect(rows.map(\.isWrittenInChat) == [false])
    #expect(rows.first?.card?.state == .done)
    let working = commentRows(comment("c", .waiting, .asks, .waiting, inChat: false))
    #expect(working.first?.card?.state == .working && working.first?.answer == nil)
    #expect(
        commentRows(comment("c", .waiting, .done, .undone, inChat: false)).first?.undone == true)
}

@Test func onlyTheNewestAnswerInTheChatTakesAPress() {
    let rows = commentRows(comment("c", .waiting, .done, .waiting, .asks))
    #expect(rows.map { $0.card != nil } == [false, true])
    #expect(commentRows(comment("c", .waiting, .done, .waiting)).allSatisfy { $0.card == nil })
}

@Test func aCardStandsUnderItsPlaceAndNeverPastAnEdge() {
    func card(_ left: Double, _ top: Double) -> [Double] {
        let at = PlaceInPage(left: left, top: top, width: 50, height: 20)
            .card(width: 300, height: 100, in: (width: 600, height: 400))
        return [at.left, at.top]
    }
    #expect(card(40, 60) == [40, 90])
    // No room under it, so it stands over it.
    #expect(card(500, 350) == [300, 240])
    // Scrolled out, it stays in view.
    #expect(card(40, -500) == [40, 0])
    #expect(card(40, 900) == [40, 300])
    // Something taller than the page leaves no room on either side.
    let tall = PlaceInPage(left: 0, top: 10, width: 50, height: 900)
        .card(width: 300, height: 100, in: (width: 600, height: 400))
    #expect(tall.top == 300)
}

@Test func foldedCommentsStandByTheirPlacesAndNeverOnEachOther() {
    func at(_ top: Double) -> PlaceInPage {
        PlaceInPage(left: 0, top: top, width: 10, height: 20)
    }
    let tops = FoldedPlaces.tops(
        [at(100), nil, at(90), at(-50), at(900), at(-5)], each: 34, in: 400)
    #expect(tops == [124, 0, 90, nil, nil, 34])
    // At the bottom they push each other up, so each can be pressed.
    let low = FoldedPlaces.tops([at(390), at(380), at(300)], each: 34, in: 400)
    #expect(low == [366, 332, 298])
}

/// Sends a comment and drops the link before its answer. The composer the
/// text goes back to is empty, or not.
@MainActor private func sentWithNoAnswer(_ rig: Beside, composerIsEmpty: Bool) async throws
    -> Composer
{
    let composer = Composer(isEmpty: composerIsEmpty)
    rig.comments.takeBack = { composer.take($0) }
    rig.comments.press(press(part(1).rawValue), in: try artifactShown())
    async let sent: Void = rig.comments.send("Shorter")
    _ = await sentCall(rig.farEnd)
    rig.acts.sendSwitch.mayBeSent = false
    await rig.farEnd.close()
    await sent
    #expect(rig.comments.rows.map(\.onItsWay) == [.notConfirmed])
    return composer
}

/// Where a text that saved nothing goes back to.
@MainActor private final class Composer {
    var texts: [String] = []
    var isEmpty: Bool

    init(isEmpty: Bool) { self.isEmpty = isEmpty }

    func take(_ text: String) -> Bool {
        if isEmpty { texts.append(text) }
        return isEmpty
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentRefusedWhenItGoesAgainByItselfComesBack()
    async throws
{
    let rig = await Beside()
    let composer = try await sentWithNoAnswer(rig, composerIsEmpty: true)
    let farEnd = await rig.acts.linkBack()
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("no_such", kind: .conflict)))
    await rig.acts.until { rig.comments.rows.isEmpty }
    #expect(composer.texts == ["Shorter"])
    #expect(rig.comments.pressed?.part == part(1))
    #expect(rig.comments.refused != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedCommentStaysWhileTheComposerHasOtherWords()
    async throws
{
    let rig = await Beside()
    let composer = try await sentWithNoAnswer(rig, composerIsEmpty: false)
    let farEnd = await rig.acts.linkBack()
    let first = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(first), madeUpRefusal("no_such", kind: .conflict)))
    // The composer was asked by then, since the refusal is noted just before.
    await rig.acts.until { rig.comments.refused != nil }
    #expect(rig.comments.rows.map(\.onItsWay) == [.notSaved])
    // The same comment goes again, and the second refusal gives it back.
    composer.isEmpty = true
    let name = try #require(rig.comments.rows.first?.comment)
    async let again: Void = rig.comments.tryAgain(name)
    let second = await sentCall(farEnd)
    guard case .object(let params)? = second["params"] else {
        Issue.record("no comment was sent")
        return
    }
    #expect(params["comment"] == .string(name.rawValue))
    await farEnd.write(refusalLine(callNumber(second), madeUpRefusal("no_such", kind: .conflict)))
    await again
    #expect(composer.texts == ["Shorter"])
    #expect(rig.comments.rows.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theCommentsStayWhenTheyCannotBeReadAgain()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .done, on: 2, parts: [2])])
    let rows = rig.comments.rows
    let marks = rig.beside.marks
    let loader = rig.acts.link.loader
    async let chatAgain: Void = loader.tryAgain(Calls.sessionComments, rig.comments.read)
    await rig.refuse("made_up")
    await chatAgain
    async let pageAgain: Void = loader.tryAgain(Calls.artifactComments, rig.beside.read)
    await rig.refuse("made_up")
    await pageAgain
    if case .loaded = loader.state(Calls.sessionComments, rig.comments.read) {
        Issue.record("the read did not fail")
    }
    #expect(rig.comments.rows == rows)
    #expect(rig.beside.marks == marks)
    #expect(rig.beside.cards.cards.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentGoneFromALaterListIsNotDrawnFromItsSend()
    async throws
{
    let rig = await Beside()
    await rig.holds([])
    rig.comments.press(press(part(1).rawValue), in: try artifactShown())
    async let sent: Void = rig.comments.send("Shorter")
    let call = await sentCall(rig.farEnd)
    guard case .object(let params)? = call["params"], case .string(let made)? = params["comment"]
    else { return }
    let saved = ArtifactCommentReturns(comment: comment(made, .waiting), atPos: 2)
    await rig.farEnd.write(resultLine(callNumber(call), saved))
    await sent
    // The list asked for before it was saved doesn't have it yet.
    #expect(rig.comments.rows.count == 1)
    async let again: Void = rig.acts.link.loader.tryAgain(Calls.sessionComments, rig.comments.read)
    await rig.answer(SessionCommentsReturns(comments: [], rev: Rev(rawValue: "2"), atPos: 3))
    await again
    #expect(rig.comments.rows.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentIsGoneToOnceAndOnTheArtifactItIsOn()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .done, on: 2)])
    let name = CommentId(rawValue: "c1")
    rig.comments.show(name, on: id)
    // The page before it closes only now.
    rig.comments.closed(ArtifactId(rawValue: "a-00000000000b"))
    #expect(rig.beside.placeToShow != nil)
    rig.comments.cameIntoView()
    #expect(rig.beside.placeToShow == nil)
    #expect(rig.comments.shown?.comment == name)
    rig.comments.show(name, on: id)
    #expect(rig.beside.placeToShow != nil)
    rig.comments.closed(id)
    #expect(rig.comments.shown == nil)
}

@Test(
    arguments: [
        // Words in a line: beside them, level with the line.
        (PlaceInPage(left: 40, top: 100, width: 60, height: 20), 100, 96),
        // Words over more lines: beside the first.
        (PlaceInPage(left: 40, top: 100, width: 300, height: 90), 340, 100),
        // No room beside it: over it, or under it at the top of the page.
        (PlaceInPage(left: 40, top: 100, width: 350, height: 20), 362, 72),
        (PlaceInPage(left: 40, top: 10, width: 350, height: 20), 362, 30),
        (PlaceInPage(left: 40, top: -50, width: 420, height: 90), 372, 40),
        // The line is cut by the edge of the page.
        (PlaceInPage(left: 40, top: -6, width: 60, height: 20), 100, 0),
        (PlaceInPage(left: 40, top: 290, width: 60, height: 20), 100, 272),
    ] as [(PlaceInPage, Double, Double)])
func theButtonCoversNoneOfTheWordsMarked(place: PlaceInPage, left: Double, top: Double) {
    let at = place.buttonBesideWords(side: 28, in: (400, 300))
    #expect(at == (left, top))
    let isClear =
        at.left >= place.right || at.left + 28 <= place.left || at.top >= place.bottom
        || at.top + 28 <= place.top
    #expect(isClear)
}

@Test func wordsThatFillThePageHaveTheButtonOnTheirFirstLine() {
    let all = PlaceInPage(left: 0, top: -50, width: 400, height: 900)
    #expect(all.buttonBesideWords(side: 28, in: (400, 300)) == (372, 0))
    // A panel too narrow for the button itself.
    #expect(all.buttonBesideWords(side: 28, in: (-10, 300)) == (0, 0))
    #expect(all.buttonOnCorner(side: 28, in: (-10, 300)) == (0, 0))
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyMarkedWordsHaveTheButtonBesideThem()
    async throws
{
    let rig = await Beside()
    try await rig.shows(.document)
    #expect(rig.beside.button(side: 28, in: (400, 300)) == nil)
    rig.comments.press(press(part(1).rawValue, words: ""), in: try artifactShown())
    rig.beside.heard(#"{"say":"places","places":{"pressed":[40,100,60,20]}}"#)
    // The pointer gets to it from inside the part.
    #expect(try #require(rig.beside.button(side: 28, in: (400, 300))) == (86, 86))
    rig.comments.press(press(part(1).rawValue, words: "bread"), in: try artifactShown())
    rig.beside.heard(#"{"say":"places","places":{"pressed":[40,100,60,20]}}"#)
    #expect(try #require(rig.beside.button(side: 28, in: (400, 300))) == (100, 96))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theButtonKeepsTheWordsThatAreMarked()
    async throws
{
    let rig = await Beside()
    try await rig.shows(.document)
    rig.pointer(part(1))
    #expect(rig.beside.placeOfButton?.top == 2)
    rig.comments.press(press(part(1).rawValue, words: "bread"), in: try artifactShown())
    rig.beside.heard(#"{"say":"places","places":{"pressed":[0,50,9,9]}}"#)
    // The pointer crosses the part again on its way to the button.
    rig.pointer(part(1))
    #expect(rig.beside.placeOfButton?.top == 50)
    rig.beside.write()
    #expect(rig.comments.isWriting && rig.comments.pressed?.shownMarked == RecordText("bread"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theButtonGoesWithWhatIsUnderThePointer()
    async throws
{
    let rig = await Beside()
    try await rig.shows(.document)
    rig.pointer(part(1))
    // The pointer leaves the part for the button, and then leaves that.
    rig.beside.isOnButton = true
    rig.pointer(nil)
    #expect(rig.beside.placeOfButton != nil)
    rig.beside.isOnButton = false
    #expect(rig.beside.placeOfButton == nil)
    // Under an open card the page's parts are not what the owner points at.
    rig.pointer(part(1))
    rig.beside.isOnCard = true
    rig.pointer(part(1))
    #expect(rig.beside.placeOfButton == nil)
    #expect(rig.beside.marks.contains(#""hovers":false"#))
    rig.beside.isOnCard = false
    #expect(rig.beside.placeOfButton == nil)
    // A new version of the page knows nothing of where the pointer was.
    rig.pointer(part(1))
    rig.beside.heard(#"{"say":"began"}"#)
    #expect(rig.beside.placeOfButton == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingToACommentElsewhereOpensItsCard()
    async throws
{
    let rig = await Beside()
    let name = CommentId(rawValue: "c1")
    rig.comments.show(name, on: id)
    // The artifact that was open before closes only now.
    rig.comments.closed(ArtifactId(rawValue: "a-00000000000b"))
    #expect(rig.comments.opened == name)
    rig.comments.closed(id)
    #expect(rig.comments.opened == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionFromTheChatLeavesTheOpenCardAlone()
    async throws
{
    let rig = await Beside()
    let saved = ["c1", "c2"].map { comment($0, .waiting, .done, changed: true) }
    await rig.holds(saved)
    let other = CommentId(rawValue: "c2")
    rig.comments.open(other)
    async let pressed: Void = rig.comments.undo(try rig.card("c1"))
    await rig.answer(ArtifactCommentUndoReturns(comment: saved[0], changedUpTo: 9, atPos: 2))
    try await pressed
    #expect(rig.comments.question?.card.id.rawValue == "c1")
    #expect(rig.comments.opened == other)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedCommentNeverTakesThePlaceOfAReply()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .asks)])
    let card = try #require(rig.comments.rows.first?.card)
    rig.comments.takeBack = { _ in
        Issue.record("it would go under the other comment")
        return true
    }
    rig.comments.press(press(part(1).rawValue), in: try artifactShown())
    async let sent: Void = rig.comments.send("Shorter")
    let call = await sentCall(rig.farEnd)
    rig.comments.answer(card)
    await rig.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("no_such", kind: .conflict)))
    await sent
    #expect(rig.comments.pressed == nil && rig.comments.answering == card)
    #expect(rig.comments.rows.map(\.onItsWay) == [nil, .notSaved])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyGoesUnderTheNewestAnswerOrSaysWhyNot()
    async throws
{
    let rig = await Beside()
    await rig.holds([comment("c1", .waiting, .asks)])
    let card = try #require(rig.comments.rows.first?.card)
    let loader = rig.acts.link.loader
    func nowHolds(_ states: CommentState...) async {
        var saved = comment("c1", .waiting, .asks)
        if states.count == 4 { saved = comment("c1", states[0], states[1], states[2], states[3]) }
        if states.count == 3 { saved = comment("c1", states[0], states[1], states[2]) }
        async let again: Void = loader.tryAgain(Calls.sessionComments, rig.comments.read)
        await rig.answer(
            SessionCommentsReturns(comments: [saved], rev: Rev(rawValue: "2"), atPos: 3))
        await again
    }
    rig.comments.answer(card)
    await nowHolds(.waiting, .asks, .waiting, .asks)
    async let replied = rig.comments.reply("Rye")
    let sent = await rig.answer(
        ArtifactCommentReplyReturns(comment: comment("c1", .waiting, .asks, .waiting), atPos: 2))
    #expect(await replied)
    #expect(sent["after"] == .int(4))
    // Once it is closed there is nothing to reply to, and that is said where
    // the words went back to.
    rig.comments.answer(card)
    await nowHolds(.waiting, .asks, .kept)
    async let late = rig.comments.reply("Rye")
    await rig.refuse("changed_since_shown")
    #expect(await late == false)
    #expect(!rig.comments.takeTheNext)
    #expect(rig.comments.refused?.message?.text == "made-up words")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalStaysOnItsCardWhenTheOwnerIsElsewhere()
    async throws
{
    let rig = await Beside()
    // They closed the artifact.
    let first = try await rig.refusedThere("Shorter") { rig.comments.closed(id) }
    #expect(rig.comments.pressed == nil && rig.comments.draft.isEmpty)
    #expect(rig.comments.problems[first] != nil)
    #expect(try rig.card(first.rawValue).onItsWay == .notSaved)
    // They write at another part.
    let second = try await rig.refusedThere("Longer") {
        rig.comments.press(press(part(2).rawValue), in: try artifactShown())
        rig.comments.write()
    }
    #expect(rig.comments.pressed?.part == part(2) && rig.comments.draft.isEmpty)
    #expect(rig.comments.refusedThere == nil && rig.comments.problems[second] != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func commentsStandBesideTheirOwnTab() async throws {
    let rig = await Beside()
    let gone = PartId(rawValue: "p-0000000000a3")
    await rig.holds([
        comment("c1", .waiting, tab: plan), comment("c2", .waiting, on: 2, tab: map),
        comment("c3", .waiting, tab: gone), comment("c4", .waiting, on: nil),
    ])
    try await rig.hasTabs()
    // One of a tab that is gone, and one on the whole, are beside every tab.
    #expect(rig.beside.cards.cards.map(\.id.rawValue).sorted() == ["c1", "c3", "c4"])
    #expect(rig.beside.tabToShow == nil)
    rig.beside.heard(#"{"say":"scrolled","to":"40"}"#)

    // Gone to from the chat, its tab comes first and then its part.
    rig.comments.show(CommentId(rawValue: "c2"), on: id)
    #expect(rig.beside.tabToShow == map && rig.beside.placeToShow == nil)
    rig.tabs.show(map)
    #expect(rig.beside.tabToShow == nil)
    #expect(rig.beside.placeToShow?.contains(part(2).rawValue) == true)
    #expect(rig.beside.cards.cards.map(\.id.rawValue).sorted() == ["c2", "c3", "c4"])
    #expect(rig.beside.scrolledTo == nil)
    rig.tabs.show(plan)
    #expect(rig.beside.scrolledTo == "40")
    // Its tab isn't there any more, so none is looked for.
    rig.comments.show(CommentId(rawValue: "c3"), on: id)
    #expect(rig.beside.tabToShow == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentOnItsWayStandsOnlyBesideItsTab()
    async throws
{
    let rig = await Beside()
    try await rig.hasTabs()
    guard case .shown(let first) = rig.tabs.open.state else {
        Issue.record("no tab is shown")
        return
    }
    rig.comments.press(press(part(1).rawValue), in: first)
    rig.comments.write()
    rig.comments.draft = "Shorter"
    async let sent: Void = rig.comments.sendFromThere()
    let call = await sentCall(rig.farEnd)
    #expect(rig.beside.cards.cards.count == 1)
    rig.tabs.show(map)
    #expect(rig.beside.cards.cards.isEmpty)
    await rig.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("no_such", kind: .conflict)))
    await sent
}
