// A route as a fixture writes it: the name alone, or the name with the
// fields of what it shows, a field the route may go without left out.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func route(_ json: String) throws -> Route {
    try JSONDecoder().decode(FixtureRoute.self, from: Data(json.utf8)).route
}

@Test func aRouteReadsWhatItShowsFromItsFields() throws {
    let session = SessionId(rawValue: "made-up-session")
    let run = RunId(rawValue: "made-up-run")
    #expect(
        try route(#"{"runDetails": {"session": "made-up-session", "run": "made-up-run"}}"#)
            == .runDetails(session, run))
    #expect(
        try route(#"{"artifact": {"session": "made-up-session", "artifact": "a-00000000000a"}}"#)
            == .artifact(session, ArtifactId(rawValue: "a-00000000000a")))
    #expect(
        try route(#"{"candidate": {"candidate": "made-up-config"}}"#)
            == .candidate(ConfigId(rawValue: "made-up-config")))
    #expect(
        try route(#"{"rerun": {"run": "made-up-run", "step": "4"}}"#) == .rerun(run, step: 4))
    #expect(try route(#""keepHere""#) == .keepHere)
    #expect(try route(#""leaveSafeMode""#) == .leaveSafeMode)
}

@Test func aFieldTheRouteMayGoWithoutIsLeftOut() throws {
    let first = RunId(rawValue: "made-up-first")
    let second = RunId(rawValue: "made-up-second")
    #expect(try route(#""jobForm""#) == .jobForm(draft: nil))
    #expect(
        try route(#"{"jobForm": {"draft": "made-up-draft"}}"#) == .jobForm(draft: "made-up-draft"))
    #expect(try route(#""recordCompare""#) == .recordCompare(first: nil, second: nil))
    #expect(
        try route(#"{"recordCompare": {"first": "made-up-first", "second": "made-up-second"}}"#)
            == .recordCompare(first: first, second: second))
}

@Test func theSecretsFormIsASettingsPageThatMayNameItsSecret() throws {
    #expect(try route(#"{"settings": {"page": "secrets"}}"#) == .settings(.secrets))
    #expect(
        try route(#"{"settings": {"page": "secretAdd"}}"#) == .settings(.secretAdd(name: nil)))
    #expect(
        try route(#"{"settings": {"page": "secretAdd", "name": "anthropic"}}"#)
            == .settings(.secretAdd(name: "anthropic")))
    #expect(throws: DecodingError.self) { try route(#"{"settings": {"page": "nowhere"}}"#) }
    // A page's own route name is not a second way to write it.
    #expect(throws: DecodingError.self) { try route(#""settingsSecrets""#) }
}

@Test func theRuleTriedIsWrittenAsTheLinkWritesARule() throws {
    #expect(try route(#"{"settings": {"page": "ruleTry"}}"#) == .settings(.ruleTry(nil)))
    let written =
        #"{"settings": {"page": "ruleTry", "rule": "#
        + #"{"id": "made-up-rule", "decision": "allow", "command": ["git", "log"], "shipped": false}}}"#
    let rule = Rule(id: "made-up-rule", decision: .allow, command: ["git", "log"], shipped: false)
    #expect(try route(written) == .settings(.ruleTry(SettingsRuleTried(offered: rule))))
    // A rule that names nothing to match is not one the page can try.
    #expect(throws: DecodingError.self) {
        try route(
            #"{"settings": {"page": "ruleTry", "rule": {"id": "x", "decision": "ask", "shipped": false}}}"#
        )
    }
}

@Test func aStepIsANumberFromOne() {
    for step in ["0", "two", "-1"] {
        #expect(throws: DecodingError.self) {
            try route(#"{"rerun": {"run": "made-up-run", "step": "\#(step)"}}"#)
        }
    }
    #expect(throws: DecodingError.self) { try route(#"{"rerun": {"run": "made-up-run"}}"#) }
}
