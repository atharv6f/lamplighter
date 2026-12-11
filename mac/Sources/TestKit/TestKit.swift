// TestKit: what tests and the trial app stand in for the outside with. A replay
// of a recorded conversation, a scripted link that answers from a fixture, the
// fixtures' loader, and a fake for each port. The app "Lamplighter" never links
// it.

/// A text that only an app holding TestKit carries. The trial app writes it to
/// its log when it starts, so the check on the built apps finds it there, and
/// fails if it finds it in the owner's app.
public let testKitMarker: StaticString = "Lamplighter Trial started, holding TestKit's made-up data"
