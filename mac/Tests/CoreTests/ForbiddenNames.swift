// The list of things the app's source may not hold outside the one file
// allowed to use each: starting programs, the network, opening outside the
// app, the defaults, writing files, loading from an address, and reading the
// launch arguments or the environment in the owner's app. The test reads
// every Swift file of the package's targets and of both apps.

import Foundation
import Testing

/// One forbidden name: how to find it, and the files allowed to hold it,
/// as paths from the package's folder.
private struct Forbidden {
    let name: String
    let pattern: String
    let allowedIn: Set<String>
}

/// A name written as code: not part of a longer name, and not a member
/// such as `.system(` on a font.
private func bare(_ name: String) -> String {
    "(?<![A-Za-z0-9_.])" + NSRegularExpression.escapedPattern(for: name)
}

/// A whole word.
private func word(_ name: String) -> String {
    "\\b" + NSRegularExpression.escapedPattern(for: name) + "\\b"
}

private let processRunner = "Sources/MacAdapters/ProcessRunner.swift"
private let opener = "Sources/MacAdapters/WorkspaceOpener.swift"
private let keptVersion = "Sources/MacAdapters/KeptVersionOnDisk.swift"
private let appPlace = "Sources/MacAdapters/AppPlaceOnDisk.swift"
private let fileWriters: Set<String> = [
    "Sources/MacAdapters/DiskCopies.swift", "Sources/MacAdapters/DiskFacts.swift",
    "Sources/MacAdapters/EnclaveKey.swift", "Sources/MacAdapters/OpenedDocuments.swift",
    // The Mac prints a PDF only into a file. It is read and deleted at once.
    "Sources/Screens/Artifacts/PaperFile.swift",
    // The Mac's share menu and its email app take a file, and not its bytes.
    "Sources/Screens/Artifacts/ShareOut.swift",
    "TrialApp/Walker.swift", "TrialApp/FrameTimesProbe.swift",
    // The trial app's recording of the trial copy's lines, with --record.
    "Sources/TestKit/RecordingTransport.swift",
    // The trial app's count of presses, with --press-count.
    "TrialApp/PressCountProbe.swift",
    // The last version that worked is a copy of the app, and going back puts it in place.
    keptVersion,
    // The app copies itself into Applications, and leaves for the Trash.
    appPlace,
    // The small app for Pages writes its answer into the file it is given.
    "PagesApp/PagesApp.swift",
    // Writes a file only where the owner says, in the Mac's save panel.
    "Sources/Screens/Artifacts/SavePanel.swift",
]

private let onlyIn: [Forbidden] =
    [
        Forbidden(name: "Process", pattern: word("Process"), allowedIn: [processRunner]),
        Forbidden(name: "posix_spawn", pattern: word("posix_spawn"), allowedIn: [processRunner]),
        Forbidden(
            name: "the Network framework", pattern: "import\\s+Network\\b",
            allowedIn: ["Sources/MacAdapters/SocketTransport.swift"]),
        Forbidden(
            name: "NSWorkspace", pattern: word("NSWorkspace"),
            allowedIn: [
                opener, "Sources/MacAdapters/WorkspaceEvents.swift",
                "Sources/MacAdapters/WorkspaceIcons.swift",
                "Sources/MacAdapters/OpenedDocuments.swift", appPlace,
                "Sources/MacAdapters/AppCopies.swift",
            ]),
        Forbidden(
            name: "openURL", pattern: word("openURL"),
            allowedIn: [opener, "Sources/Screens/Shell/DeadLinks.swift"]),
        // An artifact's page needs an address of its own that names no place.
        Forbidden(
            name: "URL(string:", pattern: bare("URL(string:"),
            allowedIn: [opener, "Sources/Core/Features/Artifacts/WalledText.swift"]),
        // A web page could reach the network. Four are made, and none may
        // load anything: the hidden page a reply's diagram is drawn in, an
        // artifact's page, the hidden page that checks its walls, and the
        // hidden one that is printed as a PDF.
        Forbidden(
            name: "WKWebView", pattern: word("WKWebView"),
            allowedIn: [
                "Sources/Screens/Text/DiagramRenderer.swift",
                "Sources/Screens/Artifacts/PageScripts.swift",
                "Sources/Screens/Artifacts/PageWalls.swift",
                "Sources/Screens/Artifacts/PaperFile.swift",
                "Sources/Screens/Artifacts/WalledPage.swift",
            ]),
        // The small app for Pages has one script of its own, and takes none.
        Forbidden(
            name: "NSAppleScript", pattern: word("NSAppleScript"),
            allowedIn: ["PagesApp/PagesApp.swift"]),
        Forbidden(
            name: "UserDefaults", pattern: word("UserDefaults"),
            allowedIn: [
                "Sources/MacAdapters/DefaultsSettings.swift",
                // Which version gave macOS the service is no choice of the owner's.
                "Sources/MacAdapters/AgentInApp.swift",
            ]),
        Forbidden(
            name: "@AppStorage", pattern: "@AppStorage\\b",
            allowedIn: ["Sources/MacAdapters/DefaultsSettings.swift"]),
    ]
    + ["write(to", "createFile", "createDirectory", "moveItem", "copyItem", "removeItem"].map {
        Forbidden(
            name: $0, pattern: "\\b" + NSRegularExpression.escapedPattern(for: $0),
            allowedIn: fileWriters)
    } + [
        Forbidden(
            name: "FileHandle(forWriting", pattern: bare("FileHandle(forWriting"),
            allowedIn: fileWriters),
        Forbidden(name: "fopen", pattern: word("fopen"), allowedIn: fileWriters),
    ]

/// The names no file may hold. `try!` would crash with the error's text,
/// which can hold a value from the link; the loaders from an address could
/// reach the network, and so could SwiftUI's own web view and page, which
/// would have none of an artifact's walls.
private let nowhere: [Forbidden] =
    [
        "URLSession", "AsyncImage", "NSUserUnixTask", "WebView", "WebPage",
    ].map { Forbidden(name: $0, pattern: word($0), allowedIn: []) }
    + [
        "Link(", "system(", "popen(", "LocalizedStringKey(", "AttributedString(markdown",
        "NSAttributedString(html", "Data(contentsOf:", "String(contentsOf:", "NSImage(contentsOf:",
    ].map { Forbidden(name: $0, pattern: bare($0), allowedIn: []) }
    + [
        Forbidden(name: "try!", pattern: "\\btry!", allowedIn: []),
        Forbidden(
            name: "a value in the words of a crash",
            pattern:
                "\\b(fatalError|precondition|preconditionFailure|assert|assertionFailure)\\(.*\\\\\\(",
            allowedIn: []),
    ]

/// The names the owner's app may not hold: the launch arguments and the
/// environment. The trial app and `TestKit`, which the owner's app never
/// links, may.
private let notInTheOwnersApp: [Forbidden] = [
    // The small app for Pages is told by two paths where its request and its answer
    // are. It does one thing, which no argument can change. The owner's app knows one
    // argument, which ends it before it opens or reads anything.
    Forbidden(
        name: "CommandLine", pattern: word("CommandLine"),
        allowedIn: ["App/LamplighterApp.swift", "PagesApp/PagesApp.swift"]),
    Forbidden(name: "getenv", pattern: word("getenv"), allowedIn: []),
    Forbidden(
        name: "ProcessInfo's environment or arguments",
        pattern: "ProcessInfo\\b.*\\.(environment|arguments)\\b", allowedIn: []),
]

/// Every Swift file of the targets and both apps, as paths from the package.
private func appSourceFiles() throws -> [String] {
    let targets = try targetFolders().flatMap { swiftFiles(of: $0) }.map { "Sources/" + $0 }
    let apps = ["App", "PagesApp", "RemindersApp", "TrialApp"].flatMap { folder in
        let found =
            FileManager.default.enumerator(
                atPath: packageFolder.appendingPathComponent(folder).path)?.allObjects ?? []
        return found.compactMap { $0 as? String }.filter { $0.hasSuffix(".swift") }
            .map { "\(folder)/\($0)" }
    }
    return (targets + apps).sorted()
}

/// Whether the file is part of the owner's app: not the trial app, and not
/// a target the owner's app never links.
private func isInTheOwnersApp(_ path: String) -> Bool {
    !path.hasPrefix("TrialApp/") && !path.hasPrefix("Sources/TestKit/")
        && !path.hasPrefix("Sources/PortChecks/")
}

/// The file's code: each line with a comment at its end taken off, so a
/// comment may name what the code may not use.
private func code(of path: String) throws -> [String] {
    let text = try String(
        contentsOf: packageFolder.appendingPathComponent(path), encoding: .utf8)
    return text.split(separator: "\n", omittingEmptySubsequences: false).map { line in
        guard let comment = line.range(of: "//"),
            line[..<comment.lowerBound].allSatisfy(\.isWhitespace)
                || line[line.index(before: comment.lowerBound)].isWhitespace
        else { return String(line) }
        return String(line[..<comment.lowerBound])
    }
}

/// Every place a rule is broken, as "file:line: name".
private func breaches(_ rules: [Forbidden], in path: String) throws -> [String] {
    let lines = try code(of: path)
    return try rules.filter { !$0.allowedIn.contains(path) }.flatMap { rule in
        let found = try NSRegularExpression(pattern: rule.pattern)
        return lines.enumerated().compactMap { number, line in
            let whole = NSRange(line.startIndex..., in: line)
            return found.firstMatch(in: line, range: whole) == nil
                ? nil : "\(path):\(number + 1): \(rule.name)"
        }
    }
}

@Test func noFileHoldsANameOutsideTheFilesAllowedToUseIt() throws {
    var found: [String] = []
    for path in try appSourceFiles() {
        found += try breaches(onlyIn + nowhere, in: path)
        if isInTheOwnersApp(path) {
            found += try breaches(notInTheOwnersApp, in: path)
        }
    }
    #expect(found.isEmpty, "\(found.joined(separator: "\n"))")
}

@Test func eachRuleFindsTheNameItLooksFor() throws {
    let samples: [String: String] = [
        "Process": "let task = Process()",
        "WKWebView": "let view = WKWebView(frame: .zero)",
        "WebView": "WebView(url: address)",
        "WebPage": "let page = WebPage()",
        "Link(": "Link(\"Docs\", destination: page)",
        "system(": "system(\"ls\")",
        "Data(contentsOf:": "let data = try Data(contentsOf: file)",
        "try!": "let value = try! decode()",
        "a value in the words of a crash": #"fatalError("No \(name)")"#,
        "write(to": "try data.write(to: file)",
        "CommandLine": "let words = CommandLine.arguments",
        "ProcessInfo's environment or arguments": "ProcessInfo.processInfo.environment[\"HOME\"]",
    ]
    for rule in onlyIn + nowhere + notInTheOwnersApp {
        guard let sample = samples[rule.name] else { continue }
        let found = try NSRegularExpression(pattern: rule.pattern)
        #expect(
            found.firstMatch(in: sample, range: NSRange(sample.startIndex..., in: sample)) != nil,
            "\(rule.name)")
    }
    let notCode = [
        "TextLink(words)", ".system(size: 12)", "ProcessRunner()", "func webView()",
        "WebPageOpener()",
    ]
    for line in notCode {
        let hits = try (onlyIn + nowhere).filter {
            try NSRegularExpression(pattern: $0.pattern)
                .firstMatch(in: line, range: NSRange(line.startIndex..., in: line)) != nil
        }
        #expect(hits.isEmpty, "\(line): \(hits.map(\.name))")
    }
}
