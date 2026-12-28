// The status page from the service's status: its heading and since when, the
// programs it watches as the canvas names them, the heartbeat, the day's use
// with and without a paid model, and the latest three notices, each said
// from now in the owner's zone. The data is made up.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15:04 PM in London.
private let now = Date(timeIntervalSince1970: 1_796_825_704)

private func decoded<Record: Decodable>(_ type: Record.Type, _ json: String) -> Record {
    do {
        return try JSONDecoder().decode(type, from: Data(json.utf8))
    } catch {
        preconditionFailure("A made-up record did not decode: \(error)")
    }
}

/// A status in the state given, with the programs, the heartbeat and the
/// day's use the canvas draws.
private func status(
    _ state: String = "serving", programs: String? = nil, heartbeat: String? = nil,
    unpriced: Int = 0, keepHere: Bool = false, log: String = "null",
    limits: String = #""cap": 3000000, "cap_runs": 100, "#
) -> Status {
    let programs =
        programs ?? #"[{"name": "Local model"}, {"name": "Screen"}, {"name": "Phoenix"}]"#
    let heartbeat = heartbeat ?? #"{"set_up": true, "last_ping": "2026-12-09T14:15:00Z"}"#
    return decoded(
        Status.self,
        """
        {"state": "\(state)", "now": "2026-12-09T14:15:04Z", "up_since": "2026-12-09T13:21:00Z",
         "working": [], "asking": [],
         "today": {"day": "2026-12-09", "resets_at": "2026-12-10T00:00:00Z", "spent": 400000,
                   \(limits)"unpriced_calls": \(unpriced), "runs": 14},
         "phone": {"set_up": false, "from_others": 0}, "heartbeat": \(heartbeat),
         "programs": \(programs), "next_jobs": [], "results_waiting": 0, "keep_here": \(keepHere),
         "log": \(log)}
        """)
}

/// A notice saved at the time given, in the harness's made-up words.
private func notice(
    _ id: String, at time: String, kind: String = "program_down", needsYou: Bool = false,
    toPhone: Bool = false
) -> Notice {
    decoded(
        Notice.self,
        """
        {"id": "\(id)", "at": "\(time)", "notice_kind": "\(kind)",
         "text": {"source": "harness", "text": "made-up notice \(id)", "cut": false, "unseen": []},
         "needs_you": \(needsYou), "to_phone": \(toPhone)}
        """)
}

private let withAPaidModel = StatusReads(
    listsNotices: true, modelsOnThisMac: [ModelsMadeUp.local], onlyThisMac: false)

@Test func theStatusPageSaysWhatTheCanvasSays() {
    let page = statusState(status(), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(page.heading == "Lamplighter is running")
    #expect(page.since == "Since 1:21 PM today.")
    #expect(
        page.programs == [
            StatusProgram(
                name: .words("The model on this Mac"),
                detail: .model(RecordText("Made-Up Local 9B"), allWorkRunsOnIt: false),
                answering: true,
                state: "Answering"),
            StatusProgram(
                name: .words("The instruction detector"),
                detail: .words("Reads outside text before any model sees it"), answering: true,
                state: "Answering"),
            StatusProgram(
                name: .words("Phoenix, the trace viewer"), detail: nil, answering: true,
                state: "Answering"),
        ])
    #expect(
        page.heartbeat
            == StatusHeartbeat(
                detail: "If this Mac goes silent, the outside service you chose notices.",
                state: "Last ping at 2:15 PM"))
    #expect(
        page.today
            == StatusToday(line: "Today: $0.40 of $3.00, and 14 of 100 runs", detail: nil))
}

@Test func withNoLimitTheDaysUseIsOnlyCounted() {
    let page = statusState(
        status(limits: ""), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(page.today == StatusToday(line: "Today: $0.40, and 14 runs", detail: nil))
}

@Test func withOnlyTheModelOnThisMacNoMoneyIsShownAndNothingIsMissing() {
    let reads = StatusReads(
        listsNotices: true, modelsOnThisMac: [ModelsMadeUp.local], onlyThisMac: true)
    let page = statusState(
        status(heartbeat: #"{"set_up": false}"#), notices: [], reads: reads, now: now,
        zone: london)
    #expect(
        page.today
            == StatusToday(
                line: "Today: 14 of 100 runs",
                detail: "No money is spent. The model on this Mac has no price."))
    #expect(
        page.programs.first?.detail
            == .model(RecordText("Made-Up Local 9B"), allWorkRunsOnIt: true))
    #expect(
        page.heartbeat
            == StatusHeartbeat(
                detail:
                    "Not set up. It is a choice: an outside service that notices if this Mac goes silent.",
                state: "Off"))
}

@Test func aProgramThatStoppedAnsweringSaysSinceWhen() {
    let down = status(programs: #"[{"name": "Phoenix", "down_since": "2026-12-09T13:52:00Z"}]"#)
    let page = statusState(down, notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(page.programs.map(\.answering) == [false])
    #expect(page.programs.map(\.state) == ["Not answering since 1:52 PM"])
    let yesterday = status(
        programs: #"[{"name": "Phoenix", "down_since": "2026-12-08T13:52:00Z"}]"#)
    let later = statusState(yesterday, notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(later.programs.map(\.state) == ["Not answering since Dec 8, 1:52 PM"])
}

@Test func aProgramTheAppDoesNotKnowIsShownByTheServicesOwnName() {
    let page = statusState(
        status(programs: #"[{"name": "Made-up watcher"}]"#), notices: [], reads: withAPaidModel,
        now: now, zone: london)
    #expect(page.programs.map(\.name) == [.notKnown(RecordText("Made-up watcher"))])
    #expect(page.programs.map(\.detail) == [nil])
}

@Test func theModelOnThisMacIsTheOneTheServiceWatches() {
    let idle = Model(
        name: "idle", label: "Made-Up Idle 4B", onThisMac: true, priced: false, thinking: [])
    let reads = StatusReads(
        listsNotices: true, modelsOnThisMac: [idle, ModelsMadeUp.local], onlyThisMac: true)
    let page = statusState(status(), notices: [], reads: reads, now: now, zone: london)
    #expect(
        page.programs.first?.detail
            == .model(RecordText("Made-Up Local 9B"), allWorkRunsOnIt: true))
}

@Test func aModelTheOwnerRenamedIsShownByItsNewName() {
    let renamed = Model(
        name: "local", label: "Made-Up Local 9B", shownAs: "Work", onThisMac: true,
        priced: false, up: true, thinking: [])
    let reads = StatusReads(listsNotices: true, modelsOnThisMac: [renamed], onlyThisMac: true)
    let page = statusState(status(), notices: [], reads: reads, now: now, zone: london)
    #expect(page.programs.first?.detail == .model(RecordText("Work"), allWorkRunsOnIt: true))
}

@Test func eachOfSeveralLocalModelsIsNamedFromItsOwnProgram() {
    let page = statusState(
        status(programs: #"[{"name": "Local model local"}, {"name": "Local model large"}]"#),
        notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(
        page.programs.map(\.detail) == [
            .model(RecordText("Made-Up Local 9B"), allWorkRunsOnIt: false),
            // One the settings give no other name.
            .model(RecordText("large"), allWorkRunsOnIt: false),
        ])
}

@Test func theLocalModelHasNoNameLineUntilTheModelsAreRead() {
    let reads = StatusReads(listsNotices: true, modelsOnThisMac: [], onlyThisMac: false)
    let page = statusState(status(), notices: [], reads: reads, now: now, zone: london)
    #expect(page.programs.first?.detail == nil)
}

@Test func callsWithNoPriceAreCountedUnderTheLineNeverAsFree() {
    let one = statusState(
        status(unpriced: 1), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(one.today.detail == "1 call had no price, so it is in no sum.")
    let many = statusState(
        status(unpriced: 1204), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(many.today.detail == "1,204 calls had no price, so they are in no sum.")
}

@Test func aHeartbeatThatHasNotPingedSaysSo() {
    let page = statusState(
        status(heartbeat: #"{"set_up": true}"#), notices: [], reads: withAPaidModel, now: now,
        zone: london)
    #expect(page.heartbeat.state == "No ping yet")
    let yesterday = statusState(
        status(heartbeat: #"{"set_up": true, "last_ping": "2026-12-08T23:59:00Z"}"#), notices: [],
        reads: withAPaidModel, now: now, zone: london)
    #expect(yesterday.heartbeat.state == "Last ping on Dec 8, 11:59 PM")
}

@Test func theHeadingFollowsTheStatusState() {
    let said = ["serving", "reading", "safe_mode", "made_up"].map {
        statusState(status($0), notices: [], reads: withAPaidModel, now: now, zone: london)
            .heading
    }
    #expect(
        said == [
            "Lamplighter is running", "Lamplighter is checking open runs",
            "Lamplighter is in safe mode", "Lamplighter is in a state this app does not know",
        ])
}

@MainActor @Test func thePageListsTheLatestThreeNoticesNewestFirst() {
    let store = Store()
    for (id, time) in [
        ("ntc_a", "2026-12-09T10:12:00Z"), ("ntc_b", "2026-12-08T16:40:00Z"),
        ("ntc_c", "2026-12-09T13:21:00Z"), ("ntc_d", "2026-12-07T09:00:00Z"),
    ] {
        store.notices[ItemId(rawValue: id)] = notice(id, at: time)
    }
    let page = statusState(
        status(), notices: noticesNewestFirst(store), reads: withAPaidModel, now: now,
        zone: london)
    #expect(page.notices?.map(\.id.rawValue) == ["ntc_c", "ntc_a", "ntc_b"])
    #expect(page.notices?.map(\.when) == ["Today 1:21 PM", "Today 10:12 AM", "Tue 4:40 PM"])
}

@Test func withoutNoticesListedThePageLeavesThemOut() {
    let reads = StatusReads(listsNotices: false, modelsOnThisMac: [], onlyThisMac: false)
    let page = statusState(
        status(), notices: [notice("ntc_a", at: "2026-12-09T10:12:00Z")], reads: reads, now: now,
        zone: london)
    #expect(page.notices == nil)
}

@Test func aNoticesTimeIsSaidByHowManyOfTheOwnersDaysBackItIs() {
    func when(_ text: String) -> AppWords {
        StatusTimes.notice(
            decoded(Time.self, "\"\(text)\"").date, now: now, zone: london)
    }
    #expect(when("2026-12-09T00:05:00Z") == "Today 12:05 AM")
    #expect(when("2026-12-08T23:55:00Z") == "Tue 11:55 PM")
    #expect(when("2026-12-03T09:00:00Z") == "Thu 9:00 AM")
    #expect(when("2026-12-02T09:00:00Z") == "Dec 2, 9:00 AM")
    // A time after now, from a clock set wrong, is never said as today.
    #expect(when("2026-12-10T09:00:00Z") == "Dec 10, 9:00 AM")
    // The day is the owner's: 11:30 PM in UTC is already the next day in Tokyo.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    let late = decoded(Time.self, "\"2026-12-09T05:00:00Z\"").date
    #expect(StatusTimes.notice(late, now: now, zone: tokyo) == "Today 2:00 PM")
}

@Test func aNoticeThatNeedsTheOwnerOffersThePlaceItIsAbout() {
    let connector = SavedNoticeRow(
        notice("ntc_a", at: "2026-12-09T10:12:00Z", kind: "connector", needsYou: true),
        now: now, zone: london)
    #expect(connector.opens == NoticeOpens(words: "Review", route: .connections))
    let improvement = SavedNoticeRow(
        notice("ntc_b", at: "2026-12-09T10:12:00Z", kind: "improvement", needsYou: true),
        now: now, zone: london)
    #expect(improvement.opens == NoticeOpens(words: "Look", route: .improvement))
    // One that only tells offers nothing, and nor does a kind with no place.
    let told = SavedNoticeRow(
        notice("ntc_c", at: "2026-12-09T10:12:00Z", kind: "connector"), now: now, zone: london)
    #expect(told.opens == nil)
    let noPlace = SavedNoticeRow(
        notice("ntc_d", at: "2026-12-09T10:12:00Z", kind: "made_up", needsYou: true), now: now,
        zone: london)
    #expect(noPlace.opens == nil)
}

@Test func theStatusRouteNeedsTheLinkAndTheWatch() {
    let lines = RouteLines(routes: StatusRoutes.lines, parts: StatusRoutes.parts)
    let everyRoute = Set(RouteName.allCases)
    #expect(
        gate(.status, lines: lines, offered: ["link", "watch"], built: everyRoute)
            == .opens(parts: []))
    #expect(gate(.status, lines: lines, offered: ["link"], built: everyRoute) == .needsNewer)
}

@Test func theNoticesPageOpensOnlyOnAServiceThatListsNotices() {
    let lines = RouteLines(routes: StatusRoutes.lines, parts: StatusRoutes.parts)
    let everyRoute = Set(RouteName.allCases)
    #expect(
        gate(.notices, lines: lines, offered: ["link", "watch", "notices"], built: everyRoute)
            == .opens(parts: []))
    #expect(
        gate(.notices, lines: lines, offered: ["link", "watch"], built: everyRoute) == .needsNewer)
}

@Test func whatTheStatusPageReadsBeyondItsNeedsItLeavesOutWhenNotListed() {
    #expect(
        routeLineProblems(RouteLines(routes: StatusRoutes.lines, parts: StatusRoutes.parts)) == [
            "Status calls into notices, which no line of status needs",
            "Status calls into pause_work, which no line of status needs",
            "Status calls into privacy, which no line of status needs",
            "StatusLocal calls into models, which no line of status needs",
        ])
}

@Test func theKeepHereSwitchShowsWhatTheStatusSays() {
    let off = statusState(status(), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(off.keepHere == KeepHereCard(on: false, line: KeepHereWords.offLine))
    let on = statusState(
        status(keepHere: true), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(on.keepHere == KeepHereCard(on: true, line: "On. Turn it off and held work goes on."))
}

@Test func theLogIsNamedAsTheServiceSaysItAndLeftOutWhenItSaysNone() {
    let path = "~/Library/Logs/Lamplighter/made-up/service.log"
    let named = statusState(
        status(log: "\"\(path)\""), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(named.log == RecordText(path))
    let none = statusState(status(), notices: [], reads: withAPaidModel, now: now, zone: london)
    #expect(none.log == nil)
}
