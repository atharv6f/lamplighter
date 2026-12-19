// Three port values could do harm if any code could fill them in: a
// `Command` starts a program, and a `TraceAddress` or a `WebAddress` opens
// the browser. Each may be built
// in one file only, and this test reads the source to hold that.

import Testing

/// For each closed type, the patterns of building one that the test looks for,
/// and the files that may. The labelled `.init(` forms catch a build whose type
/// is left to the compiler to work out, and an extension could add a builder.
private let closedTypes: [(name: String, builds: [String], allowed: Set<String>)] = [
    (
        "Command",
        [#"\bCommand(\.init)?\("#, #"\.init\(program:"#, #"\bextension Command\b"#],
        ["Core/Steps/StepRunner.swift"]
    ),
    (
        "TraceAddress",
        [#"\bTraceAddress(\.init)?\("#, #"\.init\(port:"#, #"\bextension TraceAddress\b"#],
        // The checks build one to hand to an opener; they are never part of an
        // app.
        ["Core/Outside/TraceAddressCheck.swift", "PortChecks/OpenerChecks.swift"]
    ),
    (
        "WebAddress",
        [#"\bWebAddress(\.init)?\("#, #"\.init\(text:.*host:"#, #"\bextension WebAddress\b"#],
        ["Core/Outside/WebAddressCheck.swift", "PortChecks/OpenerChecks.swift"]
    ),
]

/// The files under `Sources` that build the type, other than its own port's.
private func filesBuilding(_ builds: [String], portFile: String) throws -> Set<String> {
    let patterns = try builds.map { try Regex($0) }
    var found: Set<String> = []
    for target in try targetFolders() {
        for file in swiftFiles(of: target) where file != portFile {
            let text = try source(of: file)
            if patterns.contains(where: { text.contains($0) }) {
                found.insert(file)
            }
        }
    }
    return found
}

@Test func eachClosedTypeIsBuiltOnlyWhereItMayBe() throws {
    let portFiles = [
        "Command": "Ports/CommandRunner.swift", "TraceAddress": "Ports/Opener.swift",
        "WebAddress": "Ports/Opener.swift",
    ]
    for closed in closedTypes {
        let portFile = try #require(portFiles[closed.name])
        #expect(
            try filesBuilding(closed.builds, portFile: portFile) == closed.allowed,
            "\(closed.name)")
    }
}
