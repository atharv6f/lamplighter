// The fixture format: each part read from JSON, the forms of a route and of
// the watcher's state, and the records put straight into a store.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private let hello = LinkHelloReturns(
    protocol: 1, minor: 0, role: .service, capabilities: ["link", "watch", "sessions"],
    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")

/// A fixture's text, with the parts given laid over a small one.
private func fixtureText(
    route: String = #""home""#, watcher: String = #""serving""#, records: String = "{}",
    more: String = ""
) -> String {
    """
    {"screen": "Main", "route": \(route), "now": "2026-12-09T14:15:04Z", "source": "main",
     "watcher": \(watcher), "hello": \(json(hello)), "records": \(records),
     \(more) "app": {"width": 1440, "height": 1012}}
    """
}

private func read(_ text: String) throws -> Fixture {
    try JSONDecoder().decode(Fixture.self, from: Data(text.utf8))
}

@Test func aSmallFixtureReadsWithItsListsEmpty() throws {
    let fixture = try read(fixtureText())
    #expect(fixture.screen == "Main")
    #expect(fixture.route.route == .home)
    #expect(fixture.source == .main)
    #expect(fixture.watcher.state == .serving)
    #expect(fixture.hello == hello)
    #expect(fixture.reads.isEmpty && fixture.acts.isEmpty && fixture.steps.isEmpty)
    #expect(fixture.local.isEmpty)
    #expect(fixture.secondSource == nil)
    #expect(fixture.app.width == 1440 && fixture.app.height == 1012)
    #expect(fixture.records.status == nil && fixture.records.sessions.isEmpty)
}

@Test func aRouteIsItsNameWithWhatItShows() throws {
    let routes: [(String, Route)] = [
        (#""jobs""#, .jobs),
        (#"{"chat": {"session": "s1"}}"#, .chat(SessionId(rawValue: "s1"))),
        (
            #"{"runStep": {"session": "s1", "run": "r1", "item": "i1"}}"#,
            .runStep(SessionId(rawValue: "s1"), RunId(rawValue: "r1"), ItemId(rawValue: "i1"))
        ),
        (#"{"connector": {"server": "made-up"}}"#, .connector(server: "made-up")),
        (#"{"addAccount": {"service": "made-up"}}"#, .addAccount(service: "made-up")),
        (#"{"addAccount": {}}"#, .addAccount(service: nil)),
        (#"{"settings": {"page": "signedConfirmation"}}"#, .settings(.signedConfirmation)),
        (#"{"setUp": {"page": "welcome"}}"#, .setUp(.welcome)),
        (#"{"tour": {"page": "jobs"}}"#, .tour(.jobs)),
    ]
    for (text, route) in routes {
        #expect(try read(fixtureText(route: text)).route.route == route, "\(text)")
    }
}

@Test func aRouteThatIsNotWholeDoesNotRead() {
    for text in [
        #""nowhere""#, #"{"chat": {}}"#, #"{"settings": {"page": "nowhere"}}"#,
        #"{"chat": {"session": "s1"}, "jobs": {}}"#,
    ] {
        #expect(throws: DecodingError.self, "\(text)") { try read(fixtureText(route: text)) }
    }
}

@Test func theWatchersStateIsAWordOrAWordWithItsValue() throws {
    let states: [(String, WatcherState, Bool)] = [
        (#""serving""#, .serving, true),
        (#""catching_up""#, .catchingUp, false),
        (#""never_ran""#, .notSetUp(.neverRan), false),
        (#""no_answers""#, .cannotTalk(.noAnswers), false),
        (
            #"{"not_running": {"since": "2026-12-09T14:00:00Z"}}"#,
            .notRunning(since: Time(Date(timeIntervalSince1970: 1_796_824_800))), false
        ),
        (#"{"not_known": "napping"}"#, .notKnown(ServiceState(rawValue: "napping")), true),
        (#"{"wrong_role": "reader"}"#, .cannotTalk(.wrongRole(.reader)), false),
    ]
    for (text, state, caughtUp) in states {
        let watcher = try read(fixtureText(watcher: text)).watcher
        #expect(watcher.state == state, "\(text)")
        #expect(watcher.caughtUp == caughtUp, "\(text)")
    }
    #expect(throws: DecodingError.self) { try read(fixtureText(watcher: #""napping""#)) }
}

@Test func theAnswersOfReadsAndActsRead() throws {
    let more = """
        "reads": [
          {"method": "job.list", "answer": "never"},
          {"method": "session.get", "params": {"session": "s1"},
           "answer": {"error": {"kind": "invalid_input", "effect": "none", "reason": "not_found",
                      "message": {"text": "made-up", "source": "harness", "unseen": [],
                                  "cut": false}}}}
        ],
        "acts": [
          {"method": "session.rename", "answer": {"result": {"at_pos": 4}},
           "then": [{"method": "watch.caught_up", "params": {"pos": 4}}]}
        ],
        "steps": [{"step": "secret_put", "result": {"ok": true}}],
        "local": {"typed": "made-up words"},
        """
    let fixture = try read(fixtureText(more: more))
    guard case .never = fixture.reads[0].answer, fixture.reads[0].params == nil else {
        Issue.record("A read that never answers")
        return
    }
    guard case .refused(let refusal) = fixture.reads[1].answer else {
        Issue.record("A refused read")
        return
    }
    #expect(refusal.reason == "not_found")
    #expect(fixture.reads[1].params == ["session": .string("s1")])
    guard case .result(let result) = fixture.acts[0].answer else {
        Issue.record("An act's result")
        return
    }
    #expect(result == .object(["at_pos": .int(4)]))
    #expect(fixture.acts[0].then.map(\.method) == ["watch.caught_up"])
    #expect(fixture.steps.map(\.step) == ["secret_put"])
    #expect(fixture.local == ["typed": .string("made-up words")])
}

@MainActor @Test func theRecordsGoStraightIntoAStore() throws {
    let session = MadeUp.session("s1", question: "q1")
    let records = """
        {"status": \(json(MadeUp.status("serving"))),
         "sessions": [\(json(session))],
         "runs": [\(json(MadeUp.run("r1", session: "s1")))],
         "questions": [\(json(MadeUp.question("q1", session: "s1")))],
         "notices": [\(json(MadeUp.notice("n1")))],
         "keys": [\(json(MadeUp.key("k1")))],
         "timelines": {"s1": [\(json(MadeUp.messageItem("m1", second: 1)))]}}
        """
    let fixture = try read(fixtureText(records: records))
    let store = fixture.filledStore()
    #expect(store.facts?.hello == hello)
    #expect(store.status?.state == .serving)
    #expect(store.sessions[SessionId(rawValue: "s1")] == session)
    #expect(store.runs.keys.map(\.rawValue) == ["r1"])
    #expect(store.openQuestions.keys.map(\.rawValue) == ["q1"])
    #expect(store.notices.keys.map(\.rawValue) == ["n1"])
    #expect(store.enrolledKeys?.map(\.id) == ["k1"])
    #expect(store.timelines[SessionId(rawValue: "s1")]?.items.count == 1)
    #expect(store.caughtUp)
}

@MainActor @Test func aStoreIsCaughtUpOnlyWhenTheWatcherSaysSo() throws {
    let fixture = try read(fixtureText(watcher: #""reconnecting""#))
    let store = fixture.filledStore()
    #expect(store.caughtUp == false)
    #expect(store.status == nil)
    #expect(store.enrolledKeys == nil)
}

@Test func anAnswerIsAResultARefusalOrNever() {
    let more = #""reads": [{"method": "job.list", "answer": "later"}],"#
    #expect(throws: DecodingError.self) { try read(fixtureText(more: more)) }
}
