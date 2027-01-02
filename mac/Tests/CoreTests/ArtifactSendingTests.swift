// Sending an artifact out while it is open: the places it can go, what is asked
// of the owner before the press leaves the app, and the line of the copy.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")
private let itsSession = SessionId(rawValue: "k-session")
private let zone = DrawingZone(ownerZone: "America/Los_Angeles", orThisMacs: "UTC")
private let now = Date(timeIntervalSince1970: 1_796_854_504)

private let plan = PartId(rawValue: "p-0000000000a1")
private let costs = PartId(rawValue: "p-0000000000a2")

private func copy(
    _ name: String = "k-1", _ state: SendState = .sent, place: SendPlace = .googleDrive,
    link: String? = nil, to: String? = nil, tab: PartId? = nil
) -> ArtifactSend {
    ArtifactSend(
        id: SendId(rawValue: name), version: 1, place: place, at: Time(now), session: itsSession,
        state: state, to: to.map { MarkedText(text: $0, source: .you, unseen: [], cut: false) },
        link: link, canUndo: false, tab: tab)
}

/// The sending of an artifact on a link, with a service the test plays.
@MainActor private final class Desk {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts", "connections"])
    private(set) var farEnd: PipeFarEnd
    private(set) var sending: ArtifactSending!
    let tabs: ArtifactTabs

    /// `accounts` are those connected. Nil leaves them unknown.
    init(
        _ copies: [ArtifactSend] = [], accounts: [Connector]? = nil, apps: OpenedList? = nil
    ) async {
        farEnd = await rig.link.connect()
        tabs = ArtifactTabs(id, loader: rig.link.loader, acts: nil)
        sending = ArtifactSending(
            of: tabs, loader: rig.link.loader, acts: rig.runner, apps: apps)
        async let read: Void = rig.link.loader.open(Calls.artifactSends, sending.read)
        _ = await answer("artifact.sends") { resultLine($0, listed(copies)) }
        await read
        if let accounts { await connected(accounts, first: true) }
    }

    /// The artifact has a document and a sheet as tabs, and shows the first.
    func hasTabs() async {
        async let read: Void = rig.link.loader.open(Calls.artifactGet, tabs.open.read)
        _ = await answer("artifact.get") {
            resultLine(
                $0,
                ArtifactGetReturns(
                    artifact: Artifact(
                        id: id, type: .document, title: "Trip", keptHere: false, outside: false,
                        version: 1),
                    version: 1, look: sheetLook,
                    tabs: [
                        ArtifactTab(id: plan, name: "Plan", type: .document),
                        ArtifactTab(id: costs, name: "Costs", type: .sheet),
                    ],
                    tab: plan, parts: "[]", rev: Rev(rawValue: "1"), atPos: 1))
        }
        await read
        await tabs.open.follow()
    }

    /// The link drops before the press is answered, and comes back.
    func dropped() async {
        _ = await sentCall(farEnd)
        rig.sendSwitch.mayBeSent = false
        await farEnd.close()
    }

    func back() async {
        farEnd = await rig.link.connect()
        // The app says that acts may go again, which is what a press waits for.
        rig.sendSwitch.mayBeSent = true
    }

    nonisolated func listed(_ copies: [ArtifactSend]) -> ArtifactSendsReturns {
        ArtifactSendsReturns(sends: copies, atPos: 1)
    }

    /// The accounts are these now.
    func connected(_ accounts: [Connector], first: Bool = false) async {
        let list = ConnectorListReturns(
            connectors: accounts, offered: nil, rev: Rev(rawValue: "c-1"), atPos: 3)
        let loader = rig.link.loader
        async let read: Void =
            first
            ? loader.open(Calls.connectorList, ConnectorListParams())
            : loader.tryAgain(Calls.connectorList, ConnectorListParams())
        _ = await answer("connector.list") { resultLine($0, list) }
        await read
    }

    /// Answers the next call, which must be of this method, and gives its params.
    func answer(_ method: String, _ line: (Int) -> [UInt8]) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        await farEnd.write(line(callNumber(call)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    /// Takes the press, and then says that these copies are there.
    func take(_ copies: [ArtifactSend]) async -> [String: Json] {
        let params = await answer("artifact.send") {
            resultLine(
                $0, ArtifactSendReturns(send: copies[0].id, session: itsSession, atPos: 2))
        }
        _ = await answer("artifact.sends") { resultLine($0, listed(copies)) }
        return params
    }
}

private func line(_ copy: ArtifactSend, of type: ArtifactType = .document) -> String {
    SendOutWords.line(copy, of: type, now: now, in: zone).map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { if case .shown(let shown) = $0 { shown } else { "?" } }.joined()
        case .chat: "?"
        }
    }.joined()
}

@Test func eachTypeGoesWhereItCan() {
    let titles = { (type: ArtifactType) in SendOffer.offers(for: type).map(\.title.text) }
    #expect(titles(.document) == ["Google Docs", "Notion", "Email"])
    #expect(titles(.sheet) == ["Google Sheets", "Email"])
    #expect(titles(.slides) == ["Google Slides", "Email"])
    #expect(titles(.page).isEmpty)
    #expect(titles(.whiteboard).isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressHandsTheCopyOverAndItsQuestionStandsThere()
    async throws
{
    let desk = await Desk(accounts: [madeUpConnector("drive")])
    async let pressed: Void = desk.sending.start(.googleDrive, version: 3)
    let params = await desk.take([copy("k-1", .starting)])
    await pressed
    #expect(params["artifact"] == .string(id.rawValue))
    #expect(params["version"] == .int(3))
    #expect(params["place"] == .string("google_drive"))
    #expect(params["people"] == nil)
    #expect(desk.sending.step(asked: [:]) == .copy(copy("k-1", .starting)))
    let question = MadeUp.question("q-1", session: itsSession.rawValue)
    #expect(desk.sending.step(asked: [question.id: question]) == .asking(question))
    let another = MadeUp.question("q-2", session: "another")
    #expect(desk.sending.step(asked: [another.id: another]) == .copy(copy("k-1", .starting)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAppWithNoAccountIsConnectedFirst() async {
    let app = AppNeeded(service: "notion", title: "Notion")
    let waiting = madeUpConnector("notion", .notApproved, approved: nil)
    let desk = await Desk(accounts: [madeUpConnector("drive"), waiting])
    await desk.sending.start(.notion, version: 1)
    #expect(desk.sending.step(asked: [:]) == .needsApp(app))
    #expect(desk.sending.accountsReady.isEmpty)
    await desk.connected([madeUpConnector("notion")])
    #expect(desk.sending.accountsReady.count == 1)
    // The owner pressed for it before, so it goes on by itself.
    async let came: Void = desk.sending.accountCame(version: 1)
    let params = await desk.take([copy("k-1", .starting, place: .notion)])
    await came
    #expect(params["place"] == .string("notion"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountThatCanNotTakeTheCopyIsLookedAtFirst()
    async
{
    // Its sign-in is older than the tool that sends a file.
    let desk = await Desk(accounts: [madeUpConnector("drive")])
    async let pressed: Void = desk.sending.start(.googleDrive, version: 1)
    _ = await desk.answer("artifact.send") {
        refusalLine($0, madeUpRefusal("no_account", kind: .needsUser))
    }
    await pressed
    #expect(
        desk.sending.step(asked: [:])
            == .needsApp(AppNeeded(service: "drive", title: "Google Drive")))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEmailAsksWhoToBeforeItIsMade() async {
    let desk = await Desk(accounts: [madeUpConnector("gmail")])
    let sending = desk.sending!
    await sending.start(.gmail, version: 1)
    #expect(sending.step(asked: [:]) == .whoTo)
    #expect(!sending.hasPeople)
    sending.typedPeople = "mira@fenwick.example, not an address"
    #expect(sending.notAnAddress == "not")
    await sending.goOn(toPeopleFor: 1)
    #expect(sending.step(asked: [:]) == .whoTo)
    sending.typedPeople = "mira@fenwick.example; jo@larkspur.example "
    #expect(sending.hasPeople)
    async let gone: Void = sending.goOn(toPeopleFor: 1)
    let params = await desk.take([copy("k-1", .starting, place: .gmail)])
    await gone
    #expect(
        params["people"]
            == .array([.string("mira@fenwick.example"), .string("jo@larkspur.example")]))
    // The next email asks anew.
    await sending.start(.gmail, version: 1)
    #expect(sending.step(asked: [:]) == .whoTo)
    #expect(sending.typedPeople.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressThatWasTurnedDownStaysUntilTheOwnerLeaves()
    async
{
    let desk = await Desk(accounts: [madeUpConnector("drive")])
    async let pressed: Void = desk.sending.start(.googleDrive, version: 1)
    _ = await desk.answer("artifact.send") {
        refusalLine($0, madeUpRefusal("all_kept_here", kind: .needsUser))
    }
    await pressed
    #expect(desk.sending.step(asked: [:]) == .pressed)
    desk.sending.leave()
    #expect(desk.sending.step(asked: [:]) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyACopyThatSaysSomethingHasALineWhenItIsOpened()
    async
{
    let there = copy(link: "https://drive.google.com/open?id=f-1")
    for (made, shows) in [
        (there, true), (copy("k-1", .asking), true), (copy("k-1", .unknown), true),
        (copy("k-1", .sent, place: .gmail), false), (copy("k-1", .notSent), false),
        (copy("k-1", .takenBack), false),
    ] {
        let desk = await Desk([made])
        #expect(desk.sending.step(asked: [:]) == (shows ? .copy(made) : nil))
    }
    let desk = await Desk([there])
    desk.sending.close(there)
    #expect(desk.sending.step(asked: [:]) == nil)
}

@Test func theLineOfACopySaysWhereItIs() {
    let time = clockTime(now, in: zone).text
    #expect(line(copy()) == "In Google Docs since \(time)")
    #expect(line(copy(), of: .sheet) == "In Google Sheets since \(time)")
    #expect(
        line(copy("k-1", .sent, place: .gmail, to: "mira@fenwick.example"))
            == "Emailed mira@fenwick.example, \(time)")
    #expect(line(copy("k-1", .sending)) == "Sending it to Google Docs…")
    #expect(line(copy("k-1", .notSent)) == "Nothing was sent.")
    #expect(
        line(copy("k-1", .takenBack, place: .notion)) == "The copy is in the trash of your Notion.")
    #expect(
        line(copy("k-1", .unknown, place: .gmail))
            == "It may not have gone out. Look in Sent in Gmail.")
}

private func opened(
    _ name: String, version: Int = 1, settled: Bool = false, tab: PartId? = nil
) -> ArtifactSend {
    ArtifactSend(
        id: SendId(rawValue: name), version: version, place: .word, at: Time(now), state: .sent,
        canUndo: false,
        file: SentFile(
            name: "Harvest plan.docx",
            blob: BlobRef(id: "made-up", bytes: 6), settled: settled),
        tab: tab)
}

@Test func onlyTheAppsOnThisMacAreOffered() {
    #expect(SendOffer.opening([]).isEmpty)
    #expect(SendOffer.opening([.pages]).map(\.title.text) == ["Pages"])
    #expect(SendOffer.opening(DocumentApp.allCases).map(\.place) == [.word, .pages])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCopyForWordIsKeptOnThisMacAndOpened() async {
    let apps = OpenedList()
    let desk = await Desk(apps: apps)
    let copy = opened("k-1")
    async let pressed: Void = desk.sending.start(.word, version: 1)
    let params = await desk.take([copy])
    #expect(params["place"] == .string("word"))
    // The file comes in pieces.
    for (offset, piece, next) in [(0, "made", 4), (4, " up", nil)] as [(Int, String, Int?)] {
        let asked = await desk.answer("artifact.sent_file") {
            resultLine(
                $0,
                ArtifactSentFileReturns(
                    base64: Data(piece.utf8).base64EncodedString(), nextOffset: next, atPos: 3))
        }
        #expect(asked["offset"] == .int(offset))
    }
    await pressed
    let file = OpenedCopy(id: "k-1", name: "Harvest plan.docx")
    #expect(await apps.copies == [file: Data("made up".utf8)])
    #expect(await apps.opened == [file])
    #expect(!desk.sending.couldNotOpen)
    #expect(line(copy) == "Opened in Word, \(clockTime(now, in: zone).text)")
    // The same version again is the same file again, and no second copy.
    await desk.sending.start(.word, version: 1)
    #expect(await apps.opened == [file, file])
    #expect(desk.sending.step(asked: [:]) == .copy(copy))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCopyThatDidNotOpenSaysSo() async {
    let apps = OpenedList()
    let desk = await Desk(apps: apps)
    async let pressed: Void = desk.sending.start(.word, version: 1)
    _ = await desk.take([opened("k-1")])
    // A piece that brings nothing is not asked for again.
    _ = await desk.answer("artifact.sent_file") {
        resultLine($0, ArtifactSentFileReturns(base64: "", nextOffset: 0, atPos: 3))
    }
    await pressed
    #expect(desk.sending.couldNotOpen)
    #expect(await apps.copies.isEmpty)
}

// A settled copy may still hold what the owner left out of the document.
@MainActor @Test(.timeLimit(.minutes(1)), arguments: [(2, false), (1, true)])
func anotherVersionOrASettledCopyIsMadeAnew(version: Int, settled: Bool) async {
    let apps = OpenedList()
    let old = opened("k-1", settled: settled)
    _ = await apps.put(Data(), as: OpenedCopy(id: "k-1", name: "Harvest plan.docx"))
    let desk = await Desk([old], apps: apps)
    async let pressed: Void = desk.sending.start(.word, version: version)
    let params = await desk.take([opened("k-2", version: version), old])
    _ = await desk.answer("artifact.sent_file") {
        resultLine($0, ArtifactSentFileReturns(base64: "", atPos: 3))
    }
    await pressed
    #expect(params["version"] == .int(version))
    #expect(await apps.opened.map(\.id) == ["k-2"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOwnerCanGoBackToAnOlderCopy() async {
    let older = opened("k-1"), newer = copy("k-2", link: "https://drive.google.com/open?id=f-1")
    let desk = await Desk([newer, older])
    #expect(desk.sending.shownCopy == newer)
    desk.sending.close(older)
    desk.sending.goBack(to: older)
    #expect(desk.sending.step(asked: [:]) == .copy(older))
}

// It has no session, so no question of another one is ever taken for its own.
@MainActor @Test(.timeLimit(.minutes(1))) func aCopyOnThisMacAsksNothing() async {
    let desk = await Desk([opened("k-1")])
    let question = MadeUp.question("q-1", session: itsSession.rawValue)
    #expect(desk.sending.step(asked: [question.id: question]) == .copy(opened("k-1")))
}

// A copy from before there were tabs is of what the first one holds now.
@MainActor @Test(.timeLimit(.minutes(1))) func aCopyStandsOnlyOverTheTabItWasMadeOf() async {
    let ofCosts = copy("k-3", .asking, tab: costs), ofPlan = copy("k-2", .asking, tab: plan)
    let older = copy("k-1", .asking)
    let desk = await Desk([ofCosts, ofPlan, older])
    await desk.hasTabs()
    #expect(desk.sending.copies == [ofPlan, older])
    #expect(desk.sending.step(asked: [:]) == .copy(ofPlan))
    desk.tabs.show(costs)
    #expect(desk.sending.copies == [ofCosts])
    #expect(desk.sending.step(asked: [:]) == .copy(ofCosts))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTabThatIsShownIsWhatGoes() async {
    let desk = await Desk(accounts: [madeUpConnector("drive"), madeUpConnector("gmail")])
    await desk.hasTabs()
    await desk.sending.start(.gmail, version: 1)
    #expect(desk.sending.step(asked: [:]) == .whoTo)
    // What is asked about one tab doesn't stand over another.
    desk.tabs.show(costs)
    #expect(desk.sending.step(asked: [:]) == nil)
    async let pressed: Void = desk.sending.start(.googleDrive, version: 1)
    let params = await desk.take([copy("k-1", .starting, tab: costs)])
    await pressed
    #expect(params["tab"] == .string(costs.rawValue))
    #expect(params["place"] == .string("google_drive"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressOnItsWayFromAnotherTabStopsNothing() async {
    let apps = OpenedList()
    let desk = await Desk(accounts: [madeUpConnector("drive")], apps: apps)
    await desk.hasTabs()
    async let first: Void = desk.sending.start(.word, version: 1)
    let unanswered = await sentCall(desk.farEnd)
    desk.tabs.show(costs)
    async let second: Void = desk.sending.start(.googleDrive, version: 1)
    let params = await desk.take([copy("k-2", .starting, tab: costs)])
    await second
    #expect(params["tab"] == .string(costs.rawValue))
    await desk.farEnd.write(
        refusalLine(callNumber(unanswered), madeUpRefusal("no_such", kind: .conflict)))
    await first
    #expect(desk.sending.step(asked: [:]) == .copy(copy("k-2", .starting, tab: costs)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCopyForWordOpensThoughAnotherTabIsShownByThen()
    async
{
    let apps = OpenedList()
    let desk = await Desk(apps: apps)
    await desk.hasTabs()
    async let pressed: Void = desk.sending.start(.word, version: 1)
    let call = await sentCall(desk.farEnd)
    desk.tabs.show(costs)
    await desk.farEnd.write(
        resultLine(
            callNumber(call),
            ArtifactSendReturns(send: SendId(rawValue: "k-1"), session: nil, atPos: 2)))
    _ = await desk.answer("artifact.sends") {
        resultLine($0, desk.listed([opened("k-1", tab: plan)]))
    }
    _ = await desk.answer("artifact.sent_file") {
        resultLine($0, ArtifactSentFileReturns(base64: "", atPos: 3))
    }
    await pressed
    #expect(await apps.opened.map(\.id) == ["k-1"])
    #expect(desk.sending.step(asked: [:]) == nil)
}

@Test func whatIsMadeFromATabNamesIt() {
    #expect(SendOutWords.make(.slides, from: nil) == "Make slides from this.")
    #expect(
        SendOutWords.make(.whiteboard, from: "Plan")
            == "Make a whiteboard from the tab “Plan” in this.")
}

// What a button on a page proposes.

private let email = #"{"to":["lee@halyard.example"],"subject":"Picnic","text":"At noon."}"#

@MainActor @Suite struct PageProposalTests {
    /// Has the page propose the email, and takes the press with this copy there.
    private func proposed(_ desk: Desk) async -> (Task<PageAnswer, Never>, [String: Json]) {
        let asked = Task { await desk.sending.propose(.gmail, email, in: nil, version: 4) }
        let params = await desk.take([copy("k-1", .asking, place: .gmail)])
        return (asked, params)
    }

    /// The copy is this far now.
    private func became(_ state: SendState, _ desk: Desk) async {
        async let read: Void = desk.sending.readAgain()
        _ = await desk.answer("artifact.sends") {
            resultLine($0, desk.listed([copy("k-1", state, place: .gmail)]))
        }
        await read
        desk.sending.tellThePage()
    }

    @Test(
        .timeLimit(.minutes(1)),
        arguments: [(SendState.sent, "true"), (.notSent, "false"), (.unknown, "false")])
    func thePageHearsOnlyWhetherItWasDone(_ end: SendState, _ said: String) async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let (asked, params) = await proposed(desk)
        #expect(params["what"] == .string(email) && params["version"] == .int(4))
        // It names nobody else and no account beside what is on the card.
        #expect(params["people"] == nil && params["account"] == nil)
        await became(.sending, desk)
        let question = MadeUp.question("q-1", session: itsSession.rawValue)
        #expect(desk.sending.step(asked: [question.id: question]) == .asking(question))
        await became(end, desk)
        #expect(await asked.value == .done(said))
    }

    @Test(.timeLimit(.minutes(1))) func aSecondOneIsRefusedWhileTheFirstWaits() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let (asked, _) = await proposed(desk)
        #expect(
            await desk.sending.propose(.gmail, email, in: nil, version: 4)
                == .refused(MadePageWords.actsOneAtATime.text))
        await became(.notSent, desk)
        #expect(await asked.value == .done("false"))
    }

    @Test(.timeLimit(.minutes(1))) func aFormThatIsWrongIsThePagesToMend() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let asked = Task { await desk.sending.propose(.gmail, "{}", in: nil, version: 4) }
        _ = await desk.answer("artifact.send") {
            refusalLine($0, madeUpRefusal("bad_change", kind: .invalidInput))
        }
        #expect(await asked.value == .refused("made-up words"))
        #expect(desk.sending.step(asked: [:]) == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aPressThatEndsByItselfIsGoneOnFrom() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let asked = Task { await desk.sending.propose(.gmail, email, in: nil, version: 4) }
        await desk.dropped()
        while desk.sending.press?.state != .notConfirmed, !Task.isCancelled { await Task.yield() }
        // It goes once more by itself, and nobody waits for that.
        await desk.back()
        let call = await sentCall(desk.farEnd, "artifact.send")
        #expect(call["method"] == .string("artifact.send"))
        await desk.farEnd.write(
            resultLine(
                callNumber(call),
                ArtifactSendReturns(
                    send: SendId(rawValue: "k-1"), session: itsSession, atPos: 2)))
        while desk.sending.press?.state != .done, !Task.isCancelled { await Task.yield() }
        async let heard: Void = desk.sending.pressChanged()
        async let twice: Void = desk.sending.pressChanged()
        _ = await desk.answer("artifact.sends") {
            resultLine($0, desk.listed([copy("k-1", .sent, place: .gmail)]))
        }
        _ = await (heard, twice)
        #expect(await asked.value == .done("true"))
        #expect(desk.sending.place == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aPressNobodyKnowsTheEndOfIsNotToldAsNo() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let asked = Task { await desk.sending.propose(.gmail, email, in: nil, version: 4) }
        await desk.dropped()
        while desk.sending.press?.state != .notConfirmed, !Task.isCancelled { await Task.yield() }
        #expect(desk.sending.isAskingForThePage)
        desk.sending.leave()
        #expect(await asked.value == .refused(ActWords.notConfirmed.text + "."))
        #expect(!desk.sending.isAskingForThePage)
    }

    @Test(.timeLimit(.minutes(1))) func anAppThatIsMissingIsConnectedFirstOrLeft() async {
        let desk = await Desk(accounts: [madeUpConnector("notion")])
        let asked = Task { await desk.sending.propose(.gmail, email, in: nil, version: 4) }
        while desk.sending.place == nil, !Task.isCancelled { await Task.yield() }
        // The email says who it goes to, so nobody is asked for that.
        #expect(
            desk.sending.step(asked: [:])
                == .needsApp(AppNeeded(service: "gmail", title: "Gmail")))
        desk.sending.leave()
        #expect(await asked.value == .done("false"))
    }

    @Test(.timeLimit(.minutes(1))) func aClosedPageIsWaitedForNoMore() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        let (asked, _) = await proposed(desk)
        desk.sending.pageClosed()
        #expect(await asked.value == .done("false"))
    }

    @Test(.timeLimit(.minutes(1))) func aPageInATabNamesItsTabAndHearsFromAnother() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        await desk.hasTabs()
        let asked = Task {
            await desk.sending.propose(.gmail, email, in: plan, version: 1)
        }
        let params = await desk.take([copy("k-1", .asking, place: .gmail, tab: plan)])
        #expect(params["tab"] == .string(plan.rawValue))
        while !desk.sending.isAskingForThePage, !Task.isCancelled { await Task.yield() }
        desk.tabs.show(costs)
        #expect(!desk.sending.isAskingForThePage)
        async let read: Void = desk.sending.readAgain()
        _ = await desk.answer("artifact.sends") {
            resultLine($0, desk.listed([copy("k-1", .sent, place: .gmail, tab: plan)]))
        }
        await read
        desk.sending.tellThePage()
        #expect(await asked.value == .done("true"))
    }

    // The page's script may ask a moment after the press, when the owner has gone on.
    @Test(.timeLimit(.minutes(1))) func aPageThatIsNotShownAsksNothing() async {
        let desk = await Desk(accounts: [madeUpConnector("gmail")])
        await desk.hasTabs()
        desk.tabs.show(costs)
        #expect(
            await desk.sending.propose(.gmail, email, in: plan, version: 1) == .done("false"))
        #expect(desk.sending.press == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aPageLeftInAnotherTabStopsNoOther() async {
        let desk = await Desk(accounts: [madeUpConnector("notion")])
        await desk.hasTabs()
        let first = Task { await desk.sending.propose(.gmail, email, in: plan, version: 1) }
        while desk.sending.place == nil, !Task.isCancelled { await Task.yield() }
        desk.tabs.show(costs)
        #expect(!desk.sending.isAskingForThePage)
        let second = Task {
            await desk.sending.propose(.notion, "{}", in: costs, version: 1)
        }
        #expect(await first.value == .done("false"))
        _ = await desk.answer("artifact.send") {
            refusalLine($0, madeUpRefusal("bad_change", kind: .invalidInput))
        }
        #expect(await second.value == .refused("made-up words"))
    }

    @Test func eachAppSaysHowFarItIs() {
        let said = { (place: SendPlace, state: SendState) in
            line(copy("k-1", state, place: place), of: .page)
        }
        #expect(said(.calendar, .sending) == "Adding the event…")
        #expect(said(.calendar, .sent).hasPrefix("Event added, "))
        #expect(said(.calendar, .takenBack) == "The event was deleted.")
        #expect(said(.notion, .sent).hasPrefix("Page added to Notion, "))
        #expect(said(.slack, .notSent) == "Nothing was sent.")
        #expect(said(.slack, .unknown) == "It may not have gone out. Look in Slack.")
        #expect(
            line(copy("k-1", .sent, place: .gmail, to: "lee@halyard.example"), of: .page)
                .hasPrefix("Emailed lee@halyard.example, "))
    }
}
