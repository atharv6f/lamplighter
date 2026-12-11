// The checks every fixture must pass, for the fixture tests: each names a
// known screen or a state no screen draws, and each screen a line names has
// one.

import Core

/// The states no screen of the canvas draws. Each has a fixture of its own,
/// named for it.
public let undrawnStates: Set<String> = [
    "needs_newer", "empty_list", "loading", "read_failed", "act_refused", "act_not_confirmed",
    "cannot_talk", "reconnecting", "catching_up", "state_not_known", "challenge_card",
]

/// Whether a fixture's screen is one the app knows: a row of the table of
/// screens, or a state no screen draws.
public func isKnownScreen(_ name: String, screens: [ScreenRow] = screenRows) -> Bool {
    undrawnStates.contains(name) || screens.contains { $0.name == name }
}

/// The screens the lines name that have no fixture, in the order of the
/// lines.
public func screensWithoutFixtures(_ lines: RouteLines, fixtures: Set<String>) -> [String] {
    let named = lines.routes.flatMap(\.screens) + lines.parts.flatMap(\.screens)
    return named.filter { !fixtures.contains($0) }
}
