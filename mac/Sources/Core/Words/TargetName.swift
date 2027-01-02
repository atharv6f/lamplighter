// What a call touched, by its name. The service says what the tools for jobs
// and skills touch with the kind before the name, "job:morning-list", which a
// person reads as a code.

import LinkRecords

/// What stands before the name in a job tool's target, and in a skill tool's.
private let jobMark = "job:"
private let skillMark = "skill:"

private let jobTools: Set = [
    "look_at_jobs", "propose_job", "change_job", "run_job", "offer_from_now_on",
]
private let skillTools: Set = ["propose_skill", "change_skill"]

/// The target of a call of the tool, a job as its pages name it and a skill by
/// its name. Any other target stays as it is: a file may be named like one.
func nameOfTarget(_ target: MarkedText, of tool: String) -> MarkedText {
    if skillTools.contains(tool), target.text.hasPrefix(skillMark) {
        return dropping(skillMark.unicodeScalars.count, of: target)
    }
    guard jobTools.contains(tool), target.text.hasPrefix(jobMark) else { return target }
    let id = dropping(jobMark.unicodeScalars.count, of: target)
    // An id in words would move the places of characters that can't be seen.
    guard id.unseen.isEmpty else { return id }
    return MarkedText(
        text: ToolNames.readable(id.text), source: id.source, unseen: [], cut: id.cut)
}

/// The text without its first `count` characters. The places of its unseen
/// characters are counted from the start, so they move with it.
func dropping(_ count: Int, of text: MarkedText) -> MarkedText {
    MarkedText(
        text: String(text.text.unicodeScalars.dropFirst(count)), source: text.source,
        unseen: text.unseen.filter { $0.start >= count }
            .map { Unseen(start: $0.start - count, end: $0.end - count, name: $0.name) },
        cut: text.cut)
}
