// The accounts a job may use: which ones its form shows, what a switch puts
// on the job, and what its card says they do.

import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func list(_ connectors: [Connector], offered: [OfferedConnector]? = nil)
    -> ConnectorListReturns
{
    ConnectorListReturns(
        connectors: connectors, offered: offered, rev: Rev(rawValue: "c-1"), atPos: 3)
}

/// The "May use" lines of a job's card, as they read.
private func mayUse(_ tools: [String]) -> [String] {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "inbox-digest", checkDrafted: true,
        jobFields: ["connector_tools": .array(tools.map(Json.string))])
    return jobsCardLines(draft, zone: london).filter { $0.name == "May use" }.map { line in
        guard case .line(let said) = line.value else { return "not a line" }
        return said.pieces.map { piece in
            switch piece {
            case .words(let words): words.text
            case .record(let text): text.plain
            }
        }.joined()
    }
}

extension RecordText {
    fileprivate var plain: String {
        drawnPieces.map { piece in
            if case .shown(let characters) = piece { return characters }
            return "?"
        }.joined()
    }
}

/// Each account of the form as "server: why it can't be used".
private func problems(_ accounts: [JobAccount]) -> [String] {
    accounts.map { "\($0.id): \($0.problem?.text ?? "works")" }
}

@Test func theFormShowsTheAccountsThatWorkNow() {
    let listed = list(
        [madeUpConnector("gmail"), madeUpConnector("slack", .notApproved, approved: nil)],
        offered: [madeUpOffer("gmail", added: true), madeUpOffer("notion")])
    let accounts = jobAccounts(listed, chosen: [], zone: london)
    #expect(problems(accounts) == ["gmail: works"])
    #expect(accounts.map(\.head.title.plain) == ["Made-up gmail"])
    #expect(accounts.map(\.isOn) == [false])
}

@Test func anAccountThatStoppedWorkingStaysOnTheFormAndSaysWhy() {
    let listed = list([
        madeUpConnector("notion", .heldBack), madeUpConnector("slack", .signInNeeded),
        madeUpConnector("github", .down), madeUpConnector("gmail"),
    ])
    let accounts = jobAccounts(listed, chosen: ["notion__search"], zone: london)
    #expect(
        problems(accounts) == [
            "gmail: works", "notion: Its tools have changed", "slack: Signed out",
            "github: \(AccountWords.notAnswering.text)",
        ])
    #expect(accounts.map(\.isOn) == [false, true, false, false])
}

@Test func anAccountTheJobNamesCanBeTakenOffOnceItIsGone() {
    let listed = list([
        madeUpConnector("gmail"), madeUpConnector("slack", .notApproved, approved: nil),
    ])
    let accounts = jobAccounts(listed, chosen: ["slack__search", "gone__look"], zone: london)
    #expect(
        problems(accounts) == [
            "gmail: works", "slack: Setup isn't finished", "gone: Not connected",
        ])
    #expect(accounts.map(\.isOn) == [false, true, true])
}

@Test func aJobGetsTheToolsTheOwnerHasOn() {
    let tools = [
        madeUpTool("gmail__get_thread"), madeUpTool("gmail__star", on: false),
        madeUpTool("gmail__old", change: .gone),
    ]
    #expect(jobAccountTools(tools) == ["gmail__get_thread"])
}

@Test func aSwitchChangesOnlyItsOwnAccount() {
    var values = JobsFormValues()
    values.setAccount("slack", tools: ["slack__search"])
    values.setAccount("gmail", tools: ["gmail__get_thread", "gmail__get_draft"])
    #expect(
        values.form(draftCheck: nil).connectorTools == [
            "gmail__get_draft", "gmail__get_thread", "slack__search",
        ])
    values.setAccount("gmail", tools: [])
    #expect(values.form(draftCheck: nil).connectorTools == ["slack__search"])
    // The last account off is sent as none, so that a change takes it away.
    values.setAccount("slack", tools: [])
    #expect(values.form(draftCheck: nil).connectorTools == [])
}

@Test func aCardSaysWhatEachAccountDoesOnALineOfItsOwn() {
    let said = mayUse([
        "notion__fetch", "notion__search", "gmail__create_draft", "gmail__star",
    ])
    #expect(said == ["Gmail: Write drafts, Star messages", "Notion: Read your pages"])
}

@Test func aCardNamesAToolItHasNoWordsFor() {
    // One read of six is not all of "Read your email", so it goes by its name.
    #expect(mayUse(["gmail__get_thread"]) == ["Gmail: gmail__get_thread"])
    #expect(mayUse(["mine__look", "mine__add"]) == ["mine__look and mine__add"])
    #expect(mayUse([]) == [])
}
