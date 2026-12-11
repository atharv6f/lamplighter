// A walk: its steps read from a file, the trial app's launch argument that
// names one, each step taken on a shell, and where its pictures go.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

@Test func aWalkReadsItsStepsInOrder() throws {
    let text = """
        {"steps": [{"open": "jobs"}, {"start_chat": "Plan the made-up trip"},
                   {"open": {"chat": {"session": "ses_made_up"}}}]}
        """
    let walk = try JSONDecoder().decode(Walk.self, from: Data(text.utf8))
    #expect(
        walk.steps == [
            .open(.jobs), .startChat("Plan the made-up trip"),
            .open(.chat(SessionId(rawValue: "ses_made_up"))),
        ])
    #expect(throws: (any Error).self) {
        try JSONDecoder().decode(Walk.self, from: Data(#"{"steps": [{"look": "home"}]}"#.utf8))
    }
}

@Test func onlyTheWalkArgumentStartsAWalk() {
    #expect(
        trialLaunch(["/made-up/Trial", "--walk", "/made-up/Walks/home.json"])
            == .walk(path: "/made-up/Walks/home.json"))
    #expect(trialLaunch(["/made-up/Trial", "--walk"]) == .trialCopy)
}

@Test func aWalksPicturesAreNumberedAndGoIntoTheBuildFolder() {
    #expect(walkPictureName(number: 2, route: .home) == "02-home.png")
    #expect(walkPictureName(number: 12, route: .jobs) == "12-jobs.png")
    #expect(
        walkPicturesFolder(walkFile: URL(fileURLWithPath: "/made-up/mac/Walks/home.json")).path
            == "/made-up/mac/build/live")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWalkOpensRoutesAndStartsChats() async throws {
    let started = SessionStartReturns(
        session: MadeUp.session("ses_made_up_new"), message: ItemId(rawValue: "itm_made_up"),
        kept: false, atPos: 1)
    let text = """
        {"screen": "Main", "route": "home", "now": "2026-12-09T14:15:04Z",
         "source": "main", "watcher": "serving",
         "hello": \(encodedText(MadeUp.hello(["link", "sessions"]))),
         "records": {"status": \(encodedText(MadeUp.status("serving")))},
         "acts": [{"method": "session.start", "answer": {"result": \(encodedText(started))}}],
         "app": {"width": 1440, "height": 900}}
        """
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(text.utf8))
    let shell = TrialShell(fixture: fixture, clock: HandClock(startingAt: fixture.now.date))
    await shell.open(socket: "/made-up/fixture.sock")
    await shell.walk(.open(.jobs))
    #expect(shell.navigation.current == .jobs)
    await shell.walk(.startChat("Plan the made-up trip"))
    #expect(shell.navigation.current == .chat(SessionId(rawValue: "ses_made_up_new")))
}

private func encodedText(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}
