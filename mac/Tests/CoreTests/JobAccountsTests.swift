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
private func mayUse(_ tools: [String], accounts: [Connector] = []) -> [String] {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "inbox-digest", checkDrafted: true,
        jobFields: ["connector_tools": .array(tools.map(Json.string))])
    return jobsCardLines(draft, accounts: accounts, zone: london).filter { $0.name == "May use" }
        .map { line in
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
        offered: [madeUpOffer("gmail"), madeUpOffer("notion")])
    let accounts = jobAccounts(listed, chosen: [], staysHere: false, zone: london)
    #expect(problems(accounts) == ["gmail: works"])
    #expect(accounts.map(\.title.plain) == ["Made-up gmail"])
    #expect(accounts.map(\.isOn) == [false])
}

@Test func anAccountThatStoppedWorkingStaysOnTheFormAndSaysWhy() {
    let listed = list([
        madeUpConnector("notion", .heldBack), madeUpConnector("slack", .signInNeeded),
        madeUpConnector("github", .down), madeUpConnector("gmail"),
    ])
    let accounts = jobAccounts(listed, chosen: ["notion__search"], staysHere: false, zone: london)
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
    let accounts = jobAccounts(
        listed, chosen: ["slack__search", "gone__look"], staysHere: false, zone: london)
    #expect(
        problems(accounts) == [
            "gmail: works", "slack: Setup isn't finished", "gone: Not connected",
        ])
    #expect(accounts.map(\.isOn) == [false, true, true])
}

private let twoOfOneApp = [
    madeUpConnector("gmail"),
    madeUpConnector("gmail2", of: "gmail", name: "Work", use: .private, main: false),
]

@Test func twoAccountsOfOneAppEachGoByTheirName() {
    let accounts = jobAccounts(
        list(twoOfOneApp), chosen: ["gmail2__star"], staysHere: true, zone: london)
    #expect(accounts.map(\.title.plain) == ["Made-up gmail: Personal", "Made-up gmail: Work"])
    #expect(problems(accounts) == ["gmail: works", "gmail2: works"])
    #expect(accounts.map(\.isOn) == [false, true])
}

@Test func anAccountForModelsOnThisMacWorksOnlyInAJobThatStaysHere() {
    let accounts = jobAccounts(list(twoOfOneApp), chosen: [], staysHere: false, zone: london)
    #expect(problems(accounts) == ["gmail: works", "gmail2: Only with a model on this Mac"])
}

@Test func aJobGetsTheToolsTheOwnerDidNotSayNeverTo() {
    let tools = [
        madeUpTool("gmail__get_thread"), madeUpTool("gmail__star", answer: .never),
        madeUpTool("gmail__old", change: .gone),
    ]
    #expect(jobAccountTools(tools) == ["gmail__get_thread"])
}

@Test func aSwitchChangesOnlyItsOwnAccount() {
    var values = JobsFormValues()
    values.setAccount("slack", tools: ["slack__search"])
    values.setAccount("gmail", tools: ["gmail__get_thread", "gmail__get_draft"])
    #expect(
        values.form(draftCheck: nil, sendOut: false).connectorTools == [
            "gmail__get_draft", "gmail__get_thread", "slack__search",
        ])
    values.setAccount("gmail", tools: [])
    #expect(values.form(draftCheck: nil, sendOut: false).connectorTools == ["slack__search"])
    // The last account off is sent as none, so that a change takes it away.
    values.setAccount("slack", tools: [])
    #expect(values.form(draftCheck: nil, sendOut: false).connectorTools == [])
}

@Test func aCardSaysWhatEachAccountDoesOnALineOfItsOwn() {
    let said = mayUse([
        "notion__fetch", "notion__search", "gmail__create_draft", "gmail__star",
        "gmail__draft_with_sheet",
    ])
    #expect(
        said == [
            "Gmail: Write drafts, Attach sheets to drafts, Star messages",
            "Notion: Read your pages",
        ])
}

@Test func aCardSaysWhichOfTwoAccountsTheJobMayUse() {
    let tools = ["gmail2__star", "gmail__star"]
    #expect(
        mayUse(tools, accounts: twoOfOneApp) == [
            "Gmail (Personal): Star messages", "Gmail (Work): Star messages",
        ])
    // Until the accounts are read, the second goes by its id, never as the first.
    #expect(mayUse(tools) == ["Gmail: Star messages", "Gmail (gmail2): Star messages"])
}

// Emailing a file is for a press of the owner's, so no job has that tool.
@Test func aCardSaysThatAJobMaySendEmail() {
    #expect(mayUse(["gmail__send_email"]) == ["Gmail: Send email"])
}

@Test func aCardNamesAToolItHasNoWordsFor() {
    // One read of six is not all of "Read your email", so it goes by its name.
    #expect(mayUse(["gmail__get_thread"]) == ["Gmail: gmail__get_thread"])
    #expect(mayUse(["mine__look", "mine__add"]) == ["mine__look and mine__add"])
    #expect(mayUse([]) == [])
}
