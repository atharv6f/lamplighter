// What a call touched, named as a person would: a job and a skill by their
// names, and everything else as the service gives it.

import LinkRecords
import Testing

@testable import Core

private func text(_ text: String, unseenAt place: Int? = nil) -> MarkedText {
    MarkedText(
        text: text, source: .model,
        unseen: place.map { [Unseen(start: $0, end: $0 + 1, name: "ZERO WIDTH SPACE")] } ?? [],
        cut: false)
}

@Test(
    arguments: [
        ("change_job", "job:morning-list", "Morning list"),
        ("propose_job", "job:tea-notes", "Tea notes"),
        ("change_skill", "skill:short-letters", "short-letters"),
        // A file may begin like one.
        ("edit_file", "job:notes.txt", "job:notes.txt"),
        ("look_at_jobs", "jobs", "jobs"),
    ])
func aJobAndASkillAreNamed(_ tool: String, _ target: String, _ name: String) {
    #expect(nameOfTarget(text(target), of: tool) == text(name))
    #expect(touched(text(target), by: tool) == text(name))
}

@Test func aCharacterThatCantBeSeenStaysMarkedWhereItIs() {
    let target = text("job:tea\u{200B}-notes", unseenAt: 7)
    #expect(
        nameOfTarget(target, of: "change_job") == text("tea\u{200B}-notes", unseenAt: 3))
}
