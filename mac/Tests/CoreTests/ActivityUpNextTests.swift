// The drawer of a job that is due next: when it is due, what the job is,
// and the acts it offers, from the board's due time and `job.get`.

import Core
import Foundation
import LinkRecords
import Testing
import Words

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
// 14:16:04 on Wednesday 9 December 2026, in London as in UTC.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func due(_ at: String = "2026-12-09T15:00:00Z", skipped: Bool = false) -> DueTime {
    ActivityMadeUp.decoded(ActivityMadeUp.due("release-watch", at: at, skipped: skipped))
}

private func read(_ fields: String = "") -> ReadState<JobGetReturns> {
    .loaded(
        ActivityMadeUp.decoded(
            ActivityMadeUp.jobGet(ActivityMadeUp.job("release-watch", fields: fields))))
}

@Test func theDrawerSaysWhenTheJobIsDueAndWhatItIs() {
    let drawer = activityUpNextState(
        due(),
        job: read(
            #""first_look": {"script": null, "addresses": ["a", "b", "c"]}, "reply_place": "phone","#
        ), now: now, zone: london)
    #expect(drawer.title == RecordText("release-watch"))
    #expect(drawer.due == "Up next, at 15:00")
    #expect(drawer.opensJob == .job(JobId(rawValue: "release-watch")))
    guard case .read(let facts) = drawer.job else {
        Issue.record("the job was read")
        return
    }
    #expect(
        facts.about
            == "A job. It looks at 3 pages first, which is free, and starts a run only if one changed."
    )
    #expect(facts.mode == .words("Auto"))
    #expect(facts.replies == .words("On your phone"))
    #expect(facts.acts == [.runNow, .skip, .pause])
    #expect(
        facts.actsNote
            == "Skip this one leaves the 15:00 time out and keeps the job on. Pause stops every time until you turn it on again."
    )
}

@Test func aTimeSkippedOrAJobPausedOffersOnlyWhatIsLeft() {
    let skipped = activityUpNextState(
        due(skipped: true), job: read(), now: now, zone: london)
    #expect(skipped.due == "Skipped by you, at 15:00")
    guard case .read(let facts) = skipped.job else {
        Issue.record("the job was read")
        return
    }
    #expect(facts.acts == [.runNow, .pause])
    let paused = activityUpNextState(
        due(), job: read(#""enabled": false,"#), now: now, zone: london)
    guard case .read(let pausedFacts) = paused.job else {
        Issue.record("the job was read")
        return
    }
    #expect(pausedFacts.acts == [.runNow])
}

@Test func whileTheJobIsReadTheDrawerSaysOnlyWhenItIsDue() {
    let tomorrow = due("2026-12-10T02:00:00Z")
    let loading = activityUpNextState(tomorrow, job: .loading, now: now, zone: london)
    #expect(loading.due == "Up next, tomorrow at 02:00")
    #expect(loading.job == .loading)
    let failed = activityUpNextState(
        tomorrow, job: .failed(.notReadable), now: now, zone: london)
    #expect(failed.job == .failed)
}

@Test func aPrivateJobAndAJobWithoutAFirstLookSaySo() {
    let job = { (fields: String) -> Job in
        ActivityMadeUp.decoded(ActivityMadeUp.job("tidy-downloads", fields: fields))
    }
    #expect(activityJobAbout(job(#""private": true,"#)) == "A private job.")
    #expect(
        activityJobAbout(job(#""first_look": {"script": null, "addresses": ["a"]},"#))
            == "A job. It looks at one page first, which is free, and starts a run only if it changed."
    )
}

@Test func theDrawerOpensFromThePagesOwnStateWhileTheBoardStillHasTheTime() {
    let local: Json = .object([
        "up_next": .object([
            "job": .string("release-watch"), "at": .string("2026-12-09T15:00:00Z"),
        ])
    ])
    let opened = activityOpened(local)
    #expect(
        opened
            == .upNext(
                job: JobId(rawValue: "release-watch"), at: Time(text: "2026-12-09T15:00:00Z")!))
    let board = ActivityMadeUp.board(upNext: [
        ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z")
    ])
    #expect(opened.flatMap { activityDrawer($0, on: board) } == .upNext(due()))
    // Another time of the same job is another drawer.
    let later = ActivityMadeUp.board(upNext: [
        ActivityMadeUp.due("release-watch", at: "2026-12-09T17:00:00Z")
    ])
    #expect(opened.flatMap { activityDrawer($0, on: later) } == nil)
    // Once the time ran, the board no longer has it, and the drawer closes.
    let moved = ActivityMadeUp.board()
    #expect(opened.flatMap { activityDrawer($0, on: moved) } == nil)
    #expect(activityOpened(.object(["up_next": .string("release-watch")])) == nil)
    #expect(activityOpened(nil) == nil)
}

@MainActor @Test func theCardOfTheOpenDrawerIsPicked() {
    let board = ActivityMadeUp.board(upNext: [
        ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z"),
        ActivityMadeUp.due("release-watch", at: "2026-12-09T17:00:00Z"),
    ])
    guard
        case .columns(let columns) = activityBoardState(
            .loaded(board), store: Store(), now: now, zone: london)
    else {
        Issue.record("the board was read")
        return
    }
    let cards = columns[0].cards
    let opened = ActivityOpened.upNext(
        job: JobId(rawValue: "release-watch"), at: Time(text: "2026-12-09T17:00:00Z")!)
    #expect(cards.map { activityIsOpen($0, opened) } == [false, true])
    #expect(cards.map { activityIsOpen($0, nil) } == [false, false])
}

@Test func theDrawerStaysWhileTheBoardIsReadAgainButNotOnceItIsClosed() {
    let opened = ActivityOpened.upNext(
        job: JobId(rawValue: "release-watch"), at: Time(text: "2026-12-09T15:00:00Z")!)
    let board = ActivityMadeUp.board(upNext: [
        ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z")
    ])
    let drawn = activityDrawerShown(opened, on: board, last: nil)
    #expect(drawn == .upNext(due()))
    // The board could not be read again: the drawer drawn last stays.
    #expect(activityDrawerShown(opened, on: nil, last: drawn) == drawn)
    // Closed, or another drawer open: the one drawn last does not come back.
    #expect(activityDrawerShown(nil, on: nil, last: drawn) == nil)
    let other = ActivityOpened.upNext(
        job: JobId(rawValue: "release-watch"), at: Time(text: "2026-12-09T17:00:00Z")!)
    #expect(activityDrawerShown(other, on: nil, last: drawn) == nil)
    // Once the board is read, it says again whether the drawer stays.
    #expect(activityDrawerShown(opened, on: ActivityMadeUp.board(), last: drawn) == nil)
}
