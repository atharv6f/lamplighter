// The bands' words: the canvas's, with the counts, times and caps of the
// store, and one run said as one.

import Core
import Foundation
import LinkRecords
import Testing

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let kolkata = DrawingZone(ownerZone: "Asia/Kolkata", orThisMacs: "UTC")

@Test func theBandsSayTheCanvasWordsWithTheStoresFacts() {
    let alive = Time(Date(timeIntervalSince1970: 1_796_825_760))
    #expect(
        ShellBand.reader(lastAlive: alive).words(in: kolkata).text
            == "Lamplighter is not running. It was last alive at 7:46 PM. You are reading saved history."
    )
    #expect(
        ShellBand.reading(runs: 2).words(in: london).text
            == "Lamplighter is back. It is checking 2 runs that were cut off, so that nothing is done twice. Your messages are kept and answered after that."
    )
    #expect(
        ShellBand.trial(cap: 1_000_000, capRuns: 400).words(in: london).text
            == "Trial copy. Its own data and chats, limited to $1.00 and 400 runs a day. Nothing here touches your real Lamplighter."
    )
    #expect(
        ShellBand.trial(cap: nil, capRuns: nil).words(in: london).text
            == "Trial copy. Its own data and chats. Nothing here touches your real Lamplighter."
    )
}

@Test func oneRunAndOneMessageAreSaidAsOne() {
    #expect(
        ShellBand.reading(runs: 1).words(in: london).text.contains(
            "checking 1 run that was cut off"))
    let facts = SafeModeFacts(
        since: Time(Date(timeIntervalSince1970: 1_796_825_520)), keptMessages: 1)
    #expect(
        ShellBand.safeMode(facts).words(in: london).text
            == "Safe mode. Lamplighter takes your messages but does no work. Since 2:12 PM it has kept 1 message."
    )
    #expect(
        ShellBand.safeMode(nil).words(in: london).text
            == "Safe mode. Lamplighter takes your messages but does no work.")
}

@Test func keepingNothingIsSaidWithoutAFigure() {
    let facts = SafeModeFacts(
        since: Time(Date(timeIntervalSince1970: 1_796_825_520)), keptMessages: 0)
    #expect(
        ShellBand.safeMode(facts).words(in: london).text
            .hasSuffix("Since 2:12 PM it has kept no messages."))
}

@Test func theBandsNobodyDrewSayTheAppsOwnWords() {
    #expect(
        ShellBand.reconnecting.words(in: london)
            == "Reconnecting to Lamplighter. Counts and lists may be out of date until it is back.")
    #expect(
        ShellBand.catchingUp.words(in: london)
            == "Catching up with what changed while this app was away")
    // The state's name is a name from the code, so the words do not show it.
    let notKnown = ShellBand.notKnown(ServiceState(rawValue: "made_up")).words(in: london).text
    #expect(notKnown.hasPrefix("Lamplighter is in a state this app does not know"))
    #expect(!notKnown.contains("made_up"))
    #expect(
        ShellBand.readAgain.words(in: london)
            == "A change could not be read. What this app shows was read again from Lamplighter.")
}

@Test func theDownModelsBandSaysWhatWaits() {
    let since = Time(Date(timeIntervalSince1970: 1_796_824_320))
    #expect(
        ShellBand.modelDown(ModelDown(since: since, work: .privateWaits(restOn: .paid))).words(
            in: london
        ).text
            == "The model on this Mac is not answering, since 1:52 PM. Private chats and private jobs wait. Other work uses the paid model."
    )
    #expect(
        ShellBand.modelDown(ModelDown(since: since, work: .stops)).words(in: london).text
            == "The model on this Mac is not answering, since 1:52 PM. Nothing can run until it is back."
    )
    #expect(
        ShellBand.modelDown(ModelDown(since: since, work: .stops, ownersApp: .ollama))
            .words(in: london).text
            == "The model on this Mac is not answering, since 1:52 PM. Nothing can run until it is back. Open Ollama to start it."
    )
}

@Test func theBandSaysWhichModelIsAwayAndWhichWorks() {
    func said(_ work: WorkWithoutIt) -> String {
        let since = Time(Date(timeIntervalSince1970: 1_796_824_320))
        return ShellBand.modelDown(ModelDown(since: since, work: work)).words(in: london).text
    }
    #expect(
        said(.privateWaits(restOn: .onThisMac))
            == "A model on this Mac is not answering, since 1:52 PM. Private chats and private jobs wait. Other work uses another model on this Mac."
    )
    #expect(
        said(.onlyPrivateRuns)
            == "Your main model is not answering, since 1:52 PM. Only private chats and private jobs run until it is back."
    )
    #expect(
        said(.goesTo(.paid))
            == "Your main model is not answering, since 1:52 PM. The paid model does its work until it is back."
    )
    #expect(
        said(.goesTo(.onThisMac))
            == "Your main model is not answering, since 1:52 PM. Another model on this Mac does its work until it is back."
    )
}
