// The import rule, read from the source: each target imports only the
// targets and frameworks the app's design allows it. The manifest already
// refuses an import of a target it did not name. This test also covers what
// the manifest cannot: the Apple frameworks, and a target reached only
// through another one.

import Foundation
import Testing

/// What each target may import. `Words` may import nothing: it holds the one
/// type for a text the app wrote, and needs only the standard library.
private let allowedImports: [String: Set<String>] = [
    "LinkRecords": ["Foundation"],
    "Ports": ["Foundation"],
    "Words": [],
    // The small app for Reminders and what it does, apart from the rest.
    "ReminderDesk": ["Foundation"],
    "Core": ["LinkRecords", "Ports", "Words", "Foundation", "Observation"],
    "TestKit": ["Core", "Ports", "LinkRecords", "Words", "Foundation"],
    "PortChecks": ["Ports", "Foundation", "Testing"],
    // Each adapter adds its own frameworks, in `adapters` below.
    "MacAdapters": ["Ports", "Foundation"],
    // Sparkle puts new versions of the app in, and reaches the owner's app only.
    "AppUpdating": ["Ports", "Foundation", "Sparkle"],
    // CoreText registers the typefaces the app carries: AppKit has no call
    // that loads a typeface from a file.
    "Design": ["Words", "SwiftUI", "AppKit", "CoreText", "Foundation"],
    // ImageIO opens a saved image no larger than it is drawn, and turns a
    // photo in the iPhone's format into a JPEG, neither of which AppKit does.
    // UniformTypeIdentifiers names the kinds of file a drop may bring
    // and the Mac's file panel offers.
    // JavaScriptCore runs the code highlighter the app carries, on the code
    // of a reply only, with nothing to reach. WebKit draws a reply's
    // diagrams in a hidden page that may load nothing, and shows an
    // artifact's page, which may load nothing either. QuickLook opens a
    // chat's file in the Mac's own preview, in a program apart from this one.
    // PDFKit takes the links out of a page saved as a PDF.
    "Screens": [
        "Core", "Design", "LinkRecords", "Words", "SwiftUI", "AppKit", "Observation", "Foundation",
        "ImageIO", "JavaScriptCore", "PDFKit", "QuickLook", "UniformTypeIdentifiers",
        "WebKit",
    ],
]

/// Each file of `MacAdapters`: the adapter it holds, and the Apple frameworks
/// that adapter may import beyond `Ports` and Foundation. A file with no row
/// fails, so a new adapter is added here with its frameworks.
private let adapters: [String: (name: String, frameworks: Set<String>)] = [
    // The ServiceManagement framework gives an agent inside the app to macOS.
    "AgentInApp.swift": ("AgentInApp", ["ServiceManagement"]),
    // AppKit opens a copy in the owner's app. CryptoKit tells whether one changed.
    "OpenedDocuments.swift": ("OpenedDocuments", ["AppKit", "CryptoKit"]),
    // The owner's text size is kept through SwiftUI's own reader of the
    // defaults, so a change from the View menu redraws the window at once.
    "DefaultsSettings.swift": ("DefaultsSettings", ["SwiftUI"]),
    "DiskCopies.swift": ("DiskCopies", []),
    // The system's own calls read a path without following a link, and its
    // access list; Foundation has no call for either.
    "DiskFacts.swift": ("DiskFacts", ["Darwin"]),
    // CryptoKit makes the key in the Secure Enclave and signs with it.
    // LocalAuthentication asks the owner, with Security's access control
    // that names who may use the key. The system's own call reads the home
    // folder from the user's record.
    "EnclaveKey.swift": ("EnclaveKey", ["CryptoKit", "Darwin", "LocalAuthentication", "Security"]),
    // No adapter, but what those that wait on macOS end their wait with. The
    // answer may come on any thread, and Synchronization guards it.
    "FirstAnswer.swift": ("", ["Synchronization"]),
    // AppKit opens another copy of the app.
    "AppCopies.swift": ("", ["AppKit"]),
    // AppKit moves the app to the Trash, and ends one that is in its way.
    "AppPlaceOnDisk.swift": ("AppPlaceOnDisk", ["AppKit"]),
    // Security tells who signed a copy of the app.
    "AppSigner.swift": ("", ["Security"]),
    "KeptVersionOnDisk.swift": ("KeptVersionOnDisk", []),
    "MacAdapters.swift": ("", []),
    // Carbon's table of hot keys gives one key without the permission to
    // watch every key typed. No newer framework has a call for it.
    "OptionSpaceKey.swift": ("OptionSpaceKey", ["Carbon"]),
    // The system's own `posix_spawn` starts a program in a group of its own,
    // which Foundation's `Process` cannot.
    "ProcessRunner.swift": ("ProcessRunner", ["Darwin"]),
    // macOS's list of login items is the ServiceManagement framework's.
    "ServiceLoginItem.swift": ("ServiceLoginItem", ["ServiceManagement"]),
    // The Network framework opens the link's Unix socket.
    "SocketTransport.swift": ("SocketTransport", ["Network"]),
    "SystemClock.swift": ("SystemClock", []),
    "SystemIds.swift": ("SystemIds", []),
    // The Mac's own log, the unified log, is written through the `os` module.
    "SystemLog.swift": ("SystemLog", ["os"]),
    // LocalAuthentication shows the Mac's own prompt, and Security makes the
    // access control that says which proof may answer it.
    "TouchPresence.swift": ("TouchPresence", ["LocalAuthentication", "Security"]),
    // The Mac's notification centre is the UserNotifications framework's.
    "UserNotifier.swift": ("UserNotifier", ["UserNotifications"]),
    // The workspace, which knows where an app is and what its icon looks
    // like, is AppKit's.
    "WorkspaceIcons.swift": ("WorkspaceIcons", ["AppKit"]),
    // The workspace, which opens an address in the browser and shows a file
    // in Finder, is AppKit's.
    "WorkspaceOpener.swift": ("WorkspaceOpener", ["AppKit"]),
    // The workspace's notices of sleep and wake, and the window's, are AppKit's.
    "WorkspaceEvents.swift": ("WorkspaceEvents", ["AppKit"]),
]

/// Words that may stand before `import`, and between it and the module.
private let accessLevels: Set<Substring> = [
    "public", "package", "internal", "fileprivate", "private",
]
private let declarationKinds: Set<Substring> = [
    "struct", "class", "enum", "protocol", "typealias", "func", "var", "let",
]

/// The module a line imports, or nil when the line is not an import.
///
/// It reads every form Swift allows: attributes first (`@preconcurrency`,
/// `@testable`), then an access level, then `import`, then a kind of
/// declaration, then the module, perhaps with a declaration after a dot.
func importedModule(_ line: Substring) -> String? {
    var words = line.split(whereSeparator: \.isWhitespace)[...]
    while let first = words.first, first.hasPrefix("@") {
        words = words.dropFirst()
    }
    if let first = words.first, accessLevels.contains(first) {
        words = words.dropFirst()
    }
    guard words.first == "import" else { return nil }
    words = words.dropFirst()
    if let first = words.first, declarationKinds.contains(first) {
        words = words.dropFirst()
    }
    guard let path = words.first, let module = path.split(separator: ".").first else {
        return nil
    }
    return String(module)
}

@Test func theImportReaderReadsEveryFormSwiftAllows() {
    let lines: [Substring: String?] = [
        "import Foundation": "Foundation",
        "  import Foundation  ": "Foundation",
        "@preconcurrency import Network": "Network",
        "@testable import Core": "Core",
        "internal import Ports": "Ports",
        "public import struct Foundation.Date": "Foundation",
        "import Darwin.C": "Darwin",
        "// import AppKit": nil,
        "let important = 1": nil,
        "imports Foundation": nil,
    ]
    for (line, module) in lines {
        #expect(importedModule(line) == module, "\(line)")
    }
}

@Test func everyTargetHasARuleAndEveryRuleHasATarget() throws {
    #expect(try targetFolders() == allowedImports.keys.sorted())
}

@Test func eachFileImportsOnlyWhatItsTargetMay() throws {
    var wrong: [String] = []
    for target in try targetFolders() {
        for file in swiftFiles(of: target) {
            let allowed = (allowedImports[target] ?? []).union(adapterFrameworks(of: file))
            let modules = try source(of: file).split(whereSeparator: \.isNewline).compactMap(
                importedModule)
            wrong += modules.filter { !allowed.contains($0) }.map { "\(file) imports \($0)" }
        }
    }
    #expect(wrong == [])
}

/// The frameworks an adapter's file may import beyond its target's, or none
/// for a file of any other target.
private func adapterFrameworks(of file: String) -> Set<String> {
    guard file.hasPrefix("MacAdapters/") else { return [] }
    return adapters[fileName(file)]?.frameworks ?? []
}

private func fileName(_ path: String) -> String {
    String(path.split(separator: "/").last ?? "")
}

@Test func everyAdapterFileHasARow() {
    let files = swiftFiles(of: "MacAdapters").map(fileName).sorted()
    #expect(files == adapters.keys.sorted())
}

@Test func noAdapterNamesAnother() throws {
    var wrong: [String] = []
    for file in swiftFiles(of: "MacAdapters") {
        let code = try source(of: file)
        let own = adapters[fileName(file)]?.name
        for (_, other) in adapters where !other.name.isEmpty && other.name != own {
            if code.contains(other.name) { wrong.append("\(file) names \(other.name)") }
        }
    }
    #expect(wrong == [])
}
