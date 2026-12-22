// The step a run waits at while "Keep all work on this Mac" is on, in the
// app's own words for the tool, so the chat says why it stands still.

import LinkRecords
import Words

/// The line of what a held run wants to do, "Fetch a web page" then the
/// page, from the words the service saved: the tool's name, a space, then
/// what the call would touch.
func heldLine(_ held: HeldWork) -> StepLine {
    let scalars = held.wants.text.unicodeScalars
    let space = scalars.firstIndex(of: " ") ?? scalars.endIndex
    let tool = String(scalars[..<space])
    let lead: StepName =
        switch ToolNames.name(tool) {
        case .words(let words): .words(words)
        case .named(let name): .tool(name)
        }
    let target = dropping(scalars.distance(from: scalars.startIndex, to: space) + 1, of: held.wants)
    return StepLine(lead: lead, target: target.text.isEmpty ? nil : touched(target, by: tool))
}

/// The text without its first `count` characters. The places of its unseen
/// characters are counted from the start, so they move with it.
private func dropping(_ count: Int, of text: MarkedText) -> MarkedText {
    MarkedText(
        text: String(text.text.unicodeScalars.dropFirst(count)), source: text.source,
        unseen: text.unseen.filter { $0.start >= count }
            .map { Unseen(start: $0.start - count, end: $0.end - count, name: $0.name) },
        cut: text.cut)
}
