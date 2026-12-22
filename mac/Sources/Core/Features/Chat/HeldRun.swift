// What a run waits for while "Keep all work on this Mac" is on, in the
// app's own words for the tool, so the chat says why it stands still.

import LinkRecords
import Words

/// A run that waits because all work is kept on this Mac. It is held, never
/// failed, and goes on once the owner turns that off.
public struct HeldRun: Sendable, Equatable {
    /// What it wants to do: "Fetch a web page".
    public let wants: StepName
    /// What it would touch, where that says something.
    public let target: MarkedText?
}

/// The held run, from the words the service saved: the tool's name, a
/// space, then what the call would touch.
func heldRun(_ held: HeldWork) -> HeldRun {
    let text = held.wants
    let scalars = Array(text.text.unicodeScalars)
    let space = scalars.firstIndex(of: " ") ?? scalars.count
    func words(_ part: ArraySlice<Unicode.Scalar>) -> String {
        var view = String.UnicodeScalarView()
        view.append(contentsOf: part)
        return String(view)
    }
    let tool = words(scalars[..<space])
    let start = min(space + 1, scalars.count)
    let rest = MarkedText(
        text: words(scalars[start...]), source: text.source,
        unseen: text.unseen.filter { $0.end > start }
            .map {
                Unseen(start: max($0.start, start) - start, end: $0.end - start, name: $0.name)
            },
        cut: text.cut)
    let name: StepName =
        switch ToolNames.name(tool) {
        case .words(let words): .words(words)
        case .named(let name): .tool(name)
        }
    return HeldRun(wants: name, target: rest.text.isEmpty ? nil : touched(rest, by: tool))
}
