// The checks every area's lines must pass, for the tests that read the
// lines: each screen named by one line at most, every name and capability
// known, and every capability a screen's calls need covered by the lines of
// its route.

import Core
import LinkRecords

/// What is wrong with the lines, each as a sentence naming the screen or
/// the line; empty when nothing is.
///
/// A screen may be named by one line at most. Each capability of the
/// screen's calls must be in the needs of the line that names it, of a route
/// line of its route, or of another part line of that route.
public func routeLineProblems(_ lines: RouteLines, screens: [ScreenRow] = screenRows) -> [String] {
    let known = Dictionary(uniqueKeysWithValues: screens.map { ($0.name, $0) })
    var problems: [String] = []
    var named: [String: Int] = [:]
    for (route, screen) in namings(lines) {
        named[screen, default: 0] += 1
        guard let row = known[screen] else {
            problems.append("\(screen) is not a screen")
            continue
        }
        let covered = needsOf(route, in: lines)
        for capability in Set(row.calls.compactMap(capabilityOfCall)).subtracting(covered).sorted()
        {
            problems.append("\(screen) calls into \(capability), which no line of \(route) needs")
        }
    }
    for (screen, count) in named.sorted(by: { $0.key < $1.key }) where count > 1 {
        problems.append("\(screen) is named by \(count) lines")
    }
    let capabilities = Set(capabilityRows.map(\.name))
    let used = lines.routes.flatMap(\.needs) + lines.parts.map(\.needs)
    for unknown in Set(used).subtracting(capabilities).sorted() {
        problems.append("\(unknown) is not a capability")
    }
    return problems
}

/// Each screen a line names, with the line's route.
private func namings(_ lines: RouteLines) -> [(RouteName, String)] {
    lines.routes.flatMap { line in line.screens.map { (line.route, $0) } }
        + lines.parts.flatMap { line in line.screens.map { (line.into, $0) } }
}

/// The needs of every line of the route.
private func needsOf(_ route: RouteName, in lines: RouteLines) -> Set<String> {
    let routeNeeds = lines.routes.filter { $0.route == route }.flatMap(\.needs)
    let partNeeds = lines.parts.filter { $0.into == route }.map(\.needs)
    return Set(routeNeeds + partNeeds)
}

private func capabilityOfCall(_ name: String) -> String? {
    Calls.all.first { $0.name == name }?.capability
}
