// What the owner presses on the page of deleted things: "Bring back" on each
// row. Each row has its own act, so a press on one never stands for another.

import LinkRecords
import Observation

/// Which deletion a row stands for. The moment is part of it: a thing brought
/// back and deleted again is another row.
public struct DeletedKey: Sendable, Hashable {
    let kind: DeletedKind
    let id: String
    let at: Time

    init(_ thing: DeletedThing) {
        kind = thing.thingKind
        id = thing.id
        at = thing.deletedAt
    }
}

/// The act that brings one thing back.
public typealias BringBackControl = ActControl<DeletedBringBackParams, DeletedBringBackReturns>

/// The page's presses, kept while the page is open.
@MainActor @Observable public final class DeletedPresses {
    @ObservationIgnored private let acts: ActRunner?
    private var pressed: [DeletedKey: Pressed] = [:]

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        self.acts = acts
    }

    /// The owner pressed "Bring back" on a row. Returns once the act has its
    /// answer, or none.
    public func bringBack(_ thing: DeletedThing) async {
        let key = DeletedKey(thing)
        guard let control = control(of: key) ?? acts?.control(for: Calls.deletedBringBack) else {
            return
        }
        pressed[key] = Pressed(thing: thing, control: control)
        await control.press(DeletedBringBackParams(thingKind: thing.thingKind, id: thing.id))
    }

    /// The act of a row. None until its first press.
    public func control(of key: DeletedKey) -> BringBackControl? { pressed[key]?.control }

    /// The things that came back while the page was open.
    var broughtBack: [DeletedThing] {
        pressed.values.filter { $0.control.state == .done }.map(\.thing)
    }

    /// The owner left the page.
    public func leave() {
        for each in pressed.values { each.control.leave() }
    }

    private struct Pressed {
        let thing: DeletedThing
        let control: BringBackControl
    }
}
