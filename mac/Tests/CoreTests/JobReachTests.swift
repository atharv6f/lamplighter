// The one sentence that says what a job reads and what it asks before doing, for
// a job that is set up and for one a chat proposes.

import LinkRecords
import Testing

@testable import Core

/// What the yes to a job covers in its runs.
private let agreed = " It can change files and run commands in the work folder without asking."

private func reaches(_ fields: [String: Json]) -> [String] {
    let job = JobsMadeUp.job("post", fields)
    return [jobReaches(job, accounts: []), jobWillReach(job, accounts: [])].map { jobsLineText($0) }
}

private func tools(_ names: String...) -> [String: Json] {
    ["connector_tools": .array(names.map(Json.string))]
}

@Test func aJobThatOnlyReadsItsAccountsOnlyWritesToYou() {
    #expect(
        reaches([:]) == [
            "It reads files on this Mac and the web, and only writes to you."
                + agreed,
            "It'll read files on this Mac and the web, and only write to you."
                + agreed,
        ])
    #expect(
        reaches(tools("gmail__get_message", "gmail__search_threads", "calendar__list_events")) == [
            "It reads Gmail, Google Calendar, files on this Mac and the web, and only writes to you."
                + agreed,
            "It'll read Gmail, Google Calendar, files on this Mac and the web, and only write to you."
                + agreed,
        ])
}

@Test func aJobWithAToolThatChangesAnAccountAsksBeforeItSends() {
    #expect(
        reaches(tools("gmail__get_message", "gmail__create_draft")) == [
            "It uses Gmail, files on this Mac and the web, and asks before it sends anything."
                + agreed,
            "It'll use Gmail, files on this Mac and the web, and ask before it sends anything."
                + agreed,
        ])
    // A tool this app doesn't know may change something.
    #expect(
        reaches(tools("gmail__made_up")).first
            == "It uses Gmail, files on this Mac and the web, and asks before it sends anything."
            + agreed)
}

@Test func aJobThatSendsByItselfSaysWhere() {
    func place(_ name: String) -> Json {
        .object([
            "tool": .string("slack__send_message"), "to": .string("C-" + name),
            "name": .string(name), "most": .int(1),
        ])
    }
    let toTwo = tools("slack__send_message").merging(
        ["sends": .array([place("#garden"), place("#kitchen")])]) { $1 }
    #expect(
        reaches(toTwo) == [
            "It uses Slack, files on this Mac and the web. It sends to #garden and #kitchen by"
                + " itself, and asks before it sends anything else."
                + agreed,
            "It'll use Slack, files on this Mac and the web. It'll send to #garden and #kitchen by"
                + " itself, and ask before it sends anything else."
                + agreed,
        ])
    #expect(
        reaches(toTwo.merging(["repo": .string("made-up/garden")]) { $1 }) == [
            "It works in a copy of made-up/garden. It sends to #garden and #kitchen by itself,"
                + " and asks before it pushes.",
            "It'll work in a copy of made-up/garden. It'll send to #garden and #kitchen by itself,"
                + " and ask before it pushes.",
        ])
}

@Test func aJobThatMayOnlyReadSaysThatItCantChangeAnything() {
    #expect(
        reaches(["mode": .string("read_only")]) == [
            "It reads files on this Mac and the web, and can't change anything.",
            "It'll read files on this Mac and the web, and can't change anything.",
        ])
}

@Test func aJobOnARepositoryWorksInACopyOfIt() {
    #expect(
        reaches(["repo": .string("made-up/garden")]) == [
            "It works in a copy of made-up/garden, and asks before it pushes.",
            "It'll work in a copy of made-up/garden, and ask before it pushes.",
        ])
}
