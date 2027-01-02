// What an answer about Lamplighter's own pages opens: the rows and buttons the
// service sent with its steps, those the app adds for a look at the jobs or the
// memory, and which of a chat's rows the answer over a page's box holds.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func link(
    _ page: String, _ title: String, id: String? = nil, note: String? = nil, act: String? = nil
) -> PageLink {
    PageLink(
        page: OwnPage(rawValue: page), id: id, title: said(title), note: note.map(said),
        act: act.map(PageAct.init(rawValue:)))
}

private func said(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: [], cut: false)
}

private func looked(
    _ id: String, _ pages: [PageLink] = [], label: String = "looked_at_lamplighter",
    state: String = "done"
) throws -> StepItem {
    let made = stepJSON(id, step: 1, label: label, state: state)
    let pagesField = #", "pages": \#(encodedJSON(pages))}"#
    let item: Item = try chatRecord(String(made.dropLast()) + pagesField)
    guard case .step(let step) = item else { throw NoStep() }
    return step
}

private struct NoStep: Error {}

private let run = RunId(rawValue: "r1")

@Test(
    arguments: [
        ("sent_and_changed", nil, Route.sentAndChanged),
        ("connections", nil, .connections), ("connections", "gmail", .connector(server: "gmail")),
        ("deleted", nil, .settings(.deleted)), ("models", nil, .settings(.models)),
        ("usage", nil, .settings(.usageLimits)), ("chat", "s2", .chat(SessionId(rawValue: "s2"))),
        ("job", "tea-notes", .job(JobId(rawValue: "tea-notes"))),
        ("folder", "house", .folder(FolderId(rawValue: "house"))),
        // Needs you is in the side menu, beside every page.
        ("needs_you", nil, nil), ("job", nil, nil), ("made_up_page", "x", nil),
    ] as [(String, String?, Route?)])
func aPageOfItsOwnOpensInTheApp(_ page: String, _ id: String?, _ opens: Route?) {
    #expect(ownPageRoute(OwnPage(rawValue: page), id: id) == opens)
}

@Test func whatHasMoreToSayIsARowAndAPageAloneIsAButton() throws {
    let step = try looked(
        "t1",
        [
            link("job", "Tea notes", id: "tea-notes", note: "Which day?"),
            link("sent_and_changed", "Sent and changed"),
        ])
    let pages = try #require(ownPagesRow(run, steps: [step], isLast: true))
    #expect(pages.rows.map(\.title) == [.sent(said("Tea notes"))])
    #expect(pages.rows.map(\.press) == [.open(.job(JobId(rawValue: "tea-notes")))])
    #expect(pages.buttons.map(\.press) == [.open(.sentAndChanged)])
}

@Test func aThingLookedAtTwiceIsShownAsTheNewestLookSaysIt() throws {
    let steps = [
        try looked("t1", [link("connections", "Gmail", id: "gmail", note: "Not signed in")]),
        try looked("t2", [link("connections", "Gmail", id: "gmail", note: "Connected")]),
    ]
    #expect(ownPagesRow(run, steps: steps, isLast: true)?.rows.map(\.note) == [said("Connected")])
}

@Test func aButtonThatSaysSomethingStandsOnlyUnderTheLastAnswer() throws {
    let step = try looked(
        "t1", [link("job", "Always leave out recruiters", id: "post", act: "say")],
        label: "offered_from_now_on")
    let last = try #require(ownPagesRow(run, steps: [step], isLast: true))
    #expect(last.buttons.map(\.press) == [.say("Always leave out recruiters")])
    #expect(ownPagesRow(run, steps: [step], isLast: false) == nil)
    let cut = MarkedText(text: "Always leave", source: .harness, unseen: [], cut: true)
    let half = PageLink(page: .job, id: "post", title: cut, act: .say)
    #expect(OwnPageLink(half).press == nil)
}

@Test func onlyTheFirstRowsAndButtonsAreShown() throws {
    let rows = (1...9).map { link("chat", "Chat \($0)", id: "s\($0)", note: "Waits") }
    let buttons = ["general", "models", "privacy", "usage"].map { link($0, $0) }
    let pages = try #require(
        ownPagesRow(run, steps: [try looked("t1", rows + buttons)], isLast: true))
    #expect(pages.rows.count == 5 && pages.buttons.count == 3)
}

@Test func aPageThisAppHasNoneForTakesNoButtonsPlace() throws {
    let unknown = ["a", "b", "c"].map { link($0, $0) }
    let step = try looked("t1", [link("usage", "Usage")] + unknown)
    let pages = ownPagesRow(run, steps: [step], isLast: true)
    #expect(pages?.buttons.map(\.press) == [.open(.settings(.usageLimits))])
    #expect(ownPagesRow(run, steps: [try looked("t2", unknown)], isLast: true) == nil)
}

@Test func aLookThatDidNotHappenOpensNothing() throws {
    let step = try looked("t1", [link("usage", "Usage")], state: "failed")
    #expect(ownPagesRow(run, steps: [step], isLast: true) == nil)
    #expect(ownPagesRow(run, steps: [try looked("t2", label: "read_file")], isLast: true) == nil)
}

@Test(arguments: [("looked_at_jobs", Route.jobs), ("recalled_facts", .memory)])
func aLookAtTheJobsOrTheMemoryOpensTheirPage(label: String, opens: Route) throws {
    let pages = ownPagesRow(run, steps: [try looked("t1", label: label)], isLast: true)
    #expect(pages?.buttons.map(\.press) == [.open(opens)])
}

@Test func aButtonThatDeletesAChatOnlyAsks() throws {
    let step = try looked(
        "t1", [link("chat", "Old plans", id: "s2", act: "delete")], label: "changed_lamplighter")
    let button = try #require(ownPagesRow(run, steps: [step], isLast: true)?.buttons.first)
    #expect(button.press == .askToDelete(SessionId(rawValue: "s2")))
}

@Test func anActThisAppDoesNotKnowIsNotShownAsOneThatOpens() {
    #expect(OwnPageLink(link("chat", "Old plans", id: "s2", act: "made_up_act")).press == nil)
}

@MainActor @Test func theButtonsStandUnderTheReplyAndOverTheRunsLine() throws {
    let step = try looked("t1", [link("usage", "Usage")])
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "How much did I spend?"), encodedJSON(Item.step(step)),
            replyJSON("y1"),
        ],
        runs: [runJSON(fields: endedDone)])
    #expect(
        shownRows(store).map(\.id)
            == ["message:m1", "work:t1", "reply:y1", "pages:r1", "run:r1"])
}

@MainActor @Test func theAnswerOverABoxIsToTheNewestMessage() throws {
    let store = try chatStore(
        session: sessionJSON(run: "r2"),
        items: [
            messageJSON("m1", "First made-up ask"), replyJSON("y1"),
            messageJSON("m2", "Second made-up ask", run: "r2"), replyJSON("y2", run: "r2"),
        ],
        runs: [runJSON(fields: endedDone), runJSON("r2", fields: endedDone)])
    let state = try #require(shownChat(store))
    #expect(state.newestExchange.map(\.id) == ["message:m2", "reply:y2", "run:r2"])
}

@MainActor @Test(arguments: [("changed_lamplighter", true), ("edited_file", false)])
func aChangeToItsOwnPagesHasItsLineAlsoWithNoUndoLeft(label: String, lists: Bool) throws {
    let ended = #"""
        "state": "ended", "reason": "done", "differs": false, "changes": 1, "can_undo": false,
        "verdict": null
        """#
    let store = try chatStore(
        session: sessionJSON(),
        items: [
            messageJSON("m1", "Bring the old plans back"),
            stepJSON("t1", step: 1, label: label, actionClass: "reversible_write"),
            replyJSON("y1"),
        ],
        runs: [runJSON(fields: ended)])
    #expect(try #require(runLineOf(shownRows(store))).listsUndo == lists)
}
