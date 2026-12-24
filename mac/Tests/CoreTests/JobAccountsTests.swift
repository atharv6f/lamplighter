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

@Test func theFormShowsTheAccountsThatWorkNow() {
    let listed = list(
        [madeUpConnector("gmail"), madeUpConnector("slack", .signInNeeded)],
        offered: [madeUpOffer("gmail", added: true), madeUpOffer("notion")])
    let accounts = jobAccounts(listed, chosen: [])
    #expect(accounts.map(\.id) == ["gmail"])
    #expect(accounts.map(\.head.title.plain) == ["Made-up gmail"])
    #expect(accounts.map(\.isOn) == [false])
}

@Test func anAccountTheJobNamesStaysOnTheFormWhenItStopsWorking() {
    let listed = list([madeUpConnector("gmail"), madeUpConnector("slack", .signInNeeded)])
    let accounts = jobAccounts(listed, chosen: ["slack__search", "gone__look"])
    #expect(accounts.map(\.id) == ["gmail", "gone", "slack"])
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
        values.form.connectorTools == ["gmail__get_draft", "gmail__get_thread", "slack__search"])
    values.setAccount("gmail", tools: [])
    #expect(values.form.connectorTools == ["slack__search"])
    // The last account off is sent as none, so that a change takes it away.
    values.setAccount("slack", tools: [])
    #expect(values.form.connectorTools == [])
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
