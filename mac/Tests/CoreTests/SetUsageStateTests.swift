// The usage page and its limits: the days picked and how the arrows, the bars
// and the calendar change them, what the page shows of an answer, no money when
// only the model on this Mac works, the filter's list, what is typed read as
// the act takes it, and a change that leaves the other limits as they stand.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private func day(_ text: String) -> Date { dayStart(Day(rawValue: text))! }
private func days(_ first: String, _ last: String) -> UsageDays {
    UsageDays(day(first), day(last))
}
private func one(_ text: String) -> UsageDays { days(text, text) }

/// A Monday, whose last seven days begin in the year before.
private let today = day("2027-01-04")

private func took(_ cost: Money, minutes: Int, unpriced: Int = 0) -> UseAmount {
    UseAmount(cost: cost, unpricedCalls: unpriced, workMs: minutes * 60_000)
}
private func row(_ kind: UseKind, _ id: String?, _ name: String?, _ took: UseAmount) -> UseRow {
    UseRow(
        key: UseKey(kind: kind, id: id),
        name: name.map { MarkedText(text: $0, source: .you, unseen: [], cut: false) },
        took: took)
}
private let house = UsageKept(key: UseKey(kind: .folder, id: "f1"), name: .words("House"))

/// Two days of work: one paid, one free.
private let used = UsageViewReturns(
    first: Day(rawValue: "2026-12-29"), last: Day(rawValue: "2027-01-04"),
    today: Day(rawValue: "2027-01-04"), total: took(400_000, minutes: 90),
    days: [
        UseDay(day: Day(rawValue: "2026-12-30"), took: took(400_000, minutes: 60)),
        UseDay(day: Day(rawValue: "2027-01-04"), took: took(0, minutes: 30)),
    ],
    things: [
        row(.chat, "s1", "Trip to Porto", took(300_000, minutes: 40, unpriced: 2)),
        row(.job, "j1", "Morning email", took(100_000, minutes: 20)),
        row(.chat, "s2", nil, took(0, minutes: 12)),
        row(.deletedChats, nil, nil, took(0, minutes: 9)),
        row(.chat, "s3", "The lease", took(0, minutes: 5, unpriced: 1)),
        row(.chat, "s4", "Boiler", took(0, minutes: 4)),
    ],
    folders: [
        row(.noFolder, nil, nil, took(300_000, minutes: 61)),
        row(.jobs, nil, nil, took(100_000, minutes: 20)),
        row(.folder, "f1", "House", took(0, minutes: 9)),
        row(.deletedChats, nil, nil, took(0, minutes: 9)),
    ],
    models: [
        row(.model, "made-up-paid", "Made-Up Paid 5", took(400_000, minutes: 60)),
        row(.model, "made-up-here", "Made-Up Here", took(0, minutes: 30)),
    ], atPos: 3)

private func models(_ choice: RouteChoice) -> ReadState<ModelListReturns> {
    .loaded(
        ModelListReturns(
            models: [], choice: choice, routes: [:], movedUp: 0,
            rev: Rev(rawValue: "made-up-rev"), atPos: 2))
}

private func page(
    _ choice: UsageChoice = UsageChoice(), _ answer: UsageViewReturns = used,
    list: UsageViewReturns? = nil, works: RouteChoice = .thisMacFirst
) -> SetUsageRead? {
    let state = setUsageState(
        SetUsageInputs(
            choice: choice, bars: .loaded(answer), list: .loaded(list ?? answer),
            models: models(works)))
    if case .read(let read) = state { return read }
    return nil
}

@Test func thePageOpensOnTheLastSevenDaysWhicheverDayItIs() {
    let choice = UsageChoice()
    #expect(choice.shown(today: today) == days("2026-12-29", "2027-01-04"))
    // No day is named, so the same read goes on to a new day at midnight.
    #expect(choice.barsRead == UsageViewParams(first: nil, last: nil, keep: nil))
    #expect(choice.listRead == choice.barsRead)
}

@Test func theArrowsGoToTheDaysOfTheSameKind() {
    func moved(_ from: UsageDays, _ steps: Int) -> UsageDays { from.moved(steps, today: today) }
    #expect(moved(.week(to: today), -1) == days("2026-12-22", "2026-12-28"))
    #expect(moved(days("2026-12-22", "2026-12-28"), 1) == .week(to: today))
    #expect(moved(days("2026-12-01", "2026-12-31"), -1) == days("2026-11-01", "2026-11-30"))
    // This month and this year stop at today.
    #expect(moved(days("2026-12-01", "2026-12-31"), 1) == days("2027-01-01", "2027-01-04"))
    #expect(moved(days("2025-01-01", "2025-12-31"), 1) == days("2026-01-01", "2026-12-31"))
    // Never past today, and as many days as before.
    #expect(moved(days("2026-12-30", "2027-01-03"), 1) == days("2026-12-31", "2027-01-04"))
}

@Test func theDaysAreNamedByTheirKind() {
    func name(_ days: UsageDays) -> AppWords { days.name(today: today) }
    #expect(name(.week(to: today)) == "Last 7 days")
    #expect(name(one("2027-01-04")) == "Today")
    #expect(name(one("2026-12-31")) == "Dec 31")
    #expect(name(days("2027-01-01", "2027-01-04")) == "January")
    #expect(name(days("2026-12-01", "2026-12-31")) == "December 2026")
    #expect(name(days("2026-01-01", "2026-12-31")) == "2026")
    #expect(name(days("2026-12-05", "2027-01-02")) == "Dec 5 to Jan 2")
}

@Test func aDayPickedWhereTheBarsAreMonthsHasTheBarsOfItsWeek() {
    var choice = UsageChoice()
    choice.show(days("2026-08-01", "2027-01-04"), today: today)
    choice.show(one("2026-12-10"), today: today)
    #expect(choice.picked == day("2026-12-10"))
    #expect(choice.span == days("2026-12-07", "2026-12-13"))
}

@Test func aDayIsPickedAmongTheBarsOfItsWeek() {
    var choice = UsageChoice()
    choice.show(one("2027-01-02"), today: today)
    #expect(choice.span == nil)
    #expect(choice.listRead.first == Day(rawValue: "2027-01-02"))
    #expect(choice.barsRead.first == nil)
    // Back over the first bar, the bars go along.
    choice.show(one("2026-12-29"), today: today)
    choice.move(-1, today: today)
    #expect(choice.picked == day("2026-12-28"))
    #expect(choice.span == days("2026-12-25", "2026-12-31"))
    choice.showEveryBar()
    #expect(choice.shown(today: today) == days("2026-12-25", "2026-12-31"))
    // The last seven days, picked by hand, are again those of any day.
    choice.show(.week(to: today), today: today)
    #expect(choice == UsageChoice())
}

@Test func aBarPressedShowsItsDaysAndPressedAgainAllOfThem() throws {
    var choice = UsageChoice()
    let bar = try #require(page()?.bars[1])
    choice.press(bar, today: today)
    #expect(choice.picked == day("2026-12-30"))
    let picked = page(choice)
    #expect(picked?.showEveryBar == "Show all 7 days")
    #expect(picked?.bars.map(\.isPale) == [true, false, true, true, true, true, true])
    choice.press(bar, today: today)
    #expect(choice == UsageChoice())
}

@Test func aLongTimeHasABarAMonthWhichOpensTheMonth() throws {
    var choice = UsageChoice()
    choice.show(days("2026-11-20", "2027-01-04"), today: today)
    let long = UsageViewReturns(
        first: Day(rawValue: "2026-11-20"), last: used.last, today: used.today,
        total: used.total, days: used.days, things: [], folders: [], models: [], atPos: 3)
    let bars = try #require(page(choice, long)?.bars)
    #expect(bars.map(\.name) == ["Nov", "Dec", "Jan"])
    #expect(bars.map(\.height) == [0, 1, 0])
    #expect(bars[1].said == "December 2026, $0.40, 1 h")
    #expect(bars[0].said == "Nov 20 to 30, $0.00, 0 seconds")
    choice.press(bars[1], today: today)
    #expect(choice.span == days("2026-12-01", "2026-12-31"))
}

@Test func moreMonthsThanAYearHasAreNamedByTheYearAlone() {
    let long = UsageViewReturns(
        first: Day(rawValue: "2025-12-01"), last: used.last, today: used.today,
        total: used.total, days: used.days, things: [], folders: [], models: [], atPos: 3)
    let names = page(UsageChoice(), long)?.bars.map(\.name) ?? []
    #expect(names == ["", "2026"] + Array(repeating: "", count: 11) + ["2027"])
}

@Test func thePageSaysWhatTheDaysTookAndWhatTookTheMost() {
    let read = page()
    #expect(read?.total == "$0.40")
    #expect(read?.totalNote == "1 h 30 min of work")
    #expect(read?.daysName == "Last 7 days")
    #expect(read?.canGoLater == false)
    #expect(read?.bars.map(\.name) == ["Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Today"])
    #expect(read?.bars.map(\.height) == [0, 1, 0, 0, 0, 0, 0])
    #expect(read?.rows.count == 5)
    #expect(read?.showEveryRow == "Show all 6")
    // A call with no price is never shown as nothing spent.
    #expect(
        read?.rows.map(\.cost) == ["at least $0.30", "$0.10", "Free", "Free", "no price"])
    #expect(read?.rows.map(\.time) == ["40 min", "20 min", "12 min", "9 min", "5 min"])
    #expect(
        read?.rows.map(\.opens) == [
            .page(.chatDetails(SessionId(rawValue: "s1"))), .page(.job(JobId(rawValue: "j1"))),
            .page(.chatDetails(SessionId(rawValue: "s2"))), .nothing,
            .page(.chatDetails(SessionId(rawValue: "s3"))),
        ])
    #expect(read?.rows[2].thing.name == .words("A chat"))
    #expect(read?.rows[3].thing.name == .words("Deleted chats and comments"))
    var whole = UsageChoice()
    whole.wholeList = true
    #expect(page(whole)?.rows.count == 6)
    #expect(page(whole)?.showEveryRow == nil)
}

@Test func daysOfOnlyFreeWorkHaveBarsOfTime() {
    let free = UsageViewReturns(
        first: used.first, last: used.last, today: used.today, total: took(0, minutes: 90),
        days: [
            UseDay(day: Day(rawValue: "2026-12-30"), took: took(0, minutes: 60)),
            UseDay(day: Day(rawValue: "2027-01-04"), took: took(0, minutes: 30)),
        ], things: [], folders: [], models: [], atPos: 3)
    #expect(page(UsageChoice(), free)?.bars.map(\.height) == [0, 1, 0, 0, 0, 0, 0.5])
    #expect(page(UsageChoice(), free)?.total == "Free")
    let local = page(UsageChoice(), free, works: .thisMacOnly)
    #expect(local?.showsMoney == false)
    #expect(local?.total == "1 h 30 min")
    #expect(local?.totalNote == "of work, all on this Mac")
    #expect(local?.bars.prefix(2).map(\.said) == ["Dec 29, 0 seconds", "Dec 30, 1 h"])
    // Money spent in these days still shows, whatever is chosen now.
    #expect(page(works: .thisMacOnly)?.showsMoney == true)
}

@Test func theTotalAndTheListAreOfTheDayPicked() {
    var choice = UsageChoice()
    choice.show(one("2027-01-04"), today: today)
    let list = UsageViewReturns(
        first: used.last, last: used.last, today: used.today, total: took(0, minutes: 30),
        days: [], things: [used.things[2]], folders: [], models: [], atPos: 3)
    let read = page(choice, list: list)
    #expect(read?.daysName == "Today")
    #expect(read?.total == "Free")
    #expect(read?.rows.count == 1)
    #expect(read?.bars.count == 7)
}

@Test func anAnswerThatFailedOrIsOnItsWayIsNoUsage() {
    func state(_ bars: ReadState<UsageViewReturns>, _ list: ReadState<UsageViewReturns>)
        -> SetUsageState
    {
        setUsageState(
            SetUsageInputs(
                choice: UsageChoice(), bars: bars, list: list, models: models(.thisMacFirst)))
    }
    #expect(state(.loading, .loading) == .loading)
    #expect(state(.loaded(used), .loading) == .loading)
    #expect(state(.loaded(used), .failed(.noAnswer)) == .couldNotRead)
}

@Test func aFoldersRowCountsOnlyItAndGoesOnToItsChats() {
    var choice = UsageChoice()
    choice.list = .folders
    let rows = page(choice)?.rows
    #expect(rows?.map(\.opens) == [.only, .only, .only, .nothing])
    let model = UsageKept(key: used.models[0].key, name: .words("Paid"))
    choice.toggle(model)
    choice.open(UsageKept(key: used.folders[0].key, name: .words("No folder")))
    choice.open(house)
    #expect(choice.kept == [model, house])
    #expect(choice.list == .things)
    #expect(choice.barsRead.keep == [model.key, house.key])
    #expect(choice.filterRead.keep == nil)
    choice.toggle(house)
    #expect(choice.kept == [model])
}

@Test func theFilterListsWhatCanBePickedByName() {
    var choice = UsageChoice()
    choice.toggle(house)
    let all = usageFilter(used, choice: choice, typed: "", showsMoney: true)
    #expect(all.things.isEmpty)
    #expect(all.folders.map(\.isOn) == [false, false, true])
    #expect(all.models.map(\.amount) == ["$0.40", "Free"])
    let found = usageFilter(used, choice: choice, typed: " LEASE", showsMoney: false)
    #expect(found.things.map(\.thing.key.id) == ["s3"])
    #expect(found.things.map(\.amount) == ["5 min"])
    #expect(found.folders.isEmpty)
    #expect(usageFilter(used, choice: choice, typed: "zebra", showsMoney: true).isEmpty)
    // The app's own words for a row are found too.
    #expect(usageFilter(used, choice: choice, typed: "no fol", showsMoney: true).folders.count == 1)
}

@Test func theCalendarMarksTheDaysShownAndHowMuchEachTook() {
    let shown = UsageDays.week(to: today)
    let two = usageCalendarDays(ending: today, today: today)
    #expect(two == days("2026-12-01", "2027-01-04"))
    let calendar = usageCalendar(two, shown: shown, today: today, used: used)
    #expect(calendar.months.map(\.name) == ["December 2026", "January 2027"])
    // December 2026 began on a Tuesday, January 2027 on a Friday.
    #expect(calendar.months.map { $0.weeks[0].prefix { $0 == nil }.count } == [2, 5])
    #expect(calendar.months.map(\.weeks.count) == [5, 6])
    #expect(calendar.months.allSatisfy { $0.weeks.allSatisfy { $0.count == 7 } })
    #expect(calendar.months[1].whole == days("2027-01-01", "2027-01-04"))
    let december = calendar.months[0].weeks.joined().compactMap { $0 }
    #expect(december.count == 31)
    #expect(december.filter(\.isShown).map(\.number) == ["29", "30", "31"])
    #expect(december[28].isFirst)
    #expect(december[29].share == 1)
    let january = calendar.months[1].weeks.joined().compactMap { $0 }
    #expect(january[3].isLast)
    #expect(january[3].share == 0.5)
    #expect(january.map(\.isToCome).firstIndex(of: true) == 4)
    #expect(calendar.later == nil)
    #expect(calendar.earlier == day("2026-12-01"))
    #expect(calendar.from == "Dec 29, 2026")
    #expect(calendar.to == "Jan 4, 2027")
    #expect(
        calendar.ready.map(\.name) == ["Today", "Last 7 days", "January", "December", "2026"])
    #expect(calendar.ready.map(\.isOn) == [false, true, false, false, false])
    #expect(calendar.ready[4].days == days("2026-01-01", "2026-12-31"))
    let before = usageCalendar(
        usageCalendarDays(ending: calendar.earlier, today: today), shown: shown, today: today,
        used: nil)
    #expect(before.months.map(\.name) == ["November 2026", "December 2026"])
    #expect(before.later == day("2027-01-01"))
}

@Test func usageOpensAfreshOnceTheSettingsAreLeft() async {
    await MainActor.run {
        let settings = SettingsWindow.of(Navigation())
        settings.usage.show(one("2027-01-02"), today: today)
        settings.left()
        #expect(settings.usage == UsageChoice())
    }
}

private let someLimits = UsageLimits(dayCost: 3_000_000, dayRuns: 100, runSeconds: 1_200)

private func limitsRead(_ limits: UsageLimits = someLimits, works: RouteChoice = .thisMacFirst)
    -> UsageLimitsRead?
{
    let state = usageLimitsState(
        .loaded(UsageLimitsReturns(limits: limits, atPos: 3)), models: models(works),
        change: .yes)
    if case .read(let read) = state { return read }
    return nil
}

@Test func eachLimitIsSaidAndShownAsItIsTyped() {
    let read = limitsRead()
    #expect(read?.day.map(\.words) == ["$3.00", "100"])
    #expect(read?.run.map(\.words) == ["No limit", "20 min", "No limit"])
    #expect(read?.day.map(\.shown) == ["$3.00", "100"])
    #expect(read?.run.map(\.shown) == ["", "20", ""])
    #expect(read?.saved == someLimits)
    #expect(read?.set == "3 set")
    #expect(limitsRead(UsageLimits())?.set == "None")
}

@Test func withOnlyTheModelOnThisMacTheMoneyLimitsAreLeftOut() {
    let read = limitsRead(works: .thisMacOnly)
    #expect(read?.day.map(\.limit) == [.dayRuns])
    #expect(read?.run.map(\.limit) == [.runSeconds, .runSteps])
    #expect(read?.set == "2 set")
}

@Test func voiceOverTellsEachLimitsFieldFromTheOthers() {
    let said = SetUsageLimit.allCases.map { SetUsageWords.nameSaid($0).text }
    #expect(Set(said).count == said.count)
}

@Test func whatIsTypedIsReadAsTheActTakesIt() {
    #expect(SetUsageTyped("3", for: .dayCost) == .value(3_000_000))
    #expect(SetUsageTyped("$3.5", for: .runCost) == .value(3_500_000))
    #expect(SetUsageTyped(" 0.05 ", for: .dayCost) == .value(50_000))
    #expect(SetUsageTyped("1,000", for: .dayRuns) == .value(1_000))
    #expect(SetUsageTyped("20", for: .runSeconds) == .value(1_200))
    #expect(SetUsageTyped("10080", for: .runSeconds) == .value(604_800))
    #expect(SetUsageTyped("40", for: .runSteps) == .value(40))
    for limit in SetUsageLimit.allCases {
        #expect(SetUsageTyped("  ", for: limit) == .noLimit)
        for refused in ["0", "-1", "no", "1,00", "１", "10081", "99999999"] {
            #expect(SetUsageTyped(refused, for: limit) == .notAValue)
        }
    }
    for refused in ["$", "3.", ".5", "3.005", "10000.01"] {
        #expect(SetUsageTyped(refused, for: .dayCost) == .notAValue)
    }
    #expect(SetUsageTyped("1.5", for: .runSteps) == .notAValue)
}

@Test func whatAFieldShowsReadsBackAsTheSameLimit() {
    #expect(SetUsageTyped.shown(1_200_000_000, for: .dayCost) == "$1200.00")
    #expect(SetUsageTyped.shown(10_000, for: .dayRuns) == "10,000")
    #expect(SetUsageTyped.shown(90, for: .runSeconds) == "1.5")
    for (limit, value) in [
        (SetUsageLimit.dayCost, 10_000_000_000), (.dayRuns, 10_000), (.runSeconds, 604_800),
    ] {
        #expect(SetUsageTyped(SetUsageTyped.shown(value, for: limit), for: limit) == .value(value))
    }
}

/// The limits a sent line gives.
private func limits(in sent: [String: Json]) -> Json? {
    guard case .object(let params) = sent["params"] else { return nil }
    return params["limits"]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangeLeavesTheOtherLimitsAsTheyStand() async {
    let rig = ActRig(capabilities: ["link", "usage"])
    let farEnd = await rig.link.connect()
    let presses = SetUsagePresses(acts: rig.runner)
    guard let shown = limitsRead() else {
        Issue.record("not read")
        return
    }
    async let first: Void = presses.set(.runSteps, to: 40, over: shown)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("usage.set_limits"))
    #expect(
        limits(in: sent)
            == .object([
                "day_cost": .int(3_000_000), "day_runs": .int(100), "run_seconds": .int(1_200),
                "run_steps": .int(40),
            ]))
    await farEnd.write(resultLine(callNumber(sent), UsageSetLimitsReturns(atPos: 4)))
    await first
    #expect(presses.limits?.state == .done)
    // The page still shows what it read before the first change: the second
    // must not undo it. Nil takes a limit away.
    async let second: Void = presses.set(.dayCost, to: nil, over: shown)
    let next = await sentCall(farEnd)
    #expect(
        limits(in: next)
            == .object([
                "day_runs": .int(100), "run_seconds": .int(1_200), "run_steps": .int(40),
            ]))
    await farEnd.write(resultLine(callNumber(next), UsageSetLimitsReturns(atPos: 5)))
    await second
    #expect(presses.pressedLast == .dayCost)
}

@MainActor @Test func whatTheDaysTookIsCountedAgainAsRunsGoOn() throws {
    let row = try #require(readFeedRows.first { $0.read == "usage.view" })
    let run = ReadArrival.run(MadeUp.run("r1", session: "s1"))
    #expect(row.feeds(run, .object([:]), Store()))
    #expect(row.feeds(.marksMoved(["deleted"]), .object([:]), Store()))
    #expect(!row.feeds(.marksMoved(["settings"]), .object([:]), Store()))
}
